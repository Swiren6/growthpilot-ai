"""Orchestrator autonomy levels and the full growth loop (end-to-end over HTTP)."""

from tests.conftest import set_level


def test_level1_only_suggests(client, seeded):
    r = client.post("/api/agents/pipeline", json={}).json()
    assert r["autonomy_level"] == 1 and r["experiment_id"] is None
    assert [s["step"] for s in r["steps"]] == ["analyze", "hypothesize", "stop"]
    assert client.get("/api/experiments").json()["total"] == 0


def test_level2_prepares_and_waits_for_approval(client, seeded):
    set_level(client, 2)
    r = client.post("/api/agents/pipeline", json={}).json()
    e = client.get(f"/api/experiments/{r['experiment_id']}").json()
    assert e["status"] == "draft" and e["created_by"] == "orchestrator"
    assert any(v["source"] == "creative_agent" for v in e["variants"])
    assert r["steps"][-1]["step"] == "await_approval"


def test_level3_runs_within_limits_and_emergency_stop(client, seeded):
    client.put("/api/settings/autonomy", json={"level": 3, "max_auto_experiments_per_day": 1})
    r1 = client.post("/api/agents/pipeline", json={}).json()
    assert [s["step"] for s in r1["steps"]][-3:] == ["auto_approve", "auto_simulate", "auto_evaluate"]
    assert client.get(f"/api/experiments/{r1['experiment_id']}").json()["status"] == "evaluated"
    # daily limit reached -> halted, draft left for a human
    r2 = client.post("/api/agents/pipeline", json={}).json()
    assert r2["steps"][-1]["status"] == "blocked" and "Daily limit" in r2["steps"][-1]["summary"]
    assert client.get(f"/api/experiments/{r2['experiment_id']}").json()["status"] == "draft"
    # emergency stop halts automatic execution
    client.put("/api/settings/autonomy", json={"max_auto_experiments_per_day": 10})
    client.post("/api/settings/emergency-stop", json={"active": True})
    r3 = client.post("/api/agents/pipeline", json={}).json()
    assert r3["steps"][-1]["status"] == "blocked" and "Emergency stop" in r3["steps"][-1]["summary"]


def test_full_growth_loop_learns_from_previous_lessons(client):
    """upload -> analyse -> hypothesise -> approve -> creative -> simulate -> evaluate
    -> lesson stored -> next strategist run retrieves that lesson."""
    from tests.conftest import DATA

    with open(DATA / "synthetic_campaigns.csv", "rb") as f:
        assert client.post("/api/campaigns/upload", files={"file": ("d.csv", f, "text/csv")}).status_code == 201
    set_level(client, 2)
    a = client.post("/api/agents/analyze", json={}).json()
    h = client.post("/api/agents/hypothesize", json={"analysis_run_id": a["run"]["id"]}).json()
    assert h["output"]["lessons_retrieved"] == []  # empty knowledge base on first run
    top = client.get("/api/hypotheses").json()["items"][0]
    eid = client.post(f"/api/hypotheses/{top['id']}/approve", json={}).json()["experiment_id"]
    creative = client.post("/api/agents/creative", json={"brief": "Variant copy", "hypothesis_id": top["id"]}).json()
    vid = next(v["id"] for v in client.get(f"/api/experiments/{eid}").json()["variants"] if not v["is_control"])
    ad = creative["output"]["creative"]["ad_copies"][0]
    client.patch(f"/api/experiments/{eid}/variants/{vid}", json={"content": ad})
    client.post(f"/api/experiments/{eid}/approve")
    client.post(f"/api/experiments/{eid}/simulate", json={"seed": 3})
    ev = client.post(f"/api/experiments/{eid}/evaluate").json()
    lesson_title = ev["evaluation"]["lesson_title"]

    h2 = client.post("/api/agents/hypothesize", json={"analysis_run_id": a["run"]["id"]}).json()
    retrieved = [x["title"] for x in h2["output"]["lessons_retrieved"]]
    assert lesson_title in retrieved
    les = client.get("/api/knowledge/lessons").json()["items"]
    assert next(x for x in les if x["title"] == lesson_title)["times_retrieved"] >= 1
