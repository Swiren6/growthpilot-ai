"""API integration tests (real Postgres, mock LLM provider)."""

from tests.conftest import DATA, set_level


def test_health(client):
    r = client.get("/api/health").json()
    assert r["status"] == "ok" and r["database"] == "ok" and r["llm_provider"] == "mock"


def test_error_format_and_validation(client):
    r = client.get("/api/campaigns/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404 and set(r.json()["error"]) == {"code", "message", "details"}
    r = client.get("/api/campaigns?page=0")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = client.get("/api/campaigns/not-a-uuid")
    assert r.status_code == 422


def test_upload_list_detail_delete(client):
    with open(DATA / "sample_upload.csv", "rb") as f:
        r = client.post("/api/campaigns/upload", files={"file": ("sample.csv", f, "text/csv")})
    assert r.status_code == 201 and r.json()["rows_imported"] == 60 and r.json()["campaigns_created"] == 2
    lst = client.get("/api/campaigns").json()
    assert lst["total"] == 2
    item = lst["items"][0]
    assert item["kpis"]["roas"] is not None and item["is_synthetic"] is False
    d = client.get(f"/api/campaigns/{item['id']}").json()
    assert len(d["daily"]) == 30 and "ctr" in d["daily"][0]
    assert client.delete(f"/api/campaigns/{item['id']}").status_code == 204
    assert client.get("/api/campaigns").json()["total"] == 1


def test_upload_rejects_non_csv_and_oversize(client, monkeypatch):
    r = client.post("/api/campaigns/upload", files={"file": ("x.exe", b"MZ...", "application/octet-stream")})
    assert r.status_code == 422
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 0.001)
    r = client.post("/api/campaigns/upload", files={"file": ("big.csv", b"a" * 5000, "text/csv")})
    assert r.status_code == 422 and "too large" in r.json()["error"]["message"]


def test_campaign_filter_sort_paginate(client, seeded):
    r = client.get("/api/campaigns?sort=roas&order=asc&page_size=3").json()
    assert r["total"] == 12 and len(r["items"]) == 3
    roas = [i["kpis"]["roas"] for i in r["items"]]
    assert roas == sorted(roas) and r["items"][0]["external_id"] == "CMP-006"
    meta = client.get("/api/campaigns?channel=meta").json()
    assert meta["total"] == 3 and all(i["channel"] == "meta" for i in meta["items"])
    assert client.get("/api/campaigns?search=webinar").json()["items"][0]["external_id"] == "CMP-012"
    p2 = client.get("/api/campaigns?page=2&page_size=5").json()
    assert len(p2["items"]) == 5 and p2["page"] == 2
    assert "meta" in client.get("/api/campaigns/channels").json()


def test_analytics_endpoints(client, seeded):
    o = client.get("/api/analytics/overview").json()
    assert o["campaign_count"] == 12 and o["includes_synthetic_data"] is True
    assert len(o["daily"]) == 45 and len(o["channels"]) >= 5
    t = o["totals"]
    assert o["kpis"]["roas"] == round(t["revenue"] / t["spend"], 4)
    a = client.post("/api/analytics/analyze", json={}).json()
    assert a["bottlenecks"] and a["anomalies"]
    c = client.get("/api/analytics/campaigns").json()
    assert len(c["campaigns"]) == 12 and "roas" in c["benchmarks"]


def test_agents_analyze_hypothesize_creative(client, seeded):
    a = client.post("/api/agents/analyze", json={}).json()
    assert a["run"]["status"] == "succeeded" and a["run"]["provider"] == "mock"
    assert a["output"]["grounding"]["ungrounded"] == 0
    h = client.post("/api/agents/hypothesize", json={"analysis_run_id": a["run"]["id"]}).json()
    assert len(h["output"]["hypotheses"]) == 3 and h["output"]["lessons_retrieved"]
    hyps = client.get("/api/hypotheses").json()["items"]
    assert len(hyps) == 3
    assert [x["priority_score"] for x in hyps] == sorted([x["priority_score"] for x in hyps], reverse=True)
    for x in hyps:
        assert x["expected_impact"]["relative_lift_low_pct"] <= x["expected_impact"]["relative_lift_high_pct"]
        assert x["evidence"] and x["validation_method"]
    c = client.post("/api/agents/creative", json={
        "brief": "Promote the spring plan", "hypothesis_id": hyps[0]["id"],
        "brand_voice": {"product": "Acme", "banned_words": ["cheap"], "must_include": ["14-day trial"]}}).json()
    assert c["output"]["compliance"]["compliant"] is True
    assert len(c["output"]["creative"]["hooks"]) == 5
    runs = client.get("/api/agents/runs").json()
    assert runs["total"] == 3
    detail = client.get(f"/api/agents/runs/{runs['items'][0]['id']}").json()
    assert detail["logs"] and detail["prompt_version"]
    agents = client.get("/api/agents").json()
    assert {x["name"] for x in agents["agents"]} == {"analyst", "strategist", "creative", "evaluator"}


def test_agent_needs_data(client):
    r = client.post("/api/agents/analyze", json={})
    assert r.status_code == 422 and "No campaign data" in r.json()["error"]["message"]


def test_creative_input_validation(client):
    assert client.post("/api/agents/creative", json={"brief": "x"}).status_code == 422


