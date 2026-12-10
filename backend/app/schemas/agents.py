"""Structured output contracts for every agent.

LLM responses are validated against these Pydantic models. Anything that does
not validate is rejected (and retried once with the validation error) — it is
never stored or acted on.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

KpiName = Literal["ctr", "cpc", "cpl", "conversion_rate", "roas"]
Severity = Literal["low", "medium", "high"]
CostLevel = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class EvidenceItem(_Strict):
    """A single number taken from the deterministic fact sheet."""

    campaign_external_id: str | None = Field(
        default=None, description="Campaign ID such as CMP-001; 'PORTFOLIO' for totals, 'BENCHMARK' for medians."
    )
    metric: str = Field(description="Metric key exactly as in the fact sheet, e.g. roas, cpl, click_to_lead_rate.")
    value: float = Field(description="The value copied from the fact sheet. Never computed or estimated.")
    date: str | None = Field(default=None, description="ISO date, only for daily anomaly values.")
    context: str | None = Field(default=None, max_length=300)


# ---------------------------------------------------------------- Analyst ----
class Observation(_Strict):
    statement: str = Field(max_length=500)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=6)


class PerformanceProblem(_Strict):
    campaign_external_id: str
    title: str = Field(max_length=160)
    description: str = Field(max_length=600)
    severity: Severity
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=6)


class Opportunity(_Strict):
    title: str = Field(max_length=160)
    description: str = Field(max_length=600)
    campaign_external_ids: list[str] = Field(default_factory=list, max_length=12)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=6)


class AnalystOutput(_Strict):
    diagnosis: str = Field(max_length=1200, description="2-4 sentence portfolio diagnosis.")
    key_observations: list[Observation] = Field(min_length=1, max_length=8)
    performance_problems: list[PerformanceProblem] = Field(default_factory=list, max_length=10)
    opportunities: list[Opportunity] = Field(default_factory=list, max_length=8)


# ------------------------------------------------------------- Strategist ----
class ExpectedImpact(_Strict):
    kpi: KpiName
    relative_lift_low_pct: float = Field(ge=-100, le=500)
    relative_lift_high_pct: float = Field(ge=-100, le=500)
    uncertainty_note: str = Field(min_length=10, max_length=400)

    @model_validator(mode="after")
    def _ordered(self) -> ExpectedImpact:
        if self.relative_lift_low_pct > self.relative_lift_high_pct:
            raise ValueError("relative_lift_low_pct must be <= relative_lift_high_pct")
        return self


class HypothesisDraft(_Strict):
    title: str = Field(max_length=160)
    target_campaign_external_id: str | None = None
    problem: str = Field(max_length=800)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=6)
    proposed_change: str = Field(max_length=800)
    expected_impact: ExpectedImpact
    estimated_cost: CostLevel
    cost_rationale: str = Field(max_length=300)
    confidence: float = Field(ge=0, le=1)
    primary_kpi: KpiName
    validation_method: str = Field(max_length=600)
    lessons_considered: list[str] = Field(default_factory=list, max_length=10)


class StrategistOutput(_Strict):
    hypotheses: list[HypothesisDraft] = Field(min_length=3, max_length=3)


# --------------------------------------------------------------- Creative ----
class AdCopy(_Strict):
    headline: str = Field(max_length=90)
    body: str = Field(max_length=400)
    cta: str = Field(max_length=30)


class LandingPageCopy(_Strict):
    headline: str = Field(max_length=90)
    subheadline: str = Field(max_length=200)
    bullets: list[str] = Field(min_length=3, max_length=5)
    cta: str = Field(max_length=30)


class CreativeOutput(_Strict):
    hooks: list[str] = Field(min_length=5, max_length=5)
    headlines: list[str] = Field(min_length=3, max_length=3)
    ctas: list[str] = Field(min_length=3, max_length=3)
    ad_copies: list[AdCopy] = Field(min_length=2, max_length=2)
    landing_page: LandingPageCopy
    messaging_improvements: list[str] = Field(min_length=1, max_length=6)


class BrandVoice(_Strict):
    tone: str = Field(default="confident, clear and helpful", max_length=200)
    audience: str = Field(default="growth-minded small business owners", max_length=200)
    product: str = Field(default="GrowthPilot demo product", max_length=200)
    value_proposition: str = Field(default="save time and make better marketing decisions", max_length=300)
    banned_words: list[str] = Field(default_factory=lambda: ["guaranteed", "best ever", "risk-free"], max_length=30)
    must_include: list[str] = Field(default_factory=list, max_length=10)
    reading_level: str = Field(default="plain English", max_length=50)


# -------------------------------------------------------------- Evaluator ----
class EvaluatorNarrative(_Strict):
    summary: str = Field(max_length=900)
    recommendation: str = Field(max_length=500)
    lesson_title: str = Field(max_length=160)
    lesson_content: str = Field(max_length=900)
    tags: list[str] = Field(default_factory=list, max_length=8)
