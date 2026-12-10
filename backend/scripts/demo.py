"""Walk through one full growth loop over the HTTP API (synthetic data, simulated execution).

Usage:  python scripts/demo.py [--api http://localhost:8000]
Requires a seeded backend. Sets autonomy to level 2 for the duration of the demo.
"""

from __future__ import annotations

import argparse

import httpx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    api = httpx.Client(base_url=ap.parse_args().api + "/api", timeout=120)

    def call(method: str, path: str, **kw):
        r = api.request(method, path, **kw)
        r.raise_for_status()
        return r.json() if r.content else None

    print("Health:", call("GET", "/health")["status"])
    call("PUT", "/settings/autonomy", json={"level": 2})
    run = call("POST", "/agents/pipeline", json={})
    print("Pipeline steps:", " -> ".join(s["step"] for s in run["steps"]))

    exp_ids = [run["experiment_id"]]  # draft prepared by the orchestrator for the top hypothesis
    if len(run["hypothesis_ids"]) > 1:  # a human also approves the second-ranked idea
        exp_ids.append(call("POST", f"/hypotheses/{run['hypothesis_ids'][1]}/approve",
                            json={"note": "Worth testing before Q1"})["experiment_id"])
    for i, eid in enumerate(exp_ids):
        call("POST", f"/experiments/{eid}/approve")
        call("POST", f"/experiments/{eid}/simulate", json={"seed": 2026 + i})
        e = call("POST", f"/experiments/{eid}/evaluate")
        s = e["evaluation"]["stats"]
        print(f"Experiment '{e['name'][:60]}': {s['decision']} (lift {s['relative_lift_pct']}%, p={s['p_value']})")

    nxt = call("POST", "/agents/hypothesize", json={})
    print("Next strategist run retrieved lessons:", [x["title"][:60] for x in nxt["output"]["lessons_retrieved"]])
    print("Evals:", (lambda r: f"{r['passed']}/{r['total']} passed")(call("POST", "/evals/run")))


if __name__ == "__main__":
    main()
