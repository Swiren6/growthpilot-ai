"""The agent evaluation suite must pass on the mock provider and must catch a
misbehaving provider."""

from app.agents.llm import mock_responses
from app.agents.llm.providers import MockProvider
from app.evals.suite import Suite, run_suite


def test_eval_suite_passes():
    report = run_suite(write_report=False)
    failed = [r for r in report["results"] if not r["passed"]]
    assert not failed, failed
    assert set(report["categories"]) >= {"kpi_accuracy", "schema_validity", "hypothesis_completeness",
                                         "evidence_grounding", "recommendation_relevance", "creative_compliance",
                                         "safety_permissions", "knowledge_retrieval"}
    for r in report["results"]:
        assert {"test_name", "passed", "executed_at", "failure_explanation"} <= set(r)


class HallucinatingProvider(MockProvider):
    """Returns schema-valid outputs with invented numbers and promises."""

    def _call(self, *, task, system, prompt, schema, context, feedback):
        out, usage = super()._call(task=task, system=system, prompt=prompt, schema=schema, context=context,
                                   feedback=feedback)
        if task == "analyst":
            out["key_observations"][0]["evidence"][0]["value"] = 123.45
        if task == "strategist":
            for h in out["hypotheses"]:
                h["expected_impact"]["uncertainty_note"] = "This change is guaranteed to double revenue."
                h["evidence"][0]["value"] = 999.0
        if task == "creative":
            out["hooks"][0] = "Guaranteed results, risk-free!"
        if task == "evaluator":
            out = {**mock_responses.build_evaluator(context),
                   "summary": "The variant is the clear winner and outperformed control."}
        return out, usage


def test_eval_suite_catches_hallucinations():
    results = Suite(HallucinatingProvider()).run()
    failed = {r.category for r in results if not r.passed}
    assert {"evidence_grounding", "hypothesis_completeness", "creative_compliance",
            "experiment_statistics"} <= failed