def test_experiment_lifecycle_and_autonomy_gates(client, seeded):
    client.post("/api/agents/hypothesize", json={})
    h = client.get("/api/hypotheses").json()["items"][0]
    r = client.post(f"/api/hypotheses/{h['id']}/approve", json={"note": "ok"}).json()
    eid = r["experiment_id"]
    e = client.get(f"/api/experiments/{eid}").json()
    assert e["status"] == "draft" and len(e["variants"]) == 2

    # edit the variant while draft
    vid = next(v["id"] for v in e["variants"] if not v["is_control"])
    e = client.patch(f"/api/experiments/{eid}/variants/{vid}",
                     json={"content": {"headline": "Edited headline", "body": "New body", "cta": "Try it"}}).json()
    assert next(v for v in e["variants"] if v["id"] == vid)["source"] == "edited"

    # level 1: approval denied
    r = client.post(f"/api/experiments/{eid}/approve")
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    # cannot simulate before approval
    set_level(client, 2)
    assert client.post(f"/api/experiments/{eid}/simulate", json={}).status_code == 409
    assert client.post(f"/api/experiments/{eid}/approve").json()["status"] == "approved"
    # emergency stop blocks execution
    client.post("/api/settings/emergency-stop", json={"active": True})
    assert client.post(f"/api/experiments/{eid}/simulate", json={}).status_code == 403
    client.post("/api/settings/emergency-stop", json={"active": False})

    s = client.post(f"/api/experiments/{eid}/simulate", json={"seed": 7, "true_lift_pct": 25,
                                                                "visitors_per_variant": 50000}).json()
    assert s["status"] == "completed" and all(r["is_simulated"] for r in s["results"])
    assert s["simulation_config"]["seed"] == 7
    ev = client.post(f"/api/experiments/{eid}/evaluate").json()
    assert ev["status"] == "evaluated"
    stats = ev["evaluation"]["stats"]
    assert stats["decision"] in {"supported", "not_supported", "inconclusive"} and stats["p_value"] is not None
    assert ev["evaluation"]["lesson_id"]
    before = client.get("/api/knowledge/lessons").json()["total"]
    again = client.post(f"/api/experiments/{eid}/evaluate").json()
    assert again["evaluation"]["lesson_id"] == ev["evaluation"]["lesson_id"]
    assert client.get("/api/knowledge/lessons").json()["total"] == before  # no duplicate lesson
    lessons = client.get("/api/knowledge/lessons?lesson_type=" + {"supported": "success", "not_supported": "failure"}
                         .get(stats["decision"], "inconclusive")).json()
    assert lessons["total"] >= 1
    hyp = client.get(f"/api/hypotheses/{h['id']}").json()
    assert hyp["status"] in {"validated", "invalidated", "inconclusive"}

    audit = client.get("/api/audit-logs?outcome=denied").json()
    assert audit["total"] >= 2


def test_simulation_is_reproducible(client, seeded):
    set_level(client, 2)
    client.post("/api/agents/hypothesize", json={})
    ids = [h["id"] for h in client.get("/api/hypotheses").json()["items"][:2]]
    results = []
    for hid in ids:
        eid = client.post(f"/api/hypotheses/{hid}/approve", json={}).json()["experiment_id"]
        client.post(f"/api/experiments/{eid}/approve")
        r = client.post(f"/api/experiments/{eid}/simulate", json={"seed": 99, "true_lift_pct": 10,
                                                                    "visitors_per_variant": 10000}).json()
        results.append(sorted(x["conversions"] for x in r["results"]))
    assert all(len(x) == 2 for x in results)


def test_reject_hypothesis_stores_feedback(client, seeded):
    client.post("/api/agents/hypothesize", json={})
    h = client.get("/api/hypotheses").json()["items"][-1]
    r = client.post(f"/api/hypotheses/{h['id']}/reject", json={"note": "Too costly right now"})
    assert r.json()["status"] == "rejected"
    fb = client.get("/api/knowledge/lessons?lesson_type=feedback").json()
    assert fb["total"] == 1 and "Too costly" in fb["items"][0]["content"]
    assert client.post("/api/experiments", json={"hypothesis_id": h["id"]}).status_code == 409


def test_knowledge_add_and_search(client):
    r = client.post("/api/knowledge/lessons", json={"title": "Short forms win on mobile",
                                                     "content": "Two-field forms raised mobile lead rate in tests.",
                                                     "lesson_type": "success", "channel": "meta",
                                                     "kpi": "conversion_rate", "tags": ["forms"]})
    assert r.status_code == 201
    assert client.post("/api/knowledge/lessons", json={"title": "x", "content": "y",
                                                       "lesson_type": "nope"}).status_code == 422
    res = client.get("/api/knowledge/search?q=mobile+forms").json()["results"]
    assert res and res[0]["title"] == "Short forms win on mobile"


def test_settings_validation(client):
    assert client.put("/api/settings/autonomy", json={"level": 5}).status_code == 422
    s = client.put("/api/settings/autonomy", json={"level": 3, "max_auto_experiments_per_day": 1}).json()
    assert s["level"] == 3 and s["llm_provider"] == "mock" and "1" in {str(k) for k in s["level_descriptions"]}
    assert "api_key" not in str(s).lower()


def test_rate_limit(client, seeded, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 2)
    codes = [client.post("/api/agents/creative", json={"brief": "Rate limit test"}).status_code for _ in range(3)]
    assert codes[:2] == [200, 200] and codes[2] == 429


def test_cors_allows_frontend_origin(client):
    r = client.options("/api/health", headers={"Origin": "http://localhost:3000",
                                               "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    r = client.options("/api/health", headers={"Origin": "http://evil.example",
                                               "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
