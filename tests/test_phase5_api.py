"""Phase 5 FastAPI adapter tests (offline, injected fake model & transport)."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from talentscout.api import create_app
from talentscout.config import Settings
from talentscout.schemas import (
    ClarificationDecision,
    ClarificationTurn,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    Posting,
    PostingExtraction,
    Question,
    RelevanceDecision,
    SearchArgs,
    SearchPlan,
    SkillEvidence,
)
from talentscout.services.briefing import build_degraded_brief
from talentscout.tools.adzuna import AdzunaClient


class FakeApiModel:
    """Fake model supporting both clear and ambiguous HITL flows over HTTP."""

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        if not history and "engineer" in raw_request.lower():
            return ClarificationDecision(
                is_clear=False,
                reason="Need engineering specialization and city.",
                extracted_request=current_request.model_copy(
                    update={"role": "Engineer", "region": "Texas", "country": "United States"}
                ),
                questions=[
                    Question(id="q_role", prompt="Which role?", field="role"),
                    Question(id="q_city", prompt="Which city?", field="city"),
                ],
            )
        role = current_request.role or "Data Analyst"
        city = current_request.city or "Austin"
        for t in history:
            role = t.answers.get("q_role", role)
            city = t.answers.get("q_city", city)
        return ClarificationDecision(
            is_clear=True,
            reason="Specific scope.",
            extracted_request=current_request.model_copy(
                update={
                    "role": role,
                    "city": city,
                    "country": "United States",
                    "country_code": "us",
                }
            ),
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        return SearchPlan(
            variants=[request.role],
            location=request.city or "Austin",
            country_code=request.country_code or "us",
            date_window_days=30,
            target_sample=10,
            sufficiency_threshold=2,
        )

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": search_tool.name,
                    "args": candidate_args[0].model_dump(mode="json"),
                    "id": "api_call_1",
                    "type": "tool_call",
                }
            ],
        )

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        return [
            RelevanceDecision(
                posting_id=p.canonical_id,
                label="relevant",
                reason="Matches scope.",
                scope_match=True,
            )
            for p in postings
        ]

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        return [
            PostingExtraction(
                posting_id=p.canonical_id,
                skills=[SkillEvidence(skill="Python", evidence_span="Python")],
            )
            for p in postings
        ]

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        return build_degraded_brief(
            metrics,
            request,
            {
                "started_at": "2026-12-13T00:00:00Z",
                "search_history": [],
                "assumptions": [],
                "warnings": [],
            },
            is_degraded=False,
        )


def _mock_client() -> AdzunaClient:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    {
                        "id": "101",
                        "title": "Software Engineer",
                        "company": {"display_name": "TestCo"},
                        "location": {"display_name": "Austin, Texas"},
                        "created": "2026-12-10T00:00:00Z",
                        "description": "Python and SQL required.",
                        "redirect_url": "https://www.adzuna.com/details/101",
                        "salary_min": 120000,
                        "salary_max": 140000,
                        "salary_is_predicted": "0",
                    },
                    {
                        "id": "102",
                        "title": "Software Engineer II",
                        "company": {"display_name": "BetaCo"},
                        "location": {"display_name": "Austin, Texas"},
                        "created": "2026-12-11T00:00:00Z",
                        "description": "Python backend engineer.",
                        "redirect_url": "https://www.adzuna.com/details/102",
                        "salary_is_predicted": "0",
                    },
                ],
            },
        )

    return AdzunaClient(
        app_id="test-id",
        app_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )


def test_api_hitl_resume_stale_guard_and_exports() -> None:
    app = create_app(
        model_factory=lambda _: FakeApiModel(),
        search_client=_mock_client(),
        settings=Settings(min_relevant=2, max_broadenings=0, max_round_calls=1, max_api_calls=2),
    )
    client = TestClient(app)

    # Start ambiguous run with idempotency key.
    r1 = client.post("/runs", json={"raw_request": "Engineer, Texas", "idempotency_key": "idem-1"})
    assert r1.status_code == 200
    env1 = r1.json()
    assert env1["status"] == "awaiting_input"
    assert env1["revision"] == 1
    assert len(env1["questions"]) == 2
    thread_id = env1["thread_id"]

    # Duplicate idempotency key returns same envelope without restarting.
    r1_dup = client.post(
        "/runs", json={"raw_request": "Engineer, Texas", "idempotency_key": "idem-1"}
    )
    assert r1_dup.status_code == 200
    assert r1_dup.json()["thread_id"] == thread_id

    # Stale revision returns 409.
    r_stale = client.post(
        f"/runs/{thread_id}/resume",
        json={"answers": {"q_role": "Software Engineer"}, "revision": 0},
    )
    assert r_stale.status_code == 409

    # Valid resume completes run.
    r2 = client.post(
        f"/runs/{thread_id}/resume",
        json={
            "answers": {"q_role": "Software Engineer", "q_city": "Austin"},
            "interrupt_id": env1["interrupt_id"],
            "revision": env1["revision"],
        },
    )
    assert r2.status_code == 200
    env2 = r2.json()
    assert env2["status"] == "complete"
    assert env2["revision"] == 2
    assert env2["brief"]["recommendations"]["salary_band"]["median"] == 130000.0

    # Export JSON and Markdown parity.
    exp_json = client.get(f"/runs/{thread_id}/export?format=json")
    exp_md = client.get(f"/runs/{thread_id}/export?format=markdown")
    assert exp_json.status_code == 200
    assert exp_md.status_code == 200
    assert "Q1 130,000 | Median 130,000 | Q3 130,000" in exp_md.text

    # Unknown session returns 404.
    assert client.get("/runs/nonexistent-id").status_code == 404

