"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import find_dotenv, load_dotenv


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings and collection budgets. Never store secrets in repr."""

    llm_model: str = "gemini-3.5-flash-lite"
    search_window_days: int = 30
    target_ads: int = 100
    min_relevant: int = 30
    max_candidates: int = 300
    max_round_calls: int = 12
    max_api_calls: int = 30
    max_broadenings: int = 2
    max_clarification_rounds: int = 2
    batch_size: int = 40
    max_batch_concurrency: int = 4

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(find_dotenv(usecwd=True), override=False)
        return cls(
            llm_model=os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip()
            or "gemini-3.5-flash-lite",
            search_window_days=_int_env("TALENT_SCOUT_SEARCH_WINDOW_DAYS", 30),
            target_ads=_int_env("TALENT_SCOUT_TARGET_ADS", 100),
            min_relevant=_int_env("TALENT_SCOUT_MIN_RELEVANT", 30),
            max_candidates=_int_env("TALENT_SCOUT_MAX_CANDIDATES", 300),
            max_round_calls=_int_env("TALENT_SCOUT_MAX_ROUND_CALLS", 12),
            max_api_calls=_int_env("TALENT_SCOUT_MAX_API_CALLS", 30),
            max_broadenings=_int_env("TALENT_SCOUT_MAX_BROADENINGS", 2),
            max_clarification_rounds=_int_env("TALENT_SCOUT_MAX_CLARIFICATION_ROUNDS", 2),
            batch_size=_int_env("TALENT_SCOUT_BATCH_SIZE", 40),
            max_batch_concurrency=_int_env("TALENT_SCOUT_MAX_BATCH_CONCURRENCY", 4),
        )
