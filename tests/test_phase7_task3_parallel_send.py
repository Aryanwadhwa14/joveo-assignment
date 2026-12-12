"""Phase 7 Task 3 tests: LangGraph Send parallel batch fan-out and fan-in."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver

from talentscout.config import Settings
from talentscout.graph import build_graph
from talentscout.schemas import (
    ClarificationDecision,
    ClarificationTurn,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    Posting,
    PostingExtraction,
    RelevanceDecision,
    RunStatus,
    SearchArgs,
    SearchPlan,
    SkillEvidence,
)
from talentscout.services.briefing import build_degraded_brief
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


class _Parallel201Model:
    def __init__(self, *, fail_batch_with_id: str | None = None) -> None:
        self.fail_batch_with_id = fail_batch_with_id
        self._lock = threading.Lock()
        self.active = 0
        self.peak_active = 0
        self.batch_sizes: list[int] = []

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        return ClarificationDecision(
            is_clear=True,
            reason="Clear.",
            extracted_request=current_request.model_copy(
                update={"role": "Data Analyst", "city": "Bangalore", "country_code": "in"}
            ),
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        return SearchPlan(
            variants=["Data Analyst", "Business Data Analyst", "Junior Data Analyst"],
            location="Bangalore",
            country_code="in",
            date_window_days=30,
            target_sample=250,
            sufficiency_threshold=201,
        )

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        chosen = candidate_args[0]
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": search_tool.name,
                    "args": chosen.model_dump(mode="json"),
                    "id": f"p_{len(history_summary)}",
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
                reason="Matches.",
                scope_match=True,
            )
            for p in postings
        ]

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        with self._lock:
            self.active += 1
            self.peak_active = max(self.peak_active, self.active)
            self.batch_sizes.append(len(postings))
        try:
            time.sleep(0.02)
            if self.fail_batch_with_id and any(
                p.canonical_id == self.fail_batch_with_id for p in postings
            ):
                raise RuntimeError("Simulated parallel worker failure")
            return [
                PostingExtraction(
                    posting_id=p.canonical_id,
                    skills=[SkillEvidence(skill="SQL", evidence_span="SQL")],
                )
                for p in postings
            ]
        finally:
            with self._lock:
                self.active -= 1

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


def _client_201() -> AdzunaClient:
    counter = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal counter
        items = []
        for _ in range(50):
            if counter >= 201:
                break
            idx = counter
            counter += 1
            items.append(
                {
                    "id": f"p201-{idx}",
                    "title": "Data Analyst",
                    "company": {"display_name": f"Co-{idx % 25}"},
                    "location": {"display_name": "Bangalore"},
                    "created": "2026-12-10T00:00:00Z",
                    "description": f"SQL and Python analytics role #{idx}.",
                    "redirect_url": f"https://www.adzuna.in/details/{idx}",
                    "salary_min": 900000,
                    "salary_max": 1100000,
                    "salary_is_predicted": "0",
                }
            )
        return httpx.Response(200, json={"count": 201, "results": items})

    return AdzunaClient(
        app_id="id",
        app_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )


def test_send_parallel_201_postings_bounded_and_deterministic() -> None:
    settings = Settings(
        target_ads=250,
        min_relevant=201,
        max_candidates=250,
        max_round_calls=6,
        max_api_calls=10,
        max_broadenings=0,
        batch_size=40,
        max_batch_concurrency=3,
    )
    model = _Parallel201Model()
    graph = build_graph(
        model,
        checkpointer=InMemorySaver(),
        settings=settings,
        search_client=_client_201(),
    )
    res = graph.invoke(
        create_initial_state("Data Analyst, Bangalore", run_id="send-201"),
        {"configurable": {"thread_id": "send-201"}},
    )
    assert len(res["planned_batches"]) >= 6
    assert len(res["batch_results"]) == len(res["planned_batches"])
    assert model.peak_active <= 3
    assert res["aggregate"]["relevant_count"] == 201
    assert res["aggregate"]["analyzed_count"] == 201
    assert res["aggregate"]["skills"][0]["skill"] == "SQL"
    assert res["aggregate"]["skills"][0]["count"] == 201
    assert res["status"] == RunStatus.COMPLETE.value


def test_send_parallel_partial_failure_is_visible() -> None:
    settings = Settings(
        target_ads=250,
        min_relevant=201,
        max_candidates=250,
        max_round_calls=6,
        max_api_calls=10,
        max_broadenings=0,
        batch_size=40,
        max_batch_concurrency=2,
    )
    model = _Parallel201Model(fail_batch_with_id="adzuna:p201-0")
    graph = build_graph(
        model,
        checkpointer=InMemorySaver(),
        settings=settings,
        search_client=_client_201(),
    )
    res = graph.invoke(
        create_initial_state("Data Analyst, Bangalore", run_id="send-partial"),
        {"configurable": {"thread_id": "send-partial"}},
    )
    assert res["aggregate"]["failed_analysis_count"] == 40
    assert res["aggregate"]["analyzed_count"] == 161
    assert any(w["code"] == "batch_extraction_failed" for w in res["warnings"])
    assert res["status"] == RunStatus.PARTIAL.value
