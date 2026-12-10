from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import KnowledgeEntry
from app.schemas.api import LessonCreate
from app.services import knowledge
from app.services.autonomy import audit

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/lessons", summary="List lessons (newest first)")
def lessons(db: Session = Depends(get_db), lesson_type: str | None = Query(default=None, max_length=24),
            channel: str | None = Query(default=None, max_length=32),
            page: int = Query(default=1, ge=1), page_size: int = Query(default=30, ge=1, le=100)):
    stmt = select(KnowledgeEntry)
    if lesson_type:
        stmt = stmt.where(KnowledgeEntry.lesson_type == lesson_type)
    if channel:
        stmt = stmt.where(KnowledgeEntry.channel == channel)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(KnowledgeEntry.created_at.desc()).offset((page - 1) * page_size)
                       .limit(page_size))
    counts = dict(db.execute(select(KnowledgeEntry.lesson_type, func.count()).group_by(KnowledgeEntry.lesson_type))
                  .all())
    return {"items": [knowledge.serialize(e) for e in items], "total": total, "page": page,
            "page_size": page_size, "counts_by_type": counts}


@router.post("/lessons", status_code=201, summary="Add a lesson manually")
def add(body: LessonCreate, db: Session = Depends(get_db)):
    e = knowledge.add_lesson(db, title=body.title, content=body.content, lesson_type=body.lesson_type,
                             tags=body.tags, channel=body.channel, kpi=body.kpi, source="manual")
    audit(db, actor="user", action="add_lesson", outcome="executed", entity_type="knowledge", entity_id=str(e.id))
    return knowledge.serialize(e)


@router.get("/search", summary="Relevance-ranked lesson search")
def search(q: str = Query(default="", max_length=300), channel: str | None = Query(default=None, max_length=32),
           kpi: str | None = Query(default=None, max_length=32), limit: int = Query(default=10, ge=1, le=50),
           db: Session = Depends(get_db)):
    return {"query": q, "results": knowledge.search(db, q, channel=channel, kpi=kpi, limit=limit)}
