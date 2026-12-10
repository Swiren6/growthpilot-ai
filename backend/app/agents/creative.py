from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.compliance import creative_compliance
from app.analytics.engine import campaign_summaries, load_frame
from app.core.errors import NotFoundError
from app.models import AgentRun, Hypothesis
from app.schemas.agents import BrandVoice, CreativeOutput
from app.services.autonomy import get_autonomy


class CreativeAgent(BaseAgent):
    name = "creative"
    task = "creative"
    prompt_name = "creative"
    output_schema = CreativeOutput
    description = "Writes hooks, headlines, CTAs, ad copy and landing-page copy in the configured brand voice."

    def run(self, db: Session, *, brief: str, brand_voice: BrandVoice | None = None,
            campaign_id: uuid.UUID | None = None, hypothesis_id: uuid.UUID | None = None,
            autonomy_level: int = 1) -> tuple[AgentRun, dict]:
        if brand_voice is None:
            stored = get_autonomy(db).brand_voice or {}
            brand_voice = BrandVoice(**stored)
        voice = brand_voice.model_dump()
        campaign = None
        if campaign_id:
            s = campaign_summaries(load_frame(db, [campaign_id]))
            if not s:
                raise NotFoundError("Campaign not found or has no data.")
            campaign = s[0]
        hypothesis = None
        if hypothesis_id:
            h = db.get(Hypothesis, hypothesis_id)
            if h is None:
                raise NotFoundError("Hypothesis not found.")
            hypothesis = {"title": h.title, "problem": h.problem, "proposed_change": h.proposed_change,
                          "primary_kpi": h.primary_kpi}
            campaign_id = campaign_id or h.campaign_id
        ctx = {"brief": brief, "brand_voice": voice, "campaign": campaign, "hypothesis": hypothesis}
        run, out, log = self.call_llm(
            db, context=ctx, prompt_values=ctx, autonomy_level=autonomy_level,
            input_summary=f"Brief: {brief[:200]}", campaign_id=campaign_id,
            run_input={"brief": brief, "brand_voice": voice,
                       "hypothesis_id": str(hypothesis_id) if hypothesis_id else None},
        )
        creative = out.model_dump()
        compliance = creative_compliance(creative, voice)
        log.add("Brand/compliance check", compliant=compliance["compliant"], issues=len(compliance["issues"]),
                level="info" if compliance["compliant"] else "warning")
        output = {"creative": creative, "compliance": compliance, "brand_voice": voice}
        self.finish(db, run, log, output, f"5 hooks, 3 headlines, 3 CTAs, 2 ad copies; "
                                          f"compliant={compliance['compliant']}")
        return run, output
