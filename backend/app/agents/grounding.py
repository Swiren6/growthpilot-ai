"""Evidence grounding: verify that numbers cited by an agent exist in the
deterministic fact sheet. Used at runtime (results are annotated, ungrounded
evidence is flagged) and by the evaluation framework."""

from __future__ import annotations

from typing import Any

REL_TOL = 0.01
ABS_TOL = 0.011


def build_fact_index(facts: dict[str, Any]) -> dict[tuple[str, str, str | None], float]:
    idx: dict[tuple[str, str, str | None], float] = {}

    def put(entity: str, metric: str, value: Any, date: str | None = None) -> None:
        if value is None:
            return
        try:
            idx[(entity.upper(), metric, date)] = float(value)
        except (TypeError, ValueError):
            pass

    p = facts.get("portfolio", {})
    for k, v in {**p.get("totals", {}), **p.get("kpis", {})}.items():
        put("PORTFOLIO", k, v)
    for k, v in facts.get("benchmarks", {}).items():
        put("BENCHMARK", k, v)
    for c in facts.get("campaigns", []):
        for k, v in {**c["totals"], **c["kpis"], **c["funnel"]}.items():
            put(c["external_id"], k, v)
    for a in facts.get("anomalies", []):
        put(a["external_id"], a["metric"], a["value"], a["date"])
    for t in facts.get("trends", []):
        put(t["external_id"], f"{t['metric']}_relative_change_pct", t["relative_change_pct"])
        put(t["external_id"], f"{t['metric']}_first_7d_avg", t["first_7d_avg"])
        put(t["external_id"], f"{t['metric']}_last_7d_avg", t["last_7d_avg"])
    return idx


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(ABS_TOL, REL_TOL * abs(b))


def check_evidence(items: list[dict], index: dict) -> list[dict]:
    """Return a list of problems (empty list = fully grounded)."""
    problems = []
    for it in items:
        entity = (it.get("campaign_external_id") or "PORTFOLIO").upper()
        key = (entity, it.get("metric"), it.get("date"))
        if key not in index:
            problems.append({"evidence": it, "problem": "metric not found in fact sheet"})
        elif not _close(float(it.get("value")), index[key]):
            problems.append({"evidence": it, "problem": f"value mismatch (fact sheet has {index[key]})"})
    return problems


def collect_evidence(output: dict) -> list[dict]:
    """Walk any agent output and gather every evidence item."""
    found: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "evidence" and isinstance(v, list):
                    found.extend(x for x in v if isinstance(x, dict))
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(output)
    return found


def grounding_report(output: dict, facts: dict) -> dict:
    items = collect_evidence(output)
    problems = check_evidence(items, build_fact_index(facts))
    return {"evidence_items": len(items), "ungrounded": len(problems), "problems": problems[:20],
            "grounding_rate": round(1 - len(problems) / len(items), 4) if items else None}
