"""Hypotheses and experiments."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, NotFoundError
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models import Experiment, Hypothesis
from app.schemas.api import (
    ExperimentCreate,
    ExperimentOut,
    HypothesisOut,
    Page,
    ReviewRequest,
    SimulateRequest,
    VariantUpdate,
)
from app.services import experiments as svc
from app.services.autonomy import audit, authorize
from app.services.prioritization import FORMULA

hyp_router = APIRouter(prefix="/api/hypotheses", tags=["hypotheses"])
exp_router = APIRouter(prefix="/api/experiments", tags=["experiments"])


# ------------------------------------------------------------- hypotheses ----
@hyp_router.get("", response_model=Page[HypothesisOut], summary="Hypotheses ranked by ICE priority")
def list_hypotheses(db: Session = Depends(get_db), status: str | None = Query(default=None, max_length=16),
                    page: int = Query(default=1, ge=1), page_size: int = Query(default=30, ge=1, le=100)):
    stmt = select(Hypothesis)
    if status:
        stmt = stmt.where(Hypothesis.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(Hypothesis.created_at.desc(), Hypothesis.priority_score.desc())
                       .offset((page - 1) * page_size).limit(page_size))
    return Page(items=list(items), total=total, page=page, page_size=page_size)


@hyp_router.get("/prioritization", summary="How priority scores are computed")
def prioritization():
    return {"framework": "ICE", "formula": FORMULA}


@hyp_router.get("/{hypothesis_id}", response_model=HypothesisOut)
def get_hypothesis(hypothesis_id: uuid.UUID, db: Session = Depends(get_db)):
    h = db.get(Hypothesis, hypothesis_id)
    if h is None:
        raise NotFoundError("Hypothesis not found.")
    return h


def _review(db: Session, hypothesis_id: uuid.UUID, decision: str, note: str | None) -> Hypothesis:
    authorize(db, "review_hypothesis", entity_type="hypothesis", entity_id=str(hypothesis_id))
    h = db.get(Hypothesis, hypothesis_id)
    if h is None:
        raise NotFoundError("Hypothesis not found.")
    if h.status not in ("proposed", "approved", "rejected"):
        raise ConflictError(f"Hypothesis already tested (status: {h.status}).")
    h.status = decision
    h.reviewer_note = note
    db.commit()
    audit(db, actor="user", action=f"hypothesis_{decision}", outcome="executed", entity_type="hypothesis",
          entity_id=str(h.id), details={"note": note})
    return h


@hyp_router.post("/{hypothesis_id}/approve", summary="Approve a hypothesis (optionally creating a draft experiment)")
def approve_hypothesis(hypothesis_id: uuid.UUID, body: ReviewRequest | None = None, db: Session = Depends(get_db)):
    body = body or ReviewRequest()
    h = _review(db, hypothesis_id, "approved", body.note)
    exp_id = None
    if body.create_experiment:
        existing = db.scalar(select(Experiment).where(Experiment.hypothesis_id == h.id,
                                                       Experiment.status != "cancelled"))
        exp_id = existing.id if existing else svc.create_experiment(db, hypothesis_id=h.id).id
    return {"hypothesis": HypothesisOut.model_validate(h), "experiment_id": exp_id}


@hyp_router.post("/{hypothesis_id}/reject", response_model=HypothesisOut)
def reject_hypothesis(hypothesis_id: uuid.UUID, body: ReviewRequest | None = None, db: Session = Depends(get_db)):
    h = _review(db, hypothesis_id, "rejected", body.note if body else None)
    # Rejections are feedback for the agents: store them in the knowledge base.
    from app.services import knowledge

    knowledge.add_lesson(db, title=f"Rejected idea: {h.title}"[:200],
                         content=f"A reviewer rejected this hypothesis. Proposed change: {h.proposed_change} "
                                 f"Reviewer note: {h.reviewer_note or 'none given'}.",
                         lesson_type="feedback", tags=["human-feedback", h.primary_kpi], kpi=h.primary_kpi,
                         source="human_review", hypothesis_id=h.id)
    return h


# ------------------------------------------------------------- experiments ---
def _out(e: Experiment) -> ExperimentOut:
    o = ExperimentOut.model_validate(e)
    o.hypothesis_title = e.hypothesis.title if e.hypothesis else None
    return o


@exp_router.post("", response_model=ExperimentOut, status_code=201, summary="Create a draft experiment")
def create(body: ExperimentCreate, db: Session = Depends(get_db)):
    e = svc.create_experiment(db, hypothesis_id=body.hypothesis_id, name=body.name,
                              control=body.control.model_dump(exclude_none=True) if body.control else None,
                              variant=body.variant.model_dump(exclude_none=True) if body.variant else None)
    return _out(svc.get_experiment(db, e.id))


@exp_router.get("", response_model=Page[ExperimentOut])
def list_experiments(db: Session = Depends(get_db), status: str | None = Query(default=None, max_length=24),
                     page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100)):
    stmt = select(Experiment)
    if status:
        stmt = stmt.where(Experiment.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.options(selectinload(Experiment.variants), selectinload(Experiment.results),
                                    selectinload(Experiment.hypothesis))
                       .order_by(Experiment.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return Page(items=[_out(e) for e in items], total=total, page=page, page_size=page_size)


@exp_router.get("/{experiment_id}", response_model=ExperimentOut)
def get(experiment_id: uuid.UUID, db: Session = Depends(get_db)):
    return _out(svc.get_experiment(db, experiment_id))


@exp_router.patch("/{experiment_id}/variants/{variant_id}", response_model=ExperimentOut,
                  summary="Edit a variant's content (drafts only)")
def edit_variant(experiment_id: uuid.UUID, variant_id: uuid.UUID, body: VariantUpdate, db: Session = Depends(get_db)):
    return _out(svc.update_variant(db, experiment_id, variant_id, body.content.model_dump(exclude_none=True),
                                   body.name))


@exp_router.post("/{experiment_id}/approve", response_model=ExperimentOut,
                 summary="Human approval (requires autonomy level >= 2 and no emergency stop)")
def approve(experiment_id: uuid.UUID, db: Session = Depends(get_db)):
    return _out(svc.approve_experiment(db, experiment_id))


@exp_router.post("/{experiment_id}/cancel", response_model=ExperimentOut)
def cancel(experiment_id: uuid.UUID, db: Session = Depends(get_db)):
    return _out(svc.reject_experiment(db, experiment_id))


@exp_router.post("/{experiment_id}/simulate", response_model=ExperimentOut, dependencies=[Depends(rate_limit)],
                 summary="Run the experiment in simulation (approved experiments only)")
def simulate(experiment_id: uuid.UUID, body: SimulateRequest | None = None, db: Session = Depends(get_db)):
    body = body or SimulateRequest()
    return _out(svc.simulate_experiment(db, experiment_id, visitors_per_variant=body.visitors_per_variant,
                                        duration_days=body.duration_days, seed=body.seed,
                                        true_lift_pct=body.true_lift_pct))


@exp_router.post("/{experiment_id}/evaluate", response_model=ExperimentOut, dependencies=[Depends(rate_limit)],
                 summary="Statistical evaluation + Evaluator agent report; stores a lesson")
def evaluate(experiment_id: uuid.UUID, db: Session = Depends(get_db)):
    return _out(svc.evaluate(db, experiment_id))
