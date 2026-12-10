"""Experiment lifecycle: draft -> approved -> completed (simulated) -> evaluated.

Execution is *always simulated*. The simulator draws outcomes from a seeded
binomial model; nothing ever reaches an ad platform.
"""

from __future__ import annotations

import uuid

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agents.evaluator import ExperimentEvaluator
from app.analytics.engine import campaign_summaries, load_frame
from app.analytics.stats import evaluate_experiment, required_sample_size
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.database.base import utcnow
from app.models import Campaign, Experiment, ExperimentResult, ExperimentVariant, Hypothesis, KnowledgeEntry
from app.services import knowledge
from app.services.autonomy import audit, authorize, get_autonomy

DEFAULT_DURATION_DAYS = 14
OPTIMISM_DISCOUNT = 0.5  # agent impact estimates are treated as optimistic in simulation
DEFAULT_BASELINE = 0.03


def get_experiment(db: Session, experiment_id: uuid.UUID) -> Experiment:
    exp = db.scalar(select(Experiment).where(Experiment.id == experiment_id)
                    .options(selectinload(Experiment.variants), selectinload(Experiment.results),
                             selectinload(Experiment.hypothesis))
                    .execution_options(populate_existing=True))
    if exp is None:
        raise NotFoundError("Experiment not found.")
    return exp


def create_experiment(db: Session, *, hypothesis_id: uuid.UUID, name: str | None = None,
                      control: dict | None = None, variant: dict | None = None, variant_source: str = "manual",
                      created_by: str = "user") -> Experiment:
    authorize(db, "create_experiment_draft", actor=created_by, entity_type="hypothesis",
              entity_id=str(hypothesis_id))
    h = db.get(Hypothesis, hypothesis_id)
    if h is None:
        raise NotFoundError("Hypothesis not found.")
    if h.status == "rejected":
        raise ConflictError("Cannot create an experiment from a rejected hypothesis.")
    exp = Experiment(
        hypothesis_id=h.id, campaign_id=h.campaign_id, name=(name or f"Test: {h.title}")[:200],
        status="draft", primary_kpi=h.primary_kpi, created_by=created_by, simulation_config={},
    )
    exp.variants = [
        ExperimentVariant(name="Control", is_control=True, source="current",
                          content=control or {"description": "Current experience (no change)."}),
        ExperimentVariant(name="Variant B", is_control=False, source=variant_source,
                          content=variant or {"description": h.proposed_change}),
    ]
    db.add(exp)
    db.commit()
    audit(db, actor=created_by, action="create_experiment_draft", outcome="executed", entity_type="experiment",
          entity_id=str(exp.id))
    return exp


def update_variant(db: Session, experiment_id: uuid.UUID, variant_id: uuid.UUID, content: dict,
                   name: str | None = None) -> Experiment:
    exp = get_experiment(db, experiment_id)
    if exp.status not in ("draft",):
        raise ConflictError("Variants can only be edited while the experiment is a draft.")
    v = next((v for v in exp.variants if v.id == variant_id), None)
    if v is None:
        raise NotFoundError("Variant not found.")
    v.content = content
    if name:
        v.name = name[:100]
    v.source = "edited" if v.source != "current" else v.source
    db.commit()
    return exp


def approve_experiment(db: Session, experiment_id: uuid.UUID, *, approver: str = "user",
                       auto: bool = False) -> Experiment:
    exp = get_experiment(db, experiment_id)
    action = "auto_approve_experiment" if auto else "approve_experiment"
    authorize(db, action, actor=approver, entity_type="experiment", entity_id=str(exp.id))
    if exp.status != "draft":
        raise ConflictError(f"Only draft experiments can be approved (current status: {exp.status}).")
    exp.status = "approved"
    exp.approved_at = utcnow()
    exp.approved_by = approver
    if exp.hypothesis and exp.hypothesis.status == "proposed":
        exp.hypothesis.status = "approved"
    db.commit()
    audit(db, actor=approver, action=action, outcome="executed", entity_type="experiment", entity_id=str(exp.id))
    return exp


