"""Hypotheses, experiments, variants and results."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, Timestamps, UUIDPk


class Hypothesis(UUIDPk, Timestamps, Base):
    __tablename__ = "hypotheses"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )

    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("campaigns.id", ondelete="SET NULL"), index=True
    )
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agent_runs.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    problem: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSONType, default=list)
    proposed_change: Mapped[str] = mapped_column(Text)
    expected_impact: Mapped[dict] = mapped_column(JSONType, default=dict)
    estimated_cost: Mapped[str] = mapped_column(String(16))  # low | medium | high
    confidence: Mapped[float] = mapped_column(Float)
    primary_kpi: Mapped[str] = mapped_column(String(32))
    validation_method: Mapped[str] = mapped_column(Text)
    # ICE prioritisation (computed deterministically by the prioritisation service)
    impact_score: Mapped[float] = mapped_column(Float, default=0)
    confidence_score: Mapped[float] = mapped_column(Float, default=0)
    ease_score: Mapped[float] = mapped_column(Float, default=0)
    priority_score: Mapped[float] = mapped_column(Float, default=0, index=True)
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    lessons_used: Mapped[list] = mapped_column(JSONType, default=list)

    experiments: Mapped[list[Experiment]] = relationship(back_populates="hypothesis")


class Experiment(UUIDPk, Timestamps, Base):
    __tablename__ = "experiments"

    hypothesis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("hypotheses.id", ondelete="SET NULL"), index=True
    )
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("campaigns.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    # draft -> approved -> completed (simulated) -> evaluated ; or rejected/cancelled
    primary_kpi: Mapped[str] = mapped_column(String(32), default="conversion_rate")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(64))
    simulation_config: Mapped[dict] = mapped_column(JSONType, default=dict)
    evaluation: Mapped[dict | None] = mapped_column(JSONType)
    created_by: Mapped[str] = mapped_column(String(32), default="user")

    hypothesis: Mapped[Hypothesis | None] = relationship(back_populates="experiments")
    variants: Mapped[list[ExperimentVariant]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", passive_deletes=True,
        order_by="ExperimentVariant.is_control.desc()",
    )
    results: Mapped[list[ExperimentResult]] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", passive_deletes=True
    )


class ExperimentVariant(UUIDPk, Timestamps, Base):
    __tablename__ = "experiment_variants"

    experiment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("experiments.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    is_control: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[dict] = mapped_column(JSONType, default=dict)
    source: Mapped[str] = mapped_column(String(32), default="manual")

    experiment: Mapped[Experiment] = relationship(back_populates="variants")


class ExperimentResult(UUIDPk, Timestamps, Base):
    __tablename__ = "experiment_results"
    __table_args__ = (
        CheckConstraint("visitors >= 0 AND conversions >= 0 AND conversions <= visitors", name="valid_counts"),
    )

    experiment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("experiments.id", ondelete="CASCADE"), index=True
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("experiment_variants.id", ondelete="CASCADE"), index=True
    )
    visitors: Mapped[int] = mapped_column(Integer)
    conversions: Mapped[int] = mapped_column(Integer)
    conversion_rate: Mapped[float] = mapped_column(Float)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_seed: Mapped[int | None] = mapped_column(Integer)

    experiment: Mapped[Experiment] = relationship(back_populates="results")
