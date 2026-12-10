from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, Timestamps, UUIDPk

CHANNELS = ("google_search", "meta", "linkedin", "tiktok", "email", "display", "youtube", "other")


class Campaign(UUIDPk, Timestamps, Base):
    __tablename__ = "campaigns"

    external_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str] = mapped_column(String(32), index=True)
    objective: Mapped[str] = mapped_column(String(32), default="conversions")
    status: Mapped[str] = mapped_column(String(16), default="active")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(32), default="synthetic")

    metrics: Mapped[list[CampaignMetric]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan", passive_deletes=True, order_by="CampaignMetric.date"
    )


class CampaignMetric(UUIDPk, Timestamps, Base):
    __tablename__ = "campaign_metrics"
    __table_args__ = (
        UniqueConstraint("campaign_id", "date", name="uq_campaign_metrics_campaign_date"),
        CheckConstraint("impressions >= 0 AND clicks >= 0 AND leads >= 0 AND conversions >= 0", name="non_negative"),
        CheckConstraint("spend >= 0 AND revenue >= 0", name="non_negative_money"),
        CheckConstraint("clicks <= impressions", name="clicks_le_impressions"),
        Index("ix_campaign_metrics_date", "date"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[date] = mapped_column(Date)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    clicks: Mapped[int] = mapped_column(Integer, default=0)
    spend: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    leads: Mapped[int] = mapped_column(Integer, default=0)
    conversions: Mapped[int] = mapped_column(Integer, default=0)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)

    campaign: Mapped[Campaign] = relationship(back_populates="metrics")
