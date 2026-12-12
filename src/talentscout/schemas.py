"""Typed Pydantic contracts for TalentScout AI."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class WorkMode(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNSPECIFIED = "unspecified"


class RunStatus(StrEnum):
    RUNNING = "running"
    AWAITING_INPUT = "awaiting_input"
    NEEDS_INPUT = "needs_input"
    CANCELLED = "cancelled"
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


SUPPORTED_COUNTRIES: dict[str, tuple[str, str]] = {
    "india": ("in", "INR"),
    "in": ("in", "INR"),
    "united states": ("us", "USD"),
    "usa": ("us", "USD"),
    "us": ("us", "USD"),
    "united kingdom": ("gb", "GBP"),
    "uk": ("gb", "GBP"),
    "gb": ("gb", "GBP"),
    "canada": ("ca", "CAD"),
    "ca": ("ca", "CAD"),
    "australia": ("au", "AUD"),
    "au": ("au", "AUD"),
    "germany": ("de", "EUR"),
    "de": ("de", "EUR"),
    "singapore": ("sg", "SGD"),
    "sg": ("sg", "SGD"),
}


def resolve_country(
    location: str | None, explicit_code: str | None = None
) -> tuple[str | None, str | None]:
    """Map known country names/codes to (country_code, default_currency)."""
    if explicit_code:
        key = explicit_code.strip().lower()
        if key in SUPPORTED_COUNTRIES:
            return SUPPORTED_COUNTRIES[key]
    if not location:
        return None, None
    lowered = location.strip().lower()
    if lowered in SUPPORTED_COUNTRIES:
        return SUPPORTED_COUNTRIES[lowered]
    for name, pair in SUPPORTED_COUNTRIES.items():
        if len(name) > 2 and name in lowered:
            return pair
    if any(
        city in lowered
        for city in ("bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "pune", "chennai")
    ):
        return "in", "INR"
    if any(
        state in lowered
        for state in ("texas", "california", "new york", "austin", "seattle", "boston")
    ):
        return "us", "USD"
    return None, None


class HiringRequest(BaseModel):
    role: str = Field(default="", max_length=160)
    city: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    country_code: str | None = Field(default=None, max_length=8)
    seniority: str | None = Field(default=None, max_length=64)
    work_mode: WorkMode = WorkMode.UNSPECIFIED
    currency: str | None = Field(default=None, max_length=8)
    explicit_constraints: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("role", mode="before")
    @classmethod
    def _strip_role(cls, value: Any) -> str:
        return str(value or "").strip()


class Question(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    prompt: str = Field(min_length=3, max_length=240)
    field: str = Field(min_length=1, max_length=40)
    required: bool = True
    choices: list[str] = Field(default_factory=list, max_length=8)


class ClarificationTurn(BaseModel):
    round: int = Field(ge=1, le=5)
    questions: list[Question] = Field(min_length=1, max_length=3)
    answers: dict[str, str] = Field(default_factory=dict)
    vague_reason: str | None = None


class ClarificationDecision(BaseModel):
    is_clear: bool
    reason: str = Field(min_length=1, max_length=300)
    extracted_request: HiringRequest
    questions: list[Question] = Field(default_factory=list, max_length=3)
    assumptions: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _validate_questions_for_ambiguity(self) -> ClarificationDecision:
        if not self.is_clear and not (1 <= len(self.questions) <= 3):
            raise ValueError("Ambiguous requests must provide between 1 and 3 questions.")
        if self.is_clear and self.questions:
            self.questions = []
        return self


class SearchPlan(BaseModel):
    variants: list[str] = Field(min_length=1, max_length=3)
    location: str = Field(min_length=1, max_length=160)
    country_code: str = Field(min_length=2, max_length=8)
    date_window_days: int = Field(default=30, ge=1, le=90)
    target_sample: int = Field(default=100, ge=1, le=300)
    sufficiency_threshold: int = Field(default=30, ge=1, le=300)
    immutable_constraints: list[str] = Field(default_factory=list, max_length=10)


class RunWarning(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=400)
    stage: str = Field(min_length=1, max_length=64)


class UserPreferences(BaseModel):
    currency: str | None = Field(default=None, max_length=8)
    default_work_mode: WorkMode = WorkMode.UNSPECIFIED
    preferred_location: str | None = Field(default=None, max_length=160)


class SearchArgs(BaseModel):
    what: str = Field(min_length=1, max_length=160)
    where: str = Field(min_length=1, max_length=160)
    country_code: str = Field(min_length=2, max_length=8)
    page: int = Field(default=1, ge=1, le=20)
    results_per_page: int = Field(default=50, ge=1, le=50)
    max_days_old: int = Field(default=30, ge=1, le=90)


class Posting(BaseModel):
    canonical_id: str = Field(min_length=1, max_length=160)
    provider_id: str | None = Field(default=None, max_length=128)
    source: str = Field(default="adzuna", max_length=32)
    source_url: str | None = Field(default=None, max_length=500)
    title: str = Field(min_length=1, max_length=240)
    employer: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    created_at: str | None = Field(default=None, max_length=64)
    description_excerpt: str = Field(default="", max_length=1200)
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=8)
    salary_period: str | None = Field(default=None, max_length=32)
    salary_is_predicted: bool = False
    fetched_at: str = Field(min_length=1, max_length=64)
    query_provenance: list[str] = Field(default_factory=list)


class SearchAttempt(BaseModel):
    query: str = Field(min_length=1, max_length=160)
    where: str = Field(min_length=1, max_length=160)
    country_code: str = Field(min_length=2, max_length=8)
    page: int = Field(ge=1)
    max_days_old: int = Field(ge=1, le=90)
    timestamp: str = Field(min_length=1, max_length=64)
    results_count: int = Field(ge=0)
    provider_count: int | None = Field(default=None, ge=0)
    status: Literal[
        "ok",
        "empty",
        "rate_limited",
        "auth_error",
        "timeout",
        "server_error",
        "invalid_json",
        "blocked_budget",
        "duplicate_query",
    ]
    http_attempts: int = Field(default=1, ge=0)
    error_detail: str | None = Field(default=None, max_length=300)


class RelevanceDecision(BaseModel):
    posting_id: str = Field(min_length=1, max_length=160)
    label: Literal["relevant", "irrelevant", "uncertain"]
    reason: str = Field(min_length=1, max_length=240)
    scope_match: bool = True


class RelevanceBatchOutput(BaseModel):
    decisions: list[RelevanceDecision] = Field(default_factory=list)


class ToolResult(BaseModel):
    attempt: SearchAttempt
    postings: list[Posting] = Field(default_factory=list)
    warning: RunWarning | None = None


class SkillEvidence(BaseModel):
    skill: str = Field(min_length=1, max_length=80)
    evidence_span: str = Field(min_length=1, max_length=200)


class PayExtraction(BaseModel):
    min_amount: float | None = Field(default=None, ge=0)
    max_amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=8)
    period: Literal["annual", "monthly", "weekly", "hourly", "unknown"] = "unknown"
    is_full_time: bool | None = None
    evidence_span: str | None = Field(default=None, max_length=200)


class PostingExtraction(BaseModel):
    posting_id: str = Field(min_length=1, max_length=160)
    skills: list[SkillEvidence] = Field(default_factory=list, max_length=25)
    pay: PayExtraction | None = None
    employer_evidence: str | None = Field(default=None, max_length=200)
    date_evidence: str | None = Field(default=None, max_length=64)


class BatchExtractionOutput(BaseModel):
    records: list[PostingExtraction] = Field(default_factory=list)


class BatchResult(BaseModel):
    batch_index: int = Field(ge=0)
    input_ids: list[str] = Field(default_factory=list)
    records: list[PostingExtraction] = Field(default_factory=list)
    failed_ids: list[str] = Field(default_factory=list)
    status: Literal["ok", "partial", "failed"] = "ok"
    error: str | None = Field(default=None, max_length=300)


class SkillStat(BaseModel):
    skill: str
    count: int = Field(ge=0)
    analyzed_denominator: int = Field(ge=0)
    relevant_denominator: int = Field(ge=0)
    share_of_analyzed: float = Field(ge=0.0, le=1.0)
    confidence: Literal["High", "Medium", "Low"]
    evidence_ids: list[str] = Field(default_factory=list)


class EmployerStat(BaseModel):
    employer: str
    count: int = Field(ge=1)
    evidence_ids: list[str] = Field(default_factory=list)


class CompensationStats(BaseModel):
    currency: str | None = None
    disclosed_count: int = Field(ge=0)
    usable_count: int = Field(ge=0)
    disclosure_coverage: float = Field(ge=0.0, le=1.0)
    q1: float | None = None
    median: float | None = None
    q3: float | None = None
    confidence: Literal["High", "Medium", "Low"]
    evidence_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    excluded_reasons: dict[str, int] = Field(default_factory=dict)


class OutlookSummary(BaseModel):
    label: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str = Field(min_length=1, max_length=400)
    confidence: Literal["High", "Medium", "Low"]


class MarketMetrics(BaseModel):
    raw_fetched_count: int = Field(ge=0)
    deduped_count: int = Field(ge=0)
    relevant_count: int = Field(ge=0)
    analyzed_count: int = Field(ge=0)
    failed_analysis_count: int = Field(ge=0)
    recent_14d_count: int = Field(ge=0)
    known_dates_count: int = Field(ge=0)
    distinct_employers_count: int = Field(ge=0)
    top_employers: list[EmployerStat] = Field(default_factory=list)
    skills: list[SkillStat] = Field(default_factory=list)
    compensation: CompensationStats
    demand_confidence: Literal["High", "Medium", "Low"]
    outlook: OutlookSummary
    evidence_ids: list[str] = Field(default_factory=list)
    scope: str
    collection_status: Literal["complete", "partial", "empty", "failed"]


class BriefInsight(BaseModel):
    metric_key: str = Field(min_length=1, max_length=64)
    finding: str = Field(min_length=1, max_length=500)
    confidence: Literal["High", "Medium", "Low"]
    evidence_count: int = Field(ge=0)
    evidence_ids: list[str] = Field(default_factory=list)
    caveat: str | None = Field(default=None, max_length=300)


class SalaryBand(BaseModel):
    q1: float
    median: float
    q3: float
    currency: str
    period: str = "annual"


class BriefRecommendations(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    salary_band: SalaryBand | None = None
    currency: str | None = None
    period: str = "annual"
    top_skills: list[str] = Field(default_factory=list, max_length=10)
    rationale: str = Field(min_length=1, max_length=500)


class RunNotes(BaseModel):
    questions_answers: list[dict[str, Any]] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)
    dates: dict[str, Any] = Field(default_factory=dict)
    top_employers: list[dict[str, Any]] = Field(default_factory=list)
    skill_frequencies: list[dict[str, Any]] = Field(default_factory=list)
    compensation_summary: dict[str, Any] = Field(default_factory=dict)
    searches: list[dict[str, Any]] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class SourceRecord(BaseModel):
    canonical_id: str
    title: str
    employer: str | None = None
    location: str | None = None
    source_url: str | None = None
    created_at: str | None = None
    fetched_at: str


class MarketBrief(BaseModel):
    scope: str
    generated_at: str
    summary: str = Field(min_length=10, max_length=900)
    insights: list[BriefInsight] = Field(min_length=1)
    recommendations: BriefRecommendations
    outlook: OutlookSummary
    run_notes: RunNotes
    source_index: list[SourceRecord] = Field(default_factory=list)
    is_degraded: bool = False
    attribution: str = "Job listings sourced via Adzuna API."