def reject_experiment(db: Session, experiment_id: uuid.UUID, reason: str | None = None) -> Experiment:
    exp = get_experiment(db, experiment_id)
    if exp.status not in ("draft", "approved"):
        raise ConflictError("Only draft or approved experiments can be cancelled.")
    exp.status = "cancelled"
    db.commit()
    audit(db, actor="user", action="cancel_experiment", outcome="executed", entity_type="experiment",
          entity_id=str(exp.id), details={"reason": reason})
    return exp


def _baseline_rate(db: Session, exp: Experiment) -> tuple[float, str]:
    if exp.campaign_id:
        s = campaign_summaries(load_frame(db, [exp.campaign_id]))
        if s:
            k = s[0]["kpis"]
            if exp.primary_kpi == "ctr" and k["ctr"]:
                return k["ctr"] / 100, "campaign CTR"
            if k["conversion_rate"]:
                return k["conversion_rate"] / 100, "campaign conversion rate (conversions / clicks)"
    return DEFAULT_BASELINE, "default baseline"


def _planned_mde(exp: Experiment) -> float:
    """Minimum detectable effect = the low end of the hypothesis' expected lift (min 2%, default 10%)."""
    ei = (exp.hypothesis.expected_impact if exp.hypothesis else {}) or {}
    return max(0.02, float(ei.get("relative_lift_low_pct") or 10) / 100)


def _avg_daily_traffic(db: Session, exp: Experiment) -> float:
    if not exp.campaign_id:
        return 1000.0
    s = campaign_summaries(load_frame(db, [exp.campaign_id]))
    if not s:
        return 1000.0
    t, days = s[0]["totals"], max(1, s[0]["days"])
    return (t["impressions"] if exp.primary_kpi == "ctr" else t["clicks"]) / days


def simulate_experiment(db: Session, experiment_id: uuid.UUID, *, visitors_per_variant: int | None = None,
                        duration_days: int = DEFAULT_DURATION_DAYS, seed: int | None = None,
                        true_lift_pct: float | None = None, actor: str = "user", auto: bool = False) -> Experiment:
    exp = get_experiment(db, experiment_id)
    action = "auto_run_simulation" if auto else "run_simulation"
    settings = authorize(db, action, actor=actor, entity_type="experiment", entity_id=str(exp.id))
    if exp.status != "approved":
        raise ConflictError(f"Experiment must be approved before it is simulated (current: {exp.status}).")
    if len(exp.variants) < 2 or not any(v.is_control for v in exp.variants):
        raise ValidationFailed("Experiment needs a control and at least one variant.")

    baseline, baseline_source = _baseline_rate(db, exp)
    mde = _planned_mde(exp)
    planned = required_sample_size(baseline, mde)
    traffic_n = int(_avg_daily_traffic(db, exp) * duration_days / 2)
    # Plan the test like a real one: run until the pre-computed sample size is reached
    # (unless the caller fixes the sample size), within the configured safety limit.
    n = visitors_per_variant or max(traffic_n, planned or 0)
    capped = n > settings.max_simulated_visitors_per_variant
    n = int(min(max(n, 200), settings.max_simulated_visitors_per_variant))
    seed = int(seed if seed is not None else np.random.SeedSequence().entropy % (2**31 - 1))
    rng = np.random.default_rng(seed)

    if true_lift_pct is None:
        ei = (exp.hypothesis.expected_impact if exp.hypothesis else {}) or {}
        low, high = float(ei.get("relative_lift_low_pct", 0)), float(ei.get("relative_lift_high_pct", 10))
        mid, spread = (low + high) / 2 * OPTIMISM_DISCOUNT, max(2.0, (high - low) / 2)
        true_lift_pct = float(rng.normal(mid, spread))  # may be zero or negative
    variant_rate = float(np.clip(baseline * (1 + true_lift_pct / 100), 0.0001, 0.95))

    db.query(ExperimentResult).filter(ExperimentResult.experiment_id == exp.id).delete()
    for v in exp.variants:
        rate = baseline if v.is_control else variant_rate
        conv = int(rng.binomial(n, rate))
        db.add(ExperimentResult(experiment_id=exp.id, variant_id=v.id, visitors=n, conversions=conv,
                                conversion_rate=round(conv / n, 6), is_simulated=True, simulation_seed=seed))
    exp.simulation_config = {
        "seed": seed, "visitors_per_variant": n, "duration_days": duration_days,
        "planned_sample_size_per_arm": planned, "planned_mde_relative_pct": round(mde * 100, 1),
        "capped_by_safety_limit": capped,
        "baseline_rate": round(baseline, 6), "baseline_source": baseline_source,
        "true_lift_pct_hidden": round(true_lift_pct, 2), "optimism_discount": OPTIMISM_DISCOUNT,
        "unit": "impressions" if exp.primary_kpi == "ctr" else "visitors (clicks)",
        "note": "Simulated outcome. The 'true' lift is drawn at random and hidden from the evaluator.",
    }
    exp.status = "completed"
    exp.evaluation = None
    db.commit()
    audit(db, actor=actor, action=action, outcome="executed", entity_type="experiment", entity_id=str(exp.id),
          details={"seed": seed, "visitors_per_variant": n})
    return get_experiment(db, exp.id)


