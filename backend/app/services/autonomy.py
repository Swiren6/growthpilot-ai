"""Autonomy levels and the permission guard.

LEVEL 1 - Suggest:            agents analyse and recommend; nothing is executed.
LEVEL 2 - Human approval:     agents prepare actions; a user must explicitly
                              approve each experiment before it is simulated.
LEVEL 3 - Controlled autonomy: the orchestrator may auto-approve and simulate
                              *predefined low-risk simulated actions* within
                              configurable limits; everything is logged and an
                              emergency stop halts execution immediately.

Actions touching real money or real ad accounts do not exist in this codebase
and are explicitly denied at every level.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import PermissionDenied
from app.database.base import utcnow
from app.models import AuditLog, AutonomySettings, Experiment

# Read-only / advisory actions: allowed at every level.
ADVISORY = {"analyze", "hypothesize", "generate_creative", "evaluate_experiment", "store_lesson",
            "review_hypothesis", "create_experiment_draft"}
# Execution actions (all simulated). Minimum level for a *user-approved* run:
EXECUTION_MIN_LEVEL = {"approve_experiment": 2, "run_simulation": 2}
# Actions the orchestrator may take on its own at level 3 (if enabled in settings).
AUTO_ACTIONS = ("auto_approve_experiment", "auto_run_simulation", "auto_evaluate_experiment")
# Never allowed, regardless of level, approvals or settings.
FORBIDDEN = {"external_ad_change", "spend_budget", "modify_live_campaign", "execute_generated_code",
             "execute_generated_sql", "send_external_message"}

LEVEL_DESCRIPTIONS = {
    1: "Suggest: agents analyse and recommend. No actions are executed.",
    2: "Human approval: agents prepare actions; you approve each experiment before it runs in simulation.",
    3: "Controlled autonomy: predefined low-risk simulated actions run automatically within strict limits.",
}


def get_autonomy(db: Session) -> AutonomySettings:
    s = db.scalar(select(AutonomySettings).limit(1))
    if s is None:
        s = AutonomySettings(level=get_settings().default_autonomy_level, emergency_stop=False,
                             allowed_auto_actions=list(AUTO_ACTIONS), brand_voice={})
        db.add(s)
        db.commit()
    return s


def audit(db: Session, *, actor: str, action: str, outcome: str, entity_type: str | None = None,
          entity_id: str | None = None, details: dict | None = None, commit: bool = True) -> None:
    db.add(AuditLog(actor=actor, action=action, outcome=outcome, entity_type=entity_type, entity_id=entity_id,
                    details=details or {}))
    if commit:
        db.commit()


def authorize(db: Session, action: str, *, actor: str = "user", entity_type: str | None = None,
              entity_id: str | None = None, details: dict | None = None) -> AutonomySettings:
    """Raise PermissionDenied (and audit it) unless ``action`` is allowed now."""
    s = get_autonomy(db)
    reason: str | None = None
    if action in FORBIDDEN:
        reason = f"'{action}' is permanently disabled: GrowthPilot never touches real money or ad accounts."
    elif action in ADVISORY:
        reason = None
    elif action in EXECUTION_MIN_LEVEL:
        if s.emergency_stop:
            reason = "Emergency stop is active. Execution is halted until it is released in Settings."
        elif s.level < EXECUTION_MIN_LEVEL[action]:
            reason = (f"Autonomy level {s.level} (Suggest) does not allow execution. "
                      f"Switch to level 2 (Human approval) in Settings to approve and simulate experiments.")
    elif action in AUTO_ACTIONS:
        if s.emergency_stop:
            reason = "Emergency stop is active."
        elif s.level < 3:
            reason = f"Automatic execution requires autonomy level 3 (current: {s.level})."
        elif action not in (s.allowed_auto_actions or []):
            reason = f"'{action}' is not in the allowed automatic actions list."
        elif action == "auto_approve_experiment":
            since = utcnow() - timedelta(days=1)
            n = db.scalar(select(func.count(Experiment.id)).where(
                Experiment.approved_by == "orchestrator", Experiment.approved_at >= since)) or 0
            if n >= s.max_auto_experiments_per_day:
                reason = f"Daily limit reached: {n}/{s.max_auto_experiments_per_day} automatic experiments."
    else:
        reason = f"Unknown action '{action}' is denied by default."

    if reason:
        audit(db, actor=actor, action=action, outcome="denied", entity_type=entity_type, entity_id=entity_id,
              details={**(details or {}), "reason": reason, "level": s.level})
        raise PermissionDenied(reason, {"action": action, "autonomy_level": s.level,
                                        "emergency_stop": s.emergency_stop})
    audit(db, actor=actor, action=action, outcome="allowed", entity_type=entity_type, entity_id=entity_id,
          details={**(details or {}), "level": s.level})
    return s
