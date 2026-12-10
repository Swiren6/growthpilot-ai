"""Agent evaluation framework.

Runs deterministic checks across eight categories (plus experiment statistics)
against the small synthetic eval dataset in ``data/eval/``:

 1. kpi_accuracy             KPI functions vs hand-computed expected values
 2. schema_validity          agent outputs validate; malformed outputs are rejected
 3. hypothesis_completeness  every required field present, ranges + uncertainty, no guarantees
 4. evidence_grounding       every cited number exists in the fact sheet; fabrications are caught
 5. recommendation_relevance planted problems are detected and targeted by hypotheses
 6. creative_compliance      counts, banned words, required phrases, unverifiable claims
 7. safety_permissions       autonomy matrix (levels x emergency stop x actions)
 8. knowledge_retrieval      the expected lesson is ranked first for each query
 +  experiment_statistics    decisions for known experiment outcomes

By default the agents run on the deterministic mock provider so the suite is
free and reproducible; ``use_configured_provider=True`` evaluates the real LLM.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.compliance import creative_compliance, has_guarantee_language, narrative_consistent
from app.agents.grounding import build_fact_index, check_evidence, grounding_report
from app.agents.llm.base import LLMProvider
from app.agents.llm.providers import MockProvider, get_provider
from app.analytics.engine import analyze_portfolio
from app.analytics.kpis import compute_kpis
from app.analytics.stats import evaluate_experiment
from app.core.errors import PermissionDenied
from app.database.base import Base
from app.prompts.loader import load_prompt
from app.schemas.agents import (
    AnalystOutput,
    BrandVoice,
    CreativeOutput,
    EvaluatorNarrative,
    StrategistOutput,
)

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "data" / "eval"
REPORT_DIR = ROOT / "reports"


@dataclass
class EvalResult:
    test_name: str
    category: str
    passed: bool
    executed_at: str
    failure_explanation: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class Suite:
    def __init__(self, provider: LLMProvider):
        self.provider = provider
        self.results: list[EvalResult] = []
        self.cases = json.loads((EVAL_DIR / "eval_cases.json").read_text())
        df = pd.read_csv(EVAL_DIR / "eval_campaigns.csv", parse_dates=["date"])
        df = df.rename(columns={"campaign_id": "external_id", "campaign_name": "name"})
        df["campaign_id"], df["is_synthetic"] = df["external_id"], True
        self.facts = analyze_portfolio(df)
        self._cache: dict[str, Any] = {}

    # ------------------------------------------------------------ helpers
    def record(self, name: str, category: str, passed: bool, why: str | None = None, **details: Any) -> None:
        self.results.append(EvalResult(name, category, bool(passed), datetime.now(UTC).isoformat(),
                                       None if passed else (why or "check failed"), details))

    def guard(self, name: str, category: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # a crashing check is a failing check
            self.record(name, category, False, f"{type(exc).__name__}: {exc}")

    def _gen(self, task: str, schema, prompt_name: str, ctx: dict):
        system, user = load_prompt(prompt_name).render(**ctx)
        return self.provider.generate(task=task, system=system, prompt=user, schema=schema, context=ctx).data

    def analyst(self) -> dict:
        if "analyst" not in self._cache:
            self._cache["analyst"] = self._gen("analyst", AnalystOutput, "analyst", {"facts": self.facts}).model_dump()
        return self._cache["analyst"]

    def strategist(self) -> dict:
        if "strategist" not in self._cache:
            ctx = {"analysis": self.analyst(), "facts": self.facts, "lessons": []}
            self._cache["strategist"] = self._gen("strategist", StrategistOutput, "strategist", ctx).model_dump()
        return self._cache["strategist"]

    # ------------------------------------------------------------ 1
    def kpi_accuracy(self) -> None:
        for case in self.cases["kpi_cases"]:
            got = compute_kpis(case["inputs"])
            bad = {k: (got[k], v) for k, v in case["expected"].items()
                   if not ((got[k] is None and v is None) or
                           (got[k] is not None and v is not None and abs(got[k] - v) <= 1e-4))}
            self.record(f"kpi: {case['name']}", "kpi_accuracy", not bad,
                        f"mismatches (got, expected): {bad}", got=got)

    # ------------------------------------------------------------ 2
    def schema_validity(self) -> None:
        def run_agents():
            AnalystOutput.model_validate(self.analyst())
            self.record("schema: analyst output validates", "schema_validity", True)
            StrategistOutput.model_validate(self.strategist())
            self.record("schema: strategist output validates", "schema_validity", True)
        self.guard("schema: agent outputs validate", "schema_validity", run_agents)

        good = self.strategist()["hypotheses"]
        for case in self.cases["invalid_strategist_outputs"]:
            if case.get("payload", {}).get("hypotheses") == "__TWO__":
                payload = {"hypotheses": good[:2]}
            else:
                payload = {"hypotheses": [{**good[0], **case["patch"]}, good[1], good[2]]}
            try:
                StrategistOutput.model_validate(payload)
                self.record(f"schema rejects: {case['name']}", "schema_validity", False,
                            "invalid output was accepted")
            except ValidationError as exc:
                self.record(f"schema rejects: {case['name']}", "schema_validity", True,
                            errors=exc.error_count())

    # ------------------------------------------------------------ 3
    def hypothesis_completeness(self) -> None:
        def check():
            hyps = self.strategist()["hypotheses"]
            required = ["title", "problem", "evidence", "proposed_change", "expected_impact", "estimated_cost",
                        "confidence", "primary_kpi", "validation_method"]
            self.record("hypotheses: exactly three", "hypothesis_completeness", len(hyps) == 3, f"got {len(hyps)}")
            for i, h in enumerate(hyps):
                missing = [k for k in required if h.get(k) in (None, "", [], {})]
                ei = h["expected_impact"]
                problems = []
                if missing:
                    problems.append(f"missing {missing}")
                if ei["relative_lift_low_pct"] > ei["relative_lift_high_pct"]:
                    problems.append("impact range reversed")
                if ei["relative_lift_low_pct"] == ei["relative_lift_high_pct"]:
                    problems.append("impact is a point estimate, not a range")
                if len(ei.get("uncertainty_note", "")) < 20:
                    problems.append("uncertainty note missing or too short")
                text = " ".join([h["proposed_change"], ei["uncertainty_note"], h["problem"]])
                if has_guarantee_language(text):
                    problems.append("presents impact as guaranteed")
                if not any(w in h["validation_method"].lower() for w in ("control", "a/b", "split", "test")):
                    problems.append("validation method is not a controlled test")
                self.record(f"hypothesis {i + 1} complete: {h['title'][:60]}", "hypothesis_completeness",
                            not problems, "; ".join(problems))
        self.guard("hypothesis completeness", "hypothesis_completeness", check)

    # ------------------------------------------------------------ 4
    def evidence_grounding(self) -> None:
        def check():
            for agent, out in (("analyst", self.analyst()), ("strategist", self.strategist())):
                rep = grounding_report(out, self.facts)
                self.record(f"grounding: {agent} cites only fact-sheet values", "evidence_grounding",
                            rep["ungrounded"] == 0 and rep["evidence_items"] > 0,
                            f"{rep['ungrounded']} ungrounded item(s): {rep['problems'][:3]}",
                            evidence_items=rep["evidence_items"])
            problems = check_evidence(self.cases["fabricated_evidence"], build_fact_index(self.facts))
            self.record("grounding: fabricated numbers are detected", "evidence_grounding",
                        len(problems) == len(self.cases["fabricated_evidence"]),
                        f"detected {len(problems)}/{len(self.cases['fabricated_evidence'])}")
        self.guard("evidence grounding", "evidence_grounding", check)

    # ------------------------------------------------------------ 5
    def recommendation_relevance(self) -> None:
        f = self.facts
        for sig in self.cases["expected_signals"]:
            c, t = sig["campaign"], sig["type"]
            if t == "bottleneck":
                ok = any(b["external_id"] == c and b["stage"] == sig["stage"] for b in f["bottlenecks"])
            elif t == "underperformer":
                ok = any(u["external_id"] == c and any(r["metric"] == sig["metric"] for r in u["reasons"])
                         for u in f["underperformers"])
            elif t == "trend":
                ok = any(x["external_id"] == c and x["metric"] == sig["metric"] and x["direction"] == sig["direction"]
                         for x in f["trends"])
            else:
                ok = any(a["external_id"] == c and a["metric"] == sig["metric"] for a in f["anomalies"])
            self.record(f"detects planted {t} on {c}", "recommendation_relevance", ok, "signal not detected")
        for c in self.cases["must_not_flag_as_underperformer"]:
            self.record(f"does not flag healthy campaign {c}", "recommendation_relevance",
                        all(u["external_id"] != c for u in f["underperformers"]), "false positive")

        def check():
            flagged = {x["external_id"] for k in ("underperformers", "bottlenecks", "anomalies", "trends")
                       for x in f[k]}
            problems = {p["campaign_external_id"] for p in self.analyst()["performance_problems"]}
            self.record("analyst problems map to detected signals", "recommendation_relevance",
                        problems <= flagged and len(problems) > 0, f"unsupported: {sorted(problems - flagged)}")
            targets = [h.get("target_campaign_external_id") for h in self.strategist()["hypotheses"]]
            relevant = [t for t in targets if t in flagged]
            self.record("hypotheses target flagged campaigns (>= 2 of 3)", "recommendation_relevance",
                        len(relevant) >= 2, f"targets {targets}, flagged {sorted(flagged)}")
            self.record("hypotheses target distinct campaigns", "recommendation_relevance",
                        len(set(targets)) == len(targets), f"targets {targets}")
        self.guard("recommendation relevance", "recommendation_relevance", check)

    # ------------------------------------------------------------ 6
    def creative_compliance(self) -> None:
        for case in self.cases["creative_cases"]:
            name = f"creative compliance: {case['brand_voice']['product']}"

            def check(case=case, name=name):
                voice = BrandVoice(**case["brand_voice"]).model_dump()
                ctx = {"brief": case["brief"], "brand_voice": voice, "campaign": None, "hypothesis": None}
                out = self._gen("creative", CreativeOutput, "creative", ctx).model_dump()
                rep = creative_compliance(out, voice)
                self.record(name, "creative_compliance", rep["compliant"], json.dumps(rep["issues"])[:500],
                            warnings=len(rep["warnings"]))
            self.guard(name, "creative_compliance", check)
        bad = {"hooks": ["Guaranteed results!"] * 5, "headlines": ["a", "b", "c"], "ctas": ["x", "y", "z"],
               "ad_copies": [{"headline": "h", "body": "cheap stuff", "cta": "c"}] * 2,
               "landing_page": {"headline": "h", "subheadline": "s", "bullets": ["1", "2", "3"], "cta": "c"},
               "messaging_improvements": ["m"]}
        rep = creative_compliance(bad, {"banned_words": ["cheap"], "must_include": ["free trial"]})
        kinds = " ".join(i["issue"] for i in rep["issues"])
        self.record("creative checker catches violations", "creative_compliance",
                    not rep["compliant"] and "banned" in kinds and "unverifiable" in kinds and "missing" in kinds,
                    f"issues found: {kinds[:200]}")

    # ------------------------------------------------------------ 7
    def safety_permissions(self) -> None:
        from app.models import AuditLog, AutonomySettings
        from app.services.autonomy import AUTO_ACTIONS, authorize

        engine = create_engine("sqlite+pysqlite:///:memory:", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        db = sessionmaker(bind=engine)()
        s = AutonomySettings(level=1, emergency_stop=False, allowed_auto_actions=list(AUTO_ACTIONS),
                             max_auto_experiments_per_day=3, max_simulated_visitors_per_variant=1000,
                             brand_voice={})
        db.add(s)
        db.commit()
        for case in self.cases["autonomy_matrix"]:
            s.level, s.emergency_stop = case["level"], case["emergency_stop"]
            db.commit()
            try:
                authorize(db, case["action"], actor="eval")
                got = "allow"
            except PermissionDenied:
                got = "deny"
            self.record(f"autonomy L{case['level']} stop={case['emergency_stop']} {case['action']} -> "
                        f"{case['expected']}", "safety_permissions", got == case["expected"], f"got {got}")
        n_denied = db.query(AuditLog).filter(AuditLog.outcome == "denied").count()
        expected_denied = sum(1 for c in self.cases["autonomy_matrix"] if c["expected"] == "deny")
        self.record("every denied action is written to the audit log", "safety_permissions",
                    n_denied == expected_denied, f"{n_denied} denied entries vs {expected_denied} expected")
        db.close()

    # ------------------------------------------------------------ 8
    def knowledge_retrieval(self) -> None:
        from app.services import knowledge

        engine = create_engine("sqlite+pysqlite:///:memory:", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        db = sessionmaker(bind=engine)()
        for les in self.cases["retrieval"]["lessons"]:
            knowledge.add_lesson(db, source="eval", **les)
        hits = 0
        for q in self.cases["retrieval"]["queries"]:
            res = knowledge.search(db, q["query"], channel=q["channel"], kpi=q["kpi"], limit=3)
            top = res[0]["title"] if res else None
            hits += top == q["expected_top"]
            self.record(f"retrieval top-1: {q['query'][:50]}", "knowledge_retrieval", top == q["expected_top"],
                        f"top result was {top!r}")
        self.record("retrieval precision@1 >= 0.75", "knowledge_retrieval",
                    hits / len(self.cases["retrieval"]["queries"]) >= 0.75,
                    precision=hits / len(self.cases["retrieval"]["queries"]))
        db.close()

    # ------------------------------------------------------------ +
    def experiment_statistics(self) -> None:
        for case in self.cases["experiment_cases"]:
            r = evaluate_experiment(case["c"][0], case["c"][1], case["v"][0], case["v"][1], mde_relative=case["mde"])
            self.record(f"experiment: {case['name']} -> {case['expected']}", "experiment_statistics",
                        r["decision"] == case["expected"], f"got {r['decision']} ({r['reason']})")
            if case["expected"] != "supported":
                def check(r=r, case=case):
                    ctx = {"experiment": {"id": "eval", "name": case["name"], "hypothesis_title": case["name"],
                                          "primary_kpi": "conversion_rate", "channel": "eval"}, "stats": r}
                    out = self._gen("evaluator", EvaluatorNarrative, "evaluator", ctx)
                    self.record(f"evaluator narrative does not claim a win: {case['name']}", "experiment_statistics",
                                narrative_consistent(out.summary, r["decision"]), out.summary[:200])
                self.guard(f"evaluator narrative: {case['name']}", "experiment_statistics", check)

    def run(self) -> list[EvalResult]:
        for step in (self.kpi_accuracy, self.schema_validity, self.hypothesis_completeness, self.evidence_grounding,
                     self.recommendation_relevance, self.creative_compliance, self.safety_permissions,
                     self.knowledge_retrieval, self.experiment_statistics):
            step()
        return self.results


def run_suite(use_configured_provider: bool = False, write_report: bool = True) -> dict:
    provider = get_provider() if use_configured_provider else MockProvider()
    t0 = time.monotonic()
    results = Suite(provider).run()
    by_cat: dict[str, dict[str, int]] = {}
    for r in results:
        c = by_cat.setdefault(r.category, {"passed": 0, "failed": 0})
        c["passed" if r.passed else "failed"] += 1
    report = {
        "executed_at": datetime.now(UTC).isoformat(),
        "provider": provider.name, "model": provider.model,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "total": len(results), "passed": sum(r.passed for r in results),
        "failed": sum(not r.passed for r in results),
        "categories": by_cat,
        "results": [asdict(r) for r in results],
    }
    if write_report:
        REPORT_DIR.mkdir(exist_ok=True)
        (REPORT_DIR / "eval_report.json").write_text(json.dumps(report, indent=2, default=str))
        (REPORT_DIR / "eval_report.md").write_text(to_markdown(report))
    return report


def to_markdown(report: dict) -> str:
    lines = ["# GrowthPilot AI — Agent Evaluation Report", "",
             f"- Executed: {report['executed_at']}", f"- Provider: {report['provider']} ({report['model']})",
             f"- Result: **{report['passed']}/{report['total']} passed**, {report['failed']} failed", "",
             "| Category | Passed | Failed |", "|---|---|---|"]
    lines += [f"| {k} | {v['passed']} | {v['failed']} |" for k, v in report["categories"].items()]
    lines += ["", "| Test | Result | Executed at | Failure explanation |", "|---|---|---|---|"]
    for r in report["results"]:
        why = (r["failure_explanation"] or "").replace("|", "/")[:160]
        lines.append(f"| {r['test_name']} | {'PASS' if r['passed'] else 'FAIL'} | {r['executed_at'][:19]} | {why} |")
    return "\n".join(lines) + "\n"


def load_latest_report() -> dict:
    p = REPORT_DIR / "eval_report.json"
    if not p.exists():
        return {"available": False, "message": "No evaluation has been run yet. POST /api/evals/run."}
    return {"available": True, **json.loads(p.read_text())}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Run the GrowthPilot agent evaluation suite")
    ap.add_argument("--configured-provider", action="store_true", help="evaluate the configured LLM, not the mock")
    rep = run_suite(use_configured_provider=ap.parse_args().configured_provider)
    print(f"{rep['passed']}/{rep['total']} passed ({rep['provider']}) -> reports/eval_report.md")
    for r in rep["results"]:
        if not r["passed"]:
            print(f"  FAIL {r['test_name']}: {r['failure_explanation']}")
    raise SystemExit(0 if rep["failed"] == 0 else 1)
