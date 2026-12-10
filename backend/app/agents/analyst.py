from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.grounding import grounding_report
from app.analytics.engine import analyze_portfolio, load_frame
from app.core.errors import ValidationFailed
from app.models import AgentRun
from app.schemas.agents import AnalystOutput

MAX_CAMPAIGNS_IN_PROMPT = 30


def compact_facts(facts: dict, max_campaigns: int = MAX_CAMPAIGNS_IN_PROMPT) -> dict:
    """Keep the prompt bounded for large uploads: highest-spend campaigns +
    every campaign mentioned by a detected signal."""
    flagged = {x["external_id"] for k in ("underperformers", "bottlenecks", "anomalies", "trends", "top_performers")
               for x in facts[k]}
    campaigns = sorted(facts["campaigns"], key=lambda c: -c["totals"]["spend"])
    keep = [c for c in campaigns if c["external_id"] in flagged]
    keep += [c for c in campaigns if c["external_id"] not in flagged][: max(0, max_campaigns - len(keep))]
    return {**facts, "campaigns": sorted(keep, key=lambda c: c["external_id"])}


class CampaignAnalyst(BaseAgent):
    name = "analyst"
    task = "analyst"
    prompt_name = "analyst"
    output_schema = AnalystOutput
    description = "Analyses campaign data, finds underperformers, anomalies and funnel bottlenecks."

    def run(self, db: Session, *, campaign_ids: list[uuid.UUID] | None = None,
            autonomy_level: int = 1) -> tuple[AgentRun, dict]:
        df = load_frame(db, campaign_ids)
        if df.empty:
            raise ValidationFailed("No campaign data to analyse. Upload a CSV or run the seed script first.")
        facts = compact_facts(analyze_portfolio(df))
        p = facts["portfolio"]
        summary = (f"{p['campaign_count']} campaigns, {p['date_range']['start']}..{p['date_range']['end']}, "
                   f"spend {p['totals']['spend']:,.2f}")
        run, out, log = self.call_llm(
            db, context={"facts": facts}, prompt_values={"facts": facts}, autonomy_level=autonomy_level,
            input_summary=summary, campaign_id=campaign_ids[0] if campaign_ids and len(campaign_ids) == 1 else None,
            run_input={"campaign_ids": [str(c) for c in campaign_ids or []]},
        )
        analysis = out.model_dump()
        grounding = grounding_report(analysis, facts)
        log.add("Evidence grounding checked", **{k: grounding[k] for k in ("evidence_items", "ungrounded")},
                level="warning" if grounding["ungrounded"] else "info")
        output = {"analysis": analysis, "facts": facts, "grounding": grounding}
        self.finish(db, run, log, output,
                    f"{len(analysis['performance_problems'])} problems, {len(analysis['opportunities'])} "
                    f"opportunities; grounding {grounding['grounding_rate']}")
        return run, output
