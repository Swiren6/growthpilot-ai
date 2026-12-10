"""Request / response models for the HTTP API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agents import BrandVoice


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- campaigns
class CampaignOut(ORM):
    id: uuid.UUID
    external_id: str
    name: str
    channel: str
    objective: str
    status: str
    start_date: date | None
    end_date: date | None
    is_synthetic: bool
    source: str
    created_at: datetime


class CampaignWithKpis(CampaignOut):
    totals: dict[str, float] | None = None
    kpis: dict[str, float | None] | None = None
    funnel: dict[str, float | None] | None = None


class MetricOut(ORM):
    date: date
    impressions: int
    clicks: int
    spend: float
    leads: int
    conversions: int
    revenue: float
    ctr: float | None = None
    cpc: float | None = None
    cpl: float | None = None
    conversion_rate: float | None = None
    roas: float | None = None


class CampaignDetail(CampaignWithKpis):
    daily: list[MetricOut]


class UploadReport(BaseModel):
    rows_received: int
    rows_imported: int
    rows_rejected: int
    campaigns_created: int
    campaigns_updated: int
    errors: list[dict]
    warnings: list[str]


# ---------------------------------------------------------------- agents
class AnalyzeRequest(BaseModel):
    campaign_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)


class HypothesizeRequest(BaseModel):
    analysis_run_id: uuid.UUID | None = Field(
        default=None, description="Analyst run to build on. If omitted, a fresh analysis is run first."
    )
    campaign_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)


class CreativeRequest(BaseModel):
    brief: str = Field(min_length=5, max_length=2000)
    brand_voice: BrandVoice | None = None
    campaign_id: uuid.UUID | None = None
    hypothesis_id: uuid.UUID | None = None


class AgentRunOut(ORM):
    id: uuid.UUID
    agent_name: str
    status: str
    provider: str
    model: str | None
    prompt_version: str | None
    autonomy_level: int
    campaign_id: uuid.UUID | None
    input_summary: str | None
    output_summary: str | None
    error: str | None
    duration_ms: int | None
    created_at: datetime
    finished_at: datetime | None


class AgentRunDetail(AgentRunOut):
    input: dict | None
    output: dict | None
    logs: list


class AgentResult(BaseModel):
    run: AgentRunOut
    output: dict[str, Any]


class PipelineRequest(BaseModel):
    campaign_ids: list[uuid.UUID] | None = None


# ---------------------------------------------------------------- hypotheses
class HypothesisOut(ORM):
    id: uuid.UUID
    campaign_id: uuid.UUID | None
    agent_run_id: uuid.UUID | None
    title: str
    problem: str
    evidence: list
    proposed_change: str
    expected_impact: dict
    estimated_cost: str
    confidence: float
    primary_kpi: str
    validation_method: str
    impact_score: float
    confidence_score: float
    ease_score: float
    priority_score: float
    status: str
    reviewer_note: str | None
    lessons_used: list
    created_at: datetime


class ReviewRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    create_experiment: bool = True


# ---------------------------------------------------------------- experiments
class VariantOut(ORM):
    id: uuid.UUID
    name: str
    is_control: bool
    content: dict
    source: str


class ResultOut(ORM):
    variant_id: uuid.UUID
    visitors: int
    conversions: int
    conversion_rate: float
    is_simulated: bool
    simulation_seed: int | None


class ExperimentOut(ORM):
    id: uuid.UUID
    hypothesis_id: uuid.UUID | None
    campaign_id: uuid.UUID | None
    name: str
    status: str
    primary_kpi: str
    approved_at: datetime | None
    approved_by: str | None
    created_by: str
    simulation_config: dict
    evaluation: dict | None
    created_at: datetime
    variants: list[VariantOut]
    results: list[ResultOut]
    hypothesis_title: str | None = None


class VariantContent(BaseModel):
    headline: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=2000)
    cta: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=2000)


class ExperimentCreate(BaseModel):
    hypothesis_id: uuid.UUID
    name: str | None = Field(default=None, max_length=200)
    control: VariantContent | None = None
    variant: VariantContent | None = None


class VariantUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    content: VariantContent


class SimulateRequest(BaseModel):
    visitors_per_variant: int | None = Field(default=None, ge=200, le=5_000_000)
    duration_days: int = Field(default=14, ge=1, le=90)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 2)
    true_lift_pct: float | None = Field(default=None, ge=-90, le=300,
                                        description="Override the hidden true effect (for demos/tests).")


# ---------------------------------------------------------------- knowledge
LessonType = Literal["success", "failure", "inconclusive", "insight", "feedback", "recommendation"]


class LessonCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=10, max_length=5000)
    lesson_type: LessonType
    tags: list[str] = Field(default_factory=list, max_length=10)
    channel: str | None = Field(default=None, max_length=32)
    kpi: Literal["ctr", "cpc", "cpl", "conversion_rate", "roas"] | None = None


# ---------------------------------------------------------------- settings
class AutonomyOut(ORM):
    level: int
    emergency_stop: bool
    max_auto_experiments_per_day: int
    max_simulated_visitors_per_variant: int
    allowed_auto_actions: list[str]
    brand_voice: dict
    level_descriptions: dict[int, str] = {}
    llm_provider: str = "mock"
    llm_model: str | None = None


class AutonomyUpdate(BaseModel):
    level: int | None = Field(default=None, ge=1, le=3)
    max_auto_experiments_per_day: int | None = Field(default=None, ge=0, le=20)
    max_simulated_visitors_per_variant: int | None = Field(default=None, ge=200, le=5_000_000)
    allowed_auto_actions: list[Literal["auto_approve_experiment", "auto_run_simulation",
                                       "auto_evaluate_experiment"]] | None = None
    brand_voice: BrandVoice | None = None


class EmergencyStopRequest(BaseModel):
    active: bool
    reason: str | None = Field(default=None, max_length=500)
