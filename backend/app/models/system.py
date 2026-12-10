"""Agent runs, knowledge base, audit log and autonomy settings."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, Timestamps, UUIDPk


class AgentRun(UUIDPk, Timestamps, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_agent_created", "agent_name", "created_at"),)

    agent_name: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(16))
    autonomy_level: Mapped[int] = mapped_column(Integer, default=1)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("campaigns.id", ondelete="SET NULL"), index=True
    )
    input_summary: Mapped[str | None] = mapped_column(Text)
    output_summary: Mapped[str | None] = mapped_column(Text)
    input: Mapped[dict | None] = mapped_column(JSONType)
    output: Mapped[dict | None] = mapped_column(JSONType)
    logs: Mapped[list] = mapped_column(JSONType, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeEntry(UUIDPk, Timestamps, Base):
    __tablename__ = "knowledge_base"

    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    lesson_type: Mapped[str] = mapped_column(String(24), index=True)
    # success | failure | inconclusive | insight | feedback | recommendation
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    channel: Mapped[str | None] = mapped_column(String(32), index=True)
    kpi: Mapped[str | None] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32), default="manual")
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("experiments.id", ondelete="SET NULL"), index=True
    )
    hypothesis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("hypotheses.id", ondelete="SET NULL"), index=True
    )
    outcome: Mapped[dict | None] = mapped_column(JSONType)
    times_retrieved: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(UUIDPk, Timestamps, Base):
    __tablename__ = "audit_logs"

    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    outcome: Mapped[str] = mapped_column(String(16), default="allowed")  # allowed | denied | executed
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSONType)


class AutonomySettings(UUIDPk, Timestamps, Base):
    """Single-row table holding the active autonomy configuration."""

    __tablename__ = "autonomy_settings"

    level: Mapped[int] = mapped_column(Integer, default=1)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, default=False)
    max_auto_experiments_per_day: Mapped[int] = mapped_column(Integer, default=3)
    max_simulated_visitors_per_variant: Mapped[int] = mapped_column(Integer, default=1_000_000)
    allowed_auto_actions: Mapped[list] = mapped_column(JSONType, default=list)
    brand_voice: Mapped[dict] = mapped_column(JSONType, default=dict)
