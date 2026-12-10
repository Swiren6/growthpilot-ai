from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.engine import campaign_summaries, load_frame
from app.analytics.kpis import compute_kpis
from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailed
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models import Campaign
from app.schemas.api import CampaignDetail, CampaignWithKpis, MetricOut, Page, UploadReport
from app.services.autonomy import audit
from app.services.ingestion import ingest_csv

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])

SortKey = Literal["name", "channel", "spend", "revenue", "ctr", "cpc", "cpl", "conversion_rate", "roas", "conversions"]


@router.post("/upload", response_model=UploadReport, status_code=201, dependencies=[Depends(rate_limit)],
             summary="Upload a campaign CSV (one row per campaign per day)")
async def upload_campaigns(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if file.filename and not file.filename.lower().endswith(".csv"):
        raise ValidationFailed("Only .csv files are accepted.")
    limit = int(get_settings().max_upload_mb * 1024 * 1024)
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ValidationFailed(f"File too large: limit is {get_settings().max_upload_mb} MB.")
    report = ingest_csv(db, content, is_synthetic=False, source="upload")
    audit(db, actor="user", action="upload_campaigns", outcome="executed",
          details={"filename": (file.filename or "")[:100], "rows": report.rows_imported})
    return report.as_dict()


@router.get("", response_model=Page[CampaignWithKpis], summary="List campaigns with KPIs (filter, sort, paginate)")
def list_campaigns(
    db: Session = Depends(get_db),
    channel: str | None = Query(default=None, max_length=32),
    search: str | None = Query(default=None, max_length=100),
    sort: SortKey = "spend",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    stmt = select(Campaign)
    if channel:
        stmt = stmt.where(Campaign.channel == channel)
    if search:
        stmt = stmt.where(Campaign.name.ilike(f"%{search}%") | Campaign.external_id.ilike(f"%{search}%"))
    campaigns = list(db.scalars(stmt))
    summaries = {s["campaign_id"]: s for s in campaign_summaries(load_frame(db, [c.id for c in campaigns]))} \
        if campaigns else {}
    items = []
    for c in campaigns:
        s = summaries.get(str(c.id))
        item = CampaignWithKpis.model_validate(c)
        if s:
            item.totals, item.kpis, item.funnel = s["totals"], s["kpis"], s["funnel"]
        items.append(item)

    def key(i: CampaignWithKpis):
        if sort in ("name", "channel"):
            return getattr(i, sort).lower()
        src = i.totals if sort in ("spend", "revenue", "conversions") else i.kpis
        v = (src or {}).get(sort)
        return float("-inf") if v is None else v

    items.sort(key=key, reverse=order == "desc")
    start = (page - 1) * page_size
    return Page(items=items[start:start + page_size], total=len(items), page=page, page_size=page_size)


@router.get("/channels", response_model=list[str], summary="Distinct channels")
def channels(db: Session = Depends(get_db)):
    return sorted(db.scalars(select(Campaign.channel).distinct()))


@router.get("/{campaign_id}", response_model=CampaignDetail, summary="Campaign detail with daily KPIs")
def get_campaign(campaign_id: uuid.UUID, db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if c is None:
        raise NotFoundError("Campaign not found.")
    detail = CampaignDetail.model_validate({**CampaignWithKpis.model_validate(c).model_dump(), "daily": []})
    s = campaign_summaries(load_frame(db, [c.id]))
    if s:
        detail.totals, detail.kpis, detail.funnel = s[0]["totals"], s[0]["kpis"], s[0]["funnel"]
    for m in c.metrics:
        row = {"date": m.date, "impressions": m.impressions, "clicks": m.clicks, "spend": float(m.spend),
               "leads": m.leads, "conversions": m.conversions, "revenue": float(m.revenue)}
        detail.daily.append(MetricOut(**row, **compute_kpis(row)))
    return detail


@router.delete("/{campaign_id}", status_code=204, summary="Delete a campaign and its metrics")
def delete_campaign(campaign_id: uuid.UUID, db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if c is None:
        raise NotFoundError("Campaign not found.")
    ext = c.external_id
    db.delete(c)
    db.commit()
    audit(db, actor="user", action="delete_campaign", outcome="executed", entity_type="campaign",
          entity_id=str(campaign_id), details={"external_id": ext})


def campaign_count(db: Session) -> int:
    return db.scalar(select(func.count(Campaign.id))) or 0
