"""Phase 1 unit and LangGraph HITL integration tests (offline, fake model)."""

from __future__ import annotations

import httpx
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from talentscout.config import Settings
from talentscout.graph import build_graph, render_graph_mermaid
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
    RunStatus,
    SearchArgs,
    SearchPlan,
)
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


class FakePhase1Model:
    """Deterministic fake structured model for Phase 1 HITL tests."""

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        text = raw_request.lower()
        if "data analyst" in text and "bangalore" in text:
            return ClarificationDecision(
                is_clear=True,
                reason="Role and city are both specific.",
                extracted_request=current_request.model_copy(
                    update={"role": "Data Analyst", "city": "Bangalore", "country": "India"}
                ),
            )

        # Check latest clarification answers if any.
        role = current_request.role or "Engineer"
        city = current_request.city
        for turn in history:
            ans_role = turn.answers.get("q_role", "").strip()
            ans_city = turn.answers.get("q_city", "").strip()
            if ans_role and ans_role.lower() not in {"any", "idk", "not sure", ""}:
                role = ans_role
            if ans_city and ans_city.lower() not in {"anywhere", "somewhere", "any", ""}:
                city = ans_city

        if role.lower() != "engineer" and city:
            return ClarificationDecision(
                is_clear=True,
                reason="Clarified role and city are specific.",
                extracted_request=current_request.model_copy(
                    update={
                        "role": role,
                        "city": city,
                        "region": "Texas",
                        "country": "United States",
                    }
                ),
            )

        return ClarificationDecision(
            is_clear=False,
            reason="Need specific engineering discipline and Texas city.",
            extracted_request=current_request.model_copy(
                update={"role": role, "region": "Texas", "country": "United States"}
            ),
            questions=[
                Question(
                    id="q_role",
                    prompt="Which engineering role?",
                    field="role",
                    choices=["Software Engineer", "Data Engineer"],
                ),
                Question(
                    id="q_city",
                    prompt="Which city in Texas?",
                    field="city",
                    choices=["Austin", "Dallas", "Houston"],
                ),
            ],
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        location = ", ".join(p for p in (request.city, request.region, request.country) if p)
        return SearchPlan(
            variants=[request.role, f"{request.role} II"],
            location=location,
            country_code=request.country_code or "us",
            date_window_days=settings.search_window_days,
            target_sample=settings.target_ads,
            sufficiency_threshold=settings.min_relevant,
            immutable_constraints=request.explicit_constraints,
        )

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict],
    ) -> AIMessage:
        return AIMessage(content="No further searches needed in Phase 1 test.")

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        return []

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        return []

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        raise RuntimeError("No brief expected in Phase 1 empty client test")


def _offline_empty_client() -> AdzunaClient:
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"count": 0, "results": []})
    )
    return AdzunaClient(
        app_id="test-id",
        app_key="test-key",
        http_client=httpx.Client(transport=transport),
        sleep_fn=lambda _: None,
    )

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        return []

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        return []

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        raise RuntimeError("No brief expected in Phase 1 empty client test")


def _offline_empty_client() -> AdzunaClient:
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"count": 0, "results": []})
    )
    return AdzunaClient(
        app_id="test-id",
        app_key="test-key",
        http_client=httpx.Client(transport=transport),
        sleep_fn=lambda _: None,
    )


def test_clear_request_skips_interrupt_and_plans() -> None:
    graph = build_graph(
        FakePhase1Model(),
        checkpointer=InMemorySaver(),
        settings=Settings(),
        search_client=_offline_empty_client(),
    )
    initial = create_initial_state("Data Analyst, Bangalore", run_id="run-clear-1")
    cfg = {"configurable": {"thread_id": "run-clear-1"}}

    result = graph.invoke(initial, cfg)
    assert "__interrupt__" not in result
    assert result["status"] in (RunStatus.RUNNING.value, RunStatus.PARTIAL.value)
    assert result["clarification_round"] == 0
    assert result["request"]["country_code"] == "in"
    assert result["request"]["currency"] == "INR"
    assert result["search_plan"] is not None
    assert result["search_plan"]["country_code"] == "in"
    assert result["search_plan"]["location"] == "Bangalore, India"


