"""Opt-in live smoke tests (skipped unless RUN_LIVE_SMOKE=1)."""

from __future__ import annotations

import os

import pytest
from dotenv import find_dotenv, load_dotenv

from talentscout.schemas import SearchArgs
from talentscout.tools.adzuna import AdzunaClient

load_dotenv(find_dotenv(usecwd=True), override=False)

_RUN_LIVE = os.getenv("RUN_LIVE_SMOKE", "").strip() == "1"


@pytest.mark.skipif(not _RUN_LIVE, reason="Set RUN_LIVE_SMOKE=1 to run live provider smoke tests.")
def test_live_adzuna_smoke_search() -> None:
    client = AdzunaClient()
    result = client.search(
        SearchArgs(
            what="Data Analyst",
            where="Bangalore",
            country_code="in",
            page=1,
            results_per_page=3,
            max_days_old=30,
        )
    )
    assert result.attempt.status == "ok"
    assert len(result.postings) >= 1
    assert result.postings[0].title

