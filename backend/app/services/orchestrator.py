"""AI orchestrator: coordinates the agents through the growth loop.

    upload -> KPIs -> Analyst -> (lesson retrieval) -> Strategist -> ICE ranking
           -> [human approval] -> Creative -> simulation -> Evaluator -> knowledge base

What happens after ranking depends on the autonomy level:
  1 Suggest           stop after recommendations.
  2 Human approval    prepare a draft experiment (with creative variant) for the
                      top hypothesis and wait for the user to approve it.
  3 Controlled auto   additionally auto-approve, simulate and evaluate, within
                      the configured limits and only for allowed actions.
Every step is recorded as an agent run and in the audit log.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from app.agents.analyst import CampaignAnalyst
from app.agents.creative import CreativeAgent
from app.agents.strategist import GrowthStrategist
from app.core.errors import PermissionDenied
from app.models import Hypothesis
from app.services import experiments as exp_svc
from app.services.autonomy import audit, authorize, get_autonomy

logger = logging.getLogger(__name__)


def run_analysis(db: Session, campaign_ids: list[uuid.UUID] | None = None) -> tuple:
    s = authorize(db, "analyze", actor="orchestrator")
    return CampaignAnalyst().run(db, campaign_ids=campaign_ids, autonomy_level=s.level)


def run_hypotheses(db: Session, analysis_run_id: uuid.UUID) -> tuple:
    s = authorize(db, "hypothesize", actor="orchestrator")
    return GrowthStrategist().run(db, analysis_run_id=analysis_run_id, autonomy_level=s.level)


def run_pipeline(db: Session, campaign_ids: list[uuid.UUID] | None = None) -> dict:
    settings = get_autonomy(db)
    level = settings.level
    steps: list[dict] = []
    audit(db, actor="orchestrator", action="pipeline_started", outcome="executed", details={"level": level})

    a_run, analysis = run_analysis(db, campaign_ids)
    steps.append({"step": "analyze", "agent_run_id": str(a_run.id), "status": "succeeded",
                  "summary": a_run.output_summary})
    s_run, strat = run_hypotheses(db, a_run.id)
    steps.append({"step": "hypothesize", "agent_run_id": str(s_run.id), "status": "succeeded",
                  "summary": s_run.output_summary,
                  "lessons_retrieved": len(strat["lessons_retrieved"])})
    result = {"autonomy_level": level, "analysis_run_id": str(a_run.id), "strategist_run_id": str(s_run.id),
              "hypothesis_ids": strat["hypothesis_ids"], "steps": steps, "experiment_id": None}

    if level == 1:
        steps.append({"step": "stop", "status": "skipped",
                      "summary": "Level 1 (Suggest): recommendations only, no actions prepared."})
        return result

    top = db.get(Hypothesis, uuid.UUID(strat["hypothesis_ids"][0]))
    c_run, creative = CreativeAgent().run(
        db, brief=f"Variant copy for the experiment: {top.title}. {top.proposed_change}",
        hypothesis_id=top.id, autonomy_level=level)
    steps.append({"step": "creative", "agent_run_id": str(c_run.id), "status": "succeeded",
                  "summary": c_run.output_summary})
    ad = creative["creative"]["ad_copies"][0]
    exp = exp_svc.create_experiment(db, hypothesis_id=top.id, variant={**ad, "description": top.proposed_change},
                                    variant_source="creative_agent", created_by="orchestrator")
    result["experiment_id"] = str(exp.id)
    steps.append({"step": "prepare_experiment", "status": "succeeded", "summary": f"Draft experiment '{exp.name}'"})

    if level == 2:
        steps.append({"step": "await_approval", "status": "pending",
                      "summary": "Level 2 (Human approval): approve the draft experiment in the Experiment Hub."})
        return result

    # Level 3: controlled autonomy — each step is independently authorised.
    try:
        exp_svc.approve_experiment(db, exp.id, approver="orchestrator", auto=True)
        steps.append({"step": "auto_approve", "status": "succeeded"})
        exp_svc.simulate_experiment(db, exp.id, actor="orchestrator", auto=True)
        steps.append({"step": "auto_simulate", "status": "succeeded"})
        authorize(db, "auto_evaluate_experiment", actor="orchestrator", entity_type="experiment",
                  entity_id=str(exp.id))
        evaluated = exp_svc.evaluate(db, exp.id, actor="orchestrator")
        steps.append({"step": "auto_evaluate", "status": "succeeded",
                      "summary": f"Decision: {evaluated.evaluation['stats']['decision']}"})
    except PermissionDenied as exc:
        steps.append({"step": "halted", "status": "blocked", "summary": exc.message})
    return result