def test_ambiguous_request_interrupts_and_resumes_same_thread() -> None:
    graph = build_graph(
        FakePhase1Model(),
        checkpointer=InMemorySaver(),
        settings=Settings(),
        search_client=_offline_empty_client(),
    )
    initial = create_initial_state("Engineer, Texas", run_id="run-ambig-1")
    cfg = {"configurable": {"thread_id": "run-ambig-1"}}

    paused = graph.invoke(initial, cfg)
    assert "__interrupt__" in paused
    payload = paused["__interrupt__"][0].value
    assert payload["run_id"] == "run-ambig-1"
    assert 1 <= len(payload["questions"]) <= 3

    resumed = graph.invoke(
        Command(resume={"q_role": "Software Engineer", "q_city": "Austin"}),
        cfg,
    )
    assert "__interrupt__" not in resumed
    assert resumed["run_id"] == "run-ambig-1"
    assert resumed["clarification_round"] == 1
    assert len(resumed["clarification_history"]) == 1
    assert resumed["request"]["role"] == "Software Engineer"
    assert resumed["request"]["city"] == "Austin"
    assert resumed["search_plan"]["country_code"] == "us"


def test_vague_answers_reask_then_stop_cleanly() -> None:
    settings = Settings(max_clarification_rounds=2)
    graph = build_graph(FakePhase1Model(), checkpointer=InMemorySaver(), settings=settings)
    initial = create_initial_state("Engineer, Texas", run_id="run-vague-1")
    cfg = {"configurable": {"thread_id": "run-vague-1"}}

    r1 = graph.invoke(initial, cfg)
    assert "__interrupt__" in r1
    assert r1["__interrupt__"][0].value["round"] == 1

    # First vague response triggers round 2 interrupt.
    r2 = graph.invoke(Command(resume={"q_role": "any", "q_city": "somewhere"}), cfg)
    assert "__interrupt__" in r2
    assert r2["__interrupt__"][0].value["round"] == 2

    # Repeated vague response hits cap and stops cleanly without inventing scope.
    r3 = graph.invoke(Command(resume={"q_role": "idk", "q_city": "any"}), cfg)
    assert "__interrupt__" not in r3
    assert r3["status"] == RunStatus.NEEDS_INPUT.value
    assert r3["search_plan"] is None
    assert any(w["code"] == "clarification_exhausted" for w in r3["warnings"])


def test_cancelled_run_stops_cleanly() -> None:
    graph = build_graph(
        FakePhase1Model(),
        checkpointer=InMemorySaver(),
        settings=Settings(),
        search_client=_offline_empty_client(),
    )
    initial = create_initial_state("Engineer, Texas", run_id="run-cancel-1")
    cfg = {"configurable": {"thread_id": "run-cancel-1"}}

    paused = graph.invoke(initial, cfg)
    assert "__interrupt__" in paused

    cancelled = graph.invoke(Command(resume={"cancelled": True}), cfg)
    assert "__interrupt__" not in cancelled
    assert cancelled["status"] == RunStatus.CANCELLED.value
    assert cancelled["search_plan"] is None
    assert any(w["code"] == "run_cancelled" for w in cancelled["warnings"])


def test_separate_threads_are_isolated() -> None:
    graph = build_graph(
        FakePhase1Model(),
        checkpointer=InMemorySaver(),
        settings=Settings(),
        search_client=_offline_empty_client(),
    )

    s_a = create_initial_state("Engineer, Texas", run_id="thread-a")
    s_b = create_initial_state("Data Analyst, Bangalore", run_id="thread-b")

    res_a = graph.invoke(s_a, {"configurable": {"thread_id": "thread-a"}})
    res_b = graph.invoke(s_b, {"configurable": {"thread_id": "thread-b"}})

    assert "__interrupt__" in res_a
    assert "__interrupt__" not in res_b
    assert res_b["request"]["city"] == "Bangalore"

    # Thread A still resumes independently.
    res_a2 = graph.invoke(
        Command(resume={"q_role": "Data Engineer", "q_city": "Dallas"}),
        {"configurable": {"thread_id": "thread-a"}},
    )
    assert res_a2["request"]["city"] == "Dallas"
    assert res_a2["run_id"] == "thread-a"


def test_mermaid_visualization_contains_core_nodes() -> None:
    graph = build_graph(
        FakePhase1Model(),
        checkpointer=InMemorySaver(),
        settings=Settings(),
        search_client=_offline_empty_client(),
    )
    mermaid = render_graph_mermaid(graph)
    for node_name in (
        "intake",
        "assess_request",
        "clarify_interrupt",
        "plan_search",
        "needs_input_stop",
    ):
        assert node_name in mermaid
