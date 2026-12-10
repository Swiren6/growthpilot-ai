from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.analyst import CampaignAnalyst
from app.agents.creative import CreativeAgent
from app.agents.evaluator import ExperimentEvaluator
from app.agents.strategist import GrowthStrategist
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models import AgentRun
from app.schemas.api import (
    AgentResult,
    AgentRunDetail,
    AgentRunOut,
    AnalyzeRequest,
    CreativeRequest,
    HypothesizeRequest,
    Page,
    PipelineRequest,
)
from app.services import orchestrator
from app.services.autonomy import authorize

router = APIRouter(prefix="/api/agents", tags=["agents"])

AGENTS = [CampaignAnalyst, GrowthStrategist, CreativeAgent, ExperimentEvaluator]


@router.get("", summary="The four agents with status and last execution")
def list_agents(db: Session = Depends(get_db)):
    s = get_settings()
    out = []
    for a in AGENTS:
        last = db.scalar(select(AgentRun).where(AgentRun.agent_name == a.name).order_by(AgentRun.created_at.desc()))
        stats = db.execute(select(AgentRun.status, func.count()).where(AgentRun.agent_name == a.name)
                           .group_by(AgentRun.status)).all()
        out.append({
            "name": a.name, "description": a.description, "prompt": a.prompt_name,
            "output_schema": a.output_schema.__name__,
            "status": "running" if last and last.status == "running" else "idle",
            "last_run": AgentRunOut.model_validate(last).model_dump(mode="json") if last else None,
            "run_counts": {k: v for k, v in stats},
        })
    return {"agents": out, "provider": s.effective_llm_provider,
            "model": s.effective_llm_model}


@router.post("/analyze", response_model=AgentResult, dependencies=[Depends(rate_limit)],
             summary="Run the Campaign Analyst agent")
def analyze(body: AnalyzeRequest | None = None, db: Session = Depends(get_db)):
    s = authorize(db, "analyze")
    run, out = CampaignAnalyst().run(db, campaign_ids=body.campaign_ids if body else None, autonomy_level=s.level)
    return {"run": run, "output": out}


@router.post("/hypothesize", response_model=AgentResult, dependencies=[Depends(rate_limit)],
             summary="Run the Growth Strategist (runs the analyst first if no analysis_run_id is given)")
def hypothesize(body: HypothesizeRequest | None = None, db: Session = Depends(get_db)):
    body = body or HypothesizeRequest()
    s = authorize(db, "hypothesize")
    run_id = body.analysis_run_id
    if run_id is None:
        a_run, _ = CampaignAnalyst().run(db, campaign_ids=body.campaign_ids, autonomy_level=s.level)
        run_id = a_run.id
    run, out = GrowthStrategist().run(db, analysis_run_id=run_id, autonomy_level=s.level)
    return {"run": run, "output": {**out, "analysis_run_id": str(run_id)}}


@router.post("/creative", response_model=AgentResult, dependencies=[Depends(rate_limit)],
             summary="Run the Creative agent")
def creative(body: CreativeRequest, db: Session = Depends(get_db)):
    s = authorize(db, "generate_creative")
    run, out = CreativeAgent().run(db, brief=body.brief, brand_voice=body.brand_voice, campaign_id=body.campaign_id,
                                   hypothesis_id=body.hypothesis_id, autonomy_level=s.level)
    return {"run": run, "output": out}


@router.post("/pipeline", dependencies=[Depends(rate_limit)],
             summary="Run the orchestrated growth loop according to the current autonomy level")
def pipeline(body: PipelineRequest | None = None, db: Session = Depends(get_db)):
    return orchestrator.run_pipeline(db, body.campaign_ids if body else None)


@router.get("/runs", response_model=Page[AgentRunOut], summary="Agent execution history")
def runs(db: Session = Depends(get_db), agent: str | None = Query(default=None, max_length=32),
         status: str | None = Query(default=None, max_length=16), page: int = Query(default=1, ge=1),
         page_size: int = Query(default=20, ge=1, le=100)):
    stmt = select(AgentRun)
    if agent:
        stmt = stmt.where(AgentRun.agent_name == agent)
    if status:
        stmt = stmt.where(AgentRun.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(AgentRun.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return Page(items=list(items), total=total, page=page, page_size=page_size)


@router.get("/runs/{run_id}", response_model=AgentRunDetail, summary="Agent run with full input, output and logs")
def run_detail(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(AgentRun, run_id)
    if r is None:
        raise NotFoundError("Agent run not found.")
    return r
