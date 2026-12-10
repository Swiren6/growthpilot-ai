from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.compliance import narrative_consistent
from app.agents.llm import mock_responses
from app.models import AgentRun
from app.schemas.agents import EvaluatorNarrative


class ExperimentEvaluator(BaseAgent):
    name = "evaluator"
    task = "evaluator"
    prompt_name = "evaluator"
    output_schema = EvaluatorNarrative
    description = "Interprets deterministic experiment statistics and writes the report and lesson."

    def run(self, db: Session, *, experiment: dict, stats: dict, autonomy_level: int = 1,
            campaign_id=None) -> tuple[AgentRun, dict]:
        ctx = {"experiment": experiment, "stats": stats}
        run, out, log = self.call_llm(
            db, context=ctx, prompt_values=ctx, autonomy_level=autonomy_level, campaign_id=campaign_id,
            input_summary=f"{experiment['name']}: decision={stats['decision']}, p={stats['p_value']}",
            run_input={"experiment_id": experiment.get("id")},
        )
        narrative = out.model_dump()
        consistent = narrative_consistent(narrative["summary"], stats["decision"])
        if not consistent:
            # Safety net: the LLM must never turn an inconclusive result into a win.
            log.add("Narrative contradicted the statistical decision; replaced with deterministic summary",
                    level="warning")
            narrative = mock_responses.build_evaluator(ctx)
        output = {"narrative": narrative, "stats": stats, "narrative_consistent_with_stats": consistent}
        self.finish(db, run, log, output, f"Decision: {stats['decision']}")
        return run, output
