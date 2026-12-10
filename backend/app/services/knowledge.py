"""Knowledge base: store and retrieve lessons.

Retrieval is a transparent lexical ranker (BM25-style term weighting over
title + content + tags) with boosts for matching channel and KPI. It is
deterministic and needs no embedding model; swapping in pgvector embeddings
is listed as a future improvement.
"""

from __future__ import annotations

import math
import re
import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import KnowledgeEntry

_TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an the and or of to in on for with by is are was were be this that it its as at from vs into "
           "than then not no".split())
LESSON_TYPES = ("success", "failure", "inconclusive", "insight", "feedback", "recommendation")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in STOP and len(t) > 1]


def _doc_text(e: KnowledgeEntry) -> str:
    return f"{e.title} {e.title} {e.content} {' '.join(e.tags or [])} {e.channel or ''} {e.kpi or ''}"


def search(db: Session, query: str = "", *, channel: str | None = None, kpi: str | None = None,
           lesson_type: str | None = None, limit: int = 5, track: bool = False) -> list[dict]:
    stmt = select(KnowledgeEntry)
    if lesson_type:
        stmt = stmt.where(KnowledgeEntry.lesson_type == lesson_type)
    entries = list(db.scalars(stmt.order_by(KnowledgeEntry.created_at.desc()).limit(2000)))
    if not entries:
        return []
    q = tokenize(query)
    docs = [tokenize(_doc_text(e)) for e in entries]
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / n or 1
    df = Counter(t for d in docs for t in set(d))
    k1, b = 1.4, 0.75
    scored = []
    for e, d in zip(entries, docs, strict=True):
        tf = Counter(d)
        score = 0.0
        for t in set(q):
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avgdl))
        if channel and e.channel == channel:
            score += 1.5
        if kpi and e.kpi == kpi:
            score += 1.0
        if not q and not channel and not kpi:
            score = 0.001  # plain listing, newest first
        if score > 0:
            scored.append((score, e))
    scored.sort(key=lambda x: -x[0])
    top = scored[:limit]
    if track and top:
        for _, e in top:
            e.times_retrieved = (e.times_retrieved or 0) + 1
        db.commit()
    return [{**serialize(e), "relevance": round(s, 3)} for s, e in top]


def serialize(e: KnowledgeEntry) -> dict:
    return {
        "id": str(e.id), "title": e.title, "content": e.content, "lesson_type": e.lesson_type,
        "tags": e.tags or [], "channel": e.channel, "kpi": e.kpi, "source": e.source,
        "experiment_id": str(e.experiment_id) if e.experiment_id else None,
        "hypothesis_id": str(e.hypothesis_id) if e.hypothesis_id else None,
        "outcome": e.outcome, "times_retrieved": e.times_retrieved,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def add_lesson(db: Session, *, title: str, content: str, lesson_type: str, tags: list[str] | None = None,
               channel: str | None = None, kpi: str | None = None, source: str = "manual",
               experiment_id: uuid.UUID | None = None, hypothesis_id: uuid.UUID | None = None,
               outcome: dict | None = None, commit: bool = True) -> KnowledgeEntry:
    e = KnowledgeEntry(title=title.strip()[:200], content=content.strip(), lesson_type=lesson_type,
                       tags=sorted({t.strip().lower()[:40] for t in (tags or []) if t.strip()})[:10],
                       channel=channel, kpi=kpi, source=source, experiment_id=experiment_id,
                       hypothesis_id=hypothesis_id, outcome=outcome)
    db.add(e)
    if commit:
        db.commit()
    return e


def count(db: Session) -> int:
    return db.scalar(select(func.count(KnowledgeEntry.id))) or 0
