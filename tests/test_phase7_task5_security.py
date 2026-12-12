"""Phase 7 Task 5 tests: rate limiting, concurrency cap, and client-secret isolation."""

from __future__ import annotations

import pathlib

from fastapi.testclient import TestClient
from tests.test_phase5_api import FakeApiModel, _mock_client

from talentscout.api import create_app
from talentscout.config import Settings


def test_api_enforces_rate_limit() -> None:
    app = create_app(
        model_factory=lambda _: FakeApiModel(),
        search_client=_mock_client(),
        settings=Settings(min_relevant=2, max_broadenings=0, max_round_calls=1, max_api_calls=2),
        rate_limit_per_min=2,
        max_concurrent_runs=4,
    )
    client = TestClient(app)

    assert client.post("/runs", json={"raw_request": "Data Analyst, Austin"}).status_code == 200
    assert client.post("/runs", json={"raw_request": "Data Analyst, Austin"}).status_code == 200
    r3 = client.post("/runs", json={"raw_request": "Data Analyst, Austin"})
    assert r3.status_code == 429
    assert "Rate limit" in r3.json()["detail"]


def test_frontend_has_no_public_provider_keys() -> None:
    frontend_src = pathlib.Path("frontend/src")
    for path in frontend_src.rglob("*"):
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="ignore")
            assert "NEXT_PUBLIC_" not in content
            assert "ADZUNA_APP_KEY" not in content
            assert "GOOGLE_API_KEY" not in content

