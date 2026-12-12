"""Typed Pydantic contracts for TalentScout AI."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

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
