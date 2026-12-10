from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.compliance import has_guarantee_language
from app.agents.grounding import grounding_report
from app.core.errors import NotFoundError, ValidationFailed
from app.database.base import utcnow
from app.models import AgentRun, Campaign, Hypothesis
from app.schemas.agents import StrategistOutput
from app.services import knowledge
from app.services.prioritization import ice_scores


def retrieve_lessons(db: Session, analysis: dict, facts: dict, limit: int = 6) -> list[dict]:
    """Retrieve lessons relevant to the analyst's problems (lexical + channel/KPI boosts)."""
    by_ext = {c["external_id"]: c for c in facts.get("campaigns", [])}
    found: dict[str, dict] = {}
    for p in analysis.get("performance_problems", []):  # all problems (max 10 by schema)
        c = by_ext.get(p["campaign_external_id"])
        metrics = {e["metric"] for e in p.get("evidence", [])}
        kpi = next((m for m in ("ctr", "conversion_rate", "roas", "cpl", "cpc") if m in metrics), None)
        if "click_to_lead_rate" in metrics or "lead_to_conversion_rate" in metrics:
            kpi = "conversion_rate"
        for les in knowledge.search(db, f"{p['title']} {p['description']}", channel=c["channel"] if c else None,
                                    kpi=kpi, limit=2, track=True):
            if les["relevance"] >= 1.0:
                found.setdefault(les["id"], les)
    return sorted(found.values(), key=lambda x: -x["relevance"])[:limit]


class GrowthStrategist(BaseAgent):
    name = "strategist"
    task = "strategist"
    prompt_name = "strategist"
    output_schema = StrategistOutput
    description = "Turns analyst findings and past lessons into three prioritised, testable hypotheses."

    def run(self, db: Session, *, analysis_run_id: uuid.UUID, autonomy_level: int = 1) -> tuple[AgentRun, dict]:
        source = db.get(AgentRun, analysis_run_id)
        if source is None or source.agent_name != "analyst":
            raise NotFoundError("Analyst run not found.")
        if source.status != "succeeded" or not source.output:
            raise ValidationFailed("The analyst run did not succeed; run the analysis again.")
        analysis, facts = source.output["analysis"], source.output["facts"]
        lessons = retrieve_lessons(db, analysis, facts)
        lessons_for_prompt = [{k: les[k] for k in ("title", "content", "lesson_type", "channel", "kpi")}
                              for les in lessons]
        run, out, log = self.call_llm(
            db, context={"analysis": analysis, "facts": facts, "lessons": lessons_for_prompt},
            prompt_values={"analysis": analysis, "facts": facts, "lessons": lessons_for_prompt},
            autonomy_level=autonomy_level,
            input_summary=f"Analyst run {analysis_run_id}; {len(lessons)} lesson(s) retrieved",
            run_input={"analysis_run_id": str(analysis_run_id), "lesson_ids": [les["id"] for les in lessons]},
        )
        log.add(f"Retrieved {len(lessons)} lesson(s) from the knowledge base",
                titles=[les["title"] for les in lessons])
        data = out.model_dump()
        grounding = grounding_report(data, facts)
        log.add("Evidence grounding checked", ungrounded=grounding["ungrounded"],
                level="warning" if grounding["ungrounded"] else "info")

        campaigns = {c.external_id: c.id for c in db.scalars(select(Campaign))}
        batch_time = utcnow()  # one timestamp per batch so listings group and rank cleanly
        rows = []
        for h in data["hypotheses"]:
            if has_guarantee_language(h["expected_impact"]["uncertainty_note"] + " " + h["proposed_change"]):
                log.add(f"Guarantee language detected in '{h['title']}'", level="warning")
            scores = ice_scores(h["expected_impact"], h["confidence"], h["estimated_cost"])
            rows.append(Hypothesis(
                campaign_id=campaigns.get(h.get("target_campaign_external_id") or ""), agent_run_id=run.id,
                title=h["title"], problem=h["problem"], evidence=h["evidence"],
                proposed_change=h["proposed_change"],
                expected_impact={**h["expected_impact"], "cost_rationale": h["cost_rationale"]},
                estimated_cost=h["estimated_cost"], confidence=h["confidence"], primary_kpi=h["primary_kpi"],
                validation_method=h["validation_method"], lessons_used=h.get("lessons_considered", []),
                status="proposed", created_at=batch_time, updated_at=batch_time, **scores,
            ))
        db.add_all(rows)
        db.flush()
        rows.sort(key=lambda r: -r.priority_score)
        output = {
            "hypothesis_ids": [str(r.id) for r in rows],
            "hypotheses": data["hypotheses"],
            "lessons_retrieved": [{"id": les["id"], "title": les["title"], "relevance": les["relevance"]}
                                  for les in lessons],
            "grounding": grounding,
        }
        self.finish(db, run, log, output, "Ranked: " + " | ".join(f"{r.priority_score:.2f} {r.title}" for r in rows))
        return run, output
