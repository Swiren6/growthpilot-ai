from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.analytics import engine
from app.core.errors import ValidationFailed
from app.database.session import get_db
from app.schemas.api import AnalyzeRequest

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview", summary="Portfolio totals, KPIs, channel comparison and daily trend")
def overview(db: Session = Depends(get_db)):
    df = engine.load_frame(db)
    return {**engine.overview(df), "channels": engine.channel_comparison(df), "daily": engine.daily_trend(df)}


@router.get("/campaigns", summary="Per-campaign KPI summaries and benchmarks")
def campaigns(db: Session = Depends(get_db)):
    s = engine.campaign_summaries(engine.load_frame(db))
    return {"campaigns": s, "benchmarks": engine.benchmarks(s)}


@router.post("/analyze", summary="Deterministic analysis (no LLM): underperformers, anomalies, bottlenecks, trends")
def analyze(body: AnalyzeRequest | None = None, db: Session = Depends(get_db)):
    df = engine.load_frame(db, body.campaign_ids if body else None)
    if df.empty:
        raise ValidationFailed("No campaign data to analyse.")
    return engine.analyze_portfolio(df)
