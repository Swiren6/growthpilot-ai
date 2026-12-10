from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models import AuditLog
from app.schemas.api import AutonomyOut, AutonomyUpdate, EmergencyStopRequest
from app.services.autonomy import LEVEL_DESCRIPTIONS, audit, get_autonomy

router = APIRouter(prefix="/api", tags=["system"])
_STARTED = time.time()


@router.get("/health", summary="Liveness + database connectivity")
def health(db: Session = Depends(get_db)):
    s = get_settings()
    db_ok, db_error = True, None
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - exercised when DB is down
        db_ok, db_error = False, type(exc).__name__
    return {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unavailable",
            "database_error": db_error, "llm_provider": s.effective_llm_provider,
            "llm_provider_requested": s.llm_provider, "environment": s.environment,
            "uptime_seconds": int(time.time() - _STARTED), "version": "1.0.0"}


def _autonomy_out(db: Session) -> AutonomyOut:
    s = get_settings()
    a = get_autonomy(db)
    out = AutonomyOut.model_validate(a)
    out.level_descriptions = LEVEL_DESCRIPTIONS
    out.llm_provider = s.effective_llm_provider
    out.llm_model = s.effective_llm_model
    return out


@router.get("/settings/autonomy", response_model=AutonomyOut, tags=["settings"])
def get_autonomy_settings(db: Session = Depends(get_db)):
    return _autonomy_out(db)


@router.put("/settings/autonomy", response_model=AutonomyOut, tags=["settings"])
def update_autonomy(body: AutonomyUpdate, db: Session = Depends(get_db)):
    a = get_autonomy(db)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(a, k, v)
    db.commit()
    audit(db, actor="user", action="update_autonomy_settings", outcome="executed", entity_type="settings",
          details={k: v for k, v in changes.items() if k != "brand_voice"})
    return _autonomy_out(db)


@router.post("/settings/emergency-stop", response_model=AutonomyOut, tags=["settings"],
             summary="Activate or release the emergency stop (halts all execution)")
def emergency_stop(body: EmergencyStopRequest, db: Session = Depends(get_db)):
    a = get_autonomy(db)
    a.emergency_stop = body.active
    db.commit()
    audit(db, actor="user", action="emergency_stop_on" if body.active else "emergency_stop_off",
          outcome="executed", entity_type="settings", details={"reason": body.reason})
    return _autonomy_out(db)


@router.get("/audit-logs", tags=["settings"], summary="Execution audit log")
def audit_logs(db: Session = Depends(get_db), outcome: str | None = Query(default=None, max_length=16),
               page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200)):
    stmt = select(AuditLog)
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": [{"id": str(r.id), "actor": r.actor, "action": r.action, "outcome": r.outcome,
                       "entity_type": r.entity_type, "entity_id": r.entity_id, "details": r.details,
                       "created_at": r.created_at.isoformat()} for r in rows],
            "total": total, "page": page, "page_size": page_size}


@router.post("/evals/run", tags=["evals"], dependencies=[Depends(rate_limit)],
             summary="Run the agent evaluation suite (uses the mock provider unless use_configured_provider=true)")
def run_evals(use_configured_provider: bool = False):
    from app.evals.suite import run_suite

    return run_suite(use_configured_provider=use_configured_provider, write_report=True)


@router.get("/evals/latest", tags=["evals"], summary="Most recent evaluation report")
def latest_eval():
    from app.evals.suite import load_latest_report

    return load_latest_report()