def evaluate(db: Session, experiment_id: uuid.UUID, *, actor: str = "user",
             evaluator: ExperimentEvaluator | None = None, store_lesson: bool = True) -> Experiment:
    exp = get_experiment(db, experiment_id)
    authorize(db, "evaluate_experiment", actor=actor, entity_type="experiment", entity_id=str(exp.id))
    if exp.status not in ("completed", "evaluated") or not exp.results:
        raise ConflictError("Experiment has no results yet. Run the simulation first.")
    by_variant = {r.variant_id: r for r in exp.results}
    control = next(v for v in exp.variants if v.is_control)
    variant = next(v for v in exp.variants if not v.is_control)
    rc, rv = by_variant[control.id], by_variant[variant.id]
    stats = evaluate_experiment(rc.conversions, rc.visitors, rv.conversions, rv.visitors,
                                mde_relative=_planned_mde(exp),
                                planned_sample_size=(exp.simulation_config or {}).get("planned_sample_size_per_arm"))
    channel = db.get(Campaign, exp.campaign_id).channel if exp.campaign_id else None
    exp_ctx = {"id": str(exp.id), "name": exp.name,
               "hypothesis_title": exp.hypothesis.title if exp.hypothesis else exp.name,
               "primary_kpi": exp.primary_kpi, "channel": channel,
               "variants": [{"name": v.name, "is_control": v.is_control, "content": v.content}
                            for v in exp.variants], "simulated": True}
    level = get_autonomy(db).level
    run, out = (evaluator or ExperimentEvaluator()).run(db, experiment=exp_ctx, stats=stats, autonomy_level=level,
                                                        campaign_id=exp.campaign_id)
    narrative = out["narrative"]
    exp.evaluation = {"stats": stats, **narrative, "agent_run_id": str(run.id),
                      "narrative_consistent_with_stats": out["narrative_consistent_with_stats"]}
    exp.status = "evaluated"
    if exp.hypothesis:
        exp.hypothesis.status = {"supported": "validated", "not_supported": "invalidated"}.get(
            stats["decision"], "inconclusive")
    if store_lesson:
        authorize(db, "store_lesson", actor="evaluator", entity_type="experiment", entity_id=str(exp.id))
        lesson_type = {"supported": "success", "not_supported": "failure"}.get(stats["decision"], "inconclusive")
        fields = dict(title=narrative["lesson_title"], content=narrative["lesson_content"], lesson_type=lesson_type,
                      tags=[*narrative.get("tags", []), "simulated"], channel=channel, kpi=exp.primary_kpi,
                      outcome={k: stats[k] for k in ("decision", "relative_lift_pct", "p_value", "adequately_powered")})
        les = db.scalar(select(KnowledgeEntry).where(KnowledgeEntry.experiment_id == exp.id,
                                                     KnowledgeEntry.source == "experiment"))
        if les:  # re-evaluation updates the experiment's lesson instead of duplicating it
            for k, v in fields.items():
                setattr(les, k, sorted({t.lower() for t in v}) if k == "tags" else v)
        else:
            les = knowledge.add_lesson(db, **fields, source="experiment", experiment_id=exp.id,
                                       hypothesis_id=exp.hypothesis_id, commit=False)
        db.flush()
        exp.evaluation = {**exp.evaluation, "lesson_id": str(les.id)}  # reassign: JSON mutation isn't tracked
    db.commit()
    return get_experiment(db, exp.id)
