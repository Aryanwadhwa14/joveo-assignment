"""Phase 7 Task 1 regression tests for routing, budget, plan validation, and brief parity."""

from __future__ import annotations

from typing import Any

import httpx
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver

from talentscout.config import Settings
from talentscout.graph import build_graph
from talentscout.renderers.markdown import render_brief_markdown
from talentscout.schemas import (
    BriefInsight,
    BriefRecommendations,
    ClarificationDecision,
    ClarificationTurn,
    CompensationStats,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    OutlookSummary,
    Posting,
    PostingExtraction,
    RelevanceDecision,
    RunNotes,
    RunStatus,
    SalaryBand,
    SearchArgs,
    SearchPlan,
    SkillStat,
)
from talentscout.services.briefing import build_degraded_brief, validate_brief_against_metrics
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


class _OutOfPlanAndSparseModel:
    def __init__(self, *, emit_out_of_plan: bool = False) -> None:
        self.emit_out_of_plan = emit_out_of_plan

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
                update={"role": "Software Engineer", "city": "Austin", "country_code": "us"}
            ),
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        return SearchPlan(
            variants=["Software Engineer"],
            location="Austin, Texas",
            country_code="us",
            date_window_days=30,
            target_sample=30,
            sufficiency_threshold=15,
        )

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        if self.emit_out_of_plan:
            bad = SearchArgs(
                what="Unplanned CEO Role",
                where="London",
                country_code="gb",
                page=1,
                max_days_old=90,
            )
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": search_tool.name,
                        "args": bad.model_dump(),
                        "id": "bad_1",
                        "type": "tool_call",
                    }
                ],
            )
        chosen = candidate_args[0]
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": search_tool.name,
                    "args": chosen.model_dump(),
                    "id": "ok_1",
                    "type": "tool_call",
                }
            ],
        )

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        # Only first 11 are relevant (below threshold 15).
        out: list[RelevanceDecision] = []
        for idx, p in enumerate(postings):
            label = "relevant" if idx < 11 else "irrelevant"
            out.append(
                RelevanceDecision(
                    posting_id=p.canonical_id,
                    label=label,  # type: ignore[arg-type]
                    reason="Test classification.",
                    scope_match=True,
                )
            )
        return out

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        return [PostingExtraction(posting_id=p.canonical_id) for p in postings]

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


def test_insufficient_sample_below_threshold_is_partial_and_warns() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        items = [
            {
                "id": f"au-{i}",
                "title": "Software Engineer",
                "company": {"display_name": f"Co-{i % 5}"},
                "location": {"display_name": "Austin, Texas"},
                "created": "2026-12-10T00:00:00Z",
                "description": "Python and SQL.",
                "redirect_url": f"https://www.adzuna.com/details/{i}",
                "salary_is_predicted": "0",
            }
            for i in range(25)
        ]
        return httpx.Response(200, json={"count": 100, "results": items})

    settings = Settings(
        target_ads=30,
        min_relevant=15,
        max_candidates=25,
        max_broadenings=0,
        max_round_calls=1,
        max_api_calls=2,
    )
    client = AdzunaClient(
        app_id="id",
        app_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )
    graph = build_graph(
        _OutOfPlanAndSparseModel(),
        checkpointer=InMemorySaver(),
        settings=settings,
        search_client=client,
    )
    res = graph.invoke(
        create_initial_state("Software Engineer, Austin", run_id="t1-insuff"),
        {"configurable": {"thread_id": "t1-insuff"}},
    )
    assert len(res["relevant_ids"]) == 11
    assert res["aggregate"]["collection_status"] == "partial"
    assert res["status"] == RunStatus.PARTIAL.value
    assert any(w["code"] == "insufficient_relevant_sample" for w in res["warnings"])


def test_adzuna_enforces_remaining_physical_budget_in_retries() -> None:
    calls = 0

    def always_500(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    client = AdzunaClient(
        app_id="id",
        app_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(always_500)),
        sleep_fn=lambda _: None,
        max_retries=2,
    )
    args = SearchArgs(what="Data Analyst", where="Bangalore", country_code="in")

    blocked = client.search(args, remaining_budget=0)
    assert calls == 0
    assert blocked.attempt.status == "blocked_budget"

    limited = client.search(args, remaining_budget=2)
    assert calls == 2
    assert limited.attempt.http_attempts == 2
    assert limited.attempt.status == "server_error"


def test_agent_decide_tool_blocks_out_of_plan_args() -> None:
    client = AdzunaClient(
        app_id="id",
        app_key="key",
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"results": []}))
        ),
        sleep_fn=lambda _: None,
    )
    graph = build_graph(
        _OutOfPlanAndSparseModel(emit_out_of_plan=True),
        checkpointer=InMemorySaver(),
        settings=Settings(max_broadenings=0),
        search_client=client,
    )
    res = graph.invoke(
        create_initial_state("Software Engineer, Austin", run_id="t1-outofplan"),
        {"configurable": {"thread_id": "t1-outofplan"}},
    )
    assert any(w["code"] == "out_of_plan_tool_args" for w in res["warnings"])
    assert res["api_call_count"] == 0


def test_brief_validation_catches_metric_currency_period_and_skill_mismatches() -> None:
    metrics = MarketMetrics(
        raw_fetched_count=5,
        deduped_count=5,
        relevant_count=5,
        analyzed_count=5,
        failed_analysis_count=0,
        recent_14d_count=3,
        known_dates_count=5,
        distinct_employers_count=4,
        skills=[
            SkillStat(
                skill="SQL",
                count=4,
                analyzed_denominator=5,
                relevant_denominator=5,
                share_of_analyzed=0.8,
                confidence="Low",
                evidence_ids=["p1", "p2", "p3", "p4"],
            )
        ],
        compensation=CompensationStats(
            currency="USD",
            disclosed_count=2,
            usable_count=2,
            disclosure_coverage=0.4,
            q1=100000.0,
            median=120000.0,
            q3=140000.0,
            confidence="Low",
            evidence_ids=["p1", "p2"],
        ),
        demand_confidence="Low",
        outlook=OutlookSummary(
            label="Competitive",
            reason="Sample only.",
            confidence="Low",
        ),
        evidence_ids=["p1", "p2", "p3", "p4", "p5"],
        scope="Data Analyst, Austin",
        collection_status="complete",
    )
    bad_brief = MarketBrief(
        scope="Data Analyst, Austin",
        generated_at="2026-12-13T00:00:00Z",
        summary="Summary with mismatched metrics and invented skills.",
        insights=[
            BriefInsight(
                metric_key="demand",
                finding="Wrong count and confidence.",
                confidence="High",
                evidence_count=99,
                evidence_ids=["p1"],
            )
        ],
        recommendations=BriefRecommendations(
            title="Data Analyst",
            salary_band=SalaryBand(
                q1=100000.0,
                median=120000.0,
                q3=140000.0,
                currency="EUR",
                period="monthly",
            ),
            top_skills=["SQL", "InventedSkill"],
            rationale="Test.",
        ),
        outlook=metrics.outlook,
        run_notes=RunNotes(),
    )
    errs = validate_brief_against_metrics(bad_brief, metrics)
    joined = "\n".join(errs)
    assert "evidence_count" in joined
    assert "confidence" in joined
    assert "currency" in joined
    assert "period" in joined
    assert "InventedSkill" in joined


def test_markdown_and_json_include_all_required_sections() -> None:
    metrics = MarketMetrics(
        raw_fetched_count=2,
        deduped_count=2,
        relevant_count=2,
        analyzed_count=2,
        failed_analysis_count=0,
        recent_14d_count=2,
        known_dates_count=2,
        distinct_employers_count=2,
        top_employers=[{"employer": "Acme", "count": 2, "evidence_ids": ["p1", "p2"]}],  # type: ignore[list-item]
        skills=[
            SkillStat(
                skill="Python",
                count=2,
                analyzed_denominator=2,
                relevant_denominator=2,
                share_of_analyzed=1.0,
                confidence="Low",
                evidence_ids=["p1", "p2"],
            )
        ],
        compensation=CompensationStats(
            currency="USD",
            disclosed_count=1,
            usable_count=1,
            disclosure_coverage=0.5,
            q1=120000.0,
            median=120000.0,
            q3=120000.0,
            confidence="Low",
            evidence_ids=["p1"],
        ),
        demand_confidence="Low",
        outlook=OutlookSummary(label="Competitive", reason="Sample only.", confidence="Low"),
        evidence_ids=["p1", "p2"],
        scope="Software Engineer, Austin",
        collection_status="complete",
    )
    state = create_initial_state("Engineer, Texas", run_id="t1-md")
    state["clarification_history"] = [
        {
            "round": 1,
            "questions": [{"prompt": "Which role?"}],
            "answers": {"q1": "Software Engineer"},
        }
    ]
    brief = build_degraded_brief(
        metrics, HiringRequest(role="Software Engineer"), state, is_degraded=False
    )
    assert brief.run_notes.top_employers
    assert brief.run_notes.skill_frequencies
    assert brief.run_notes.compensation_summary["disclosure_coverage"] == 0.5
    assert brief.run_notes.questions_answers

    md = render_brief_markdown(brief)
    assert "Acme: 2 posting(s)" in md
    assert "Recent postings (<=14 days):** 2/2" in md
    assert "Disclosure coverage:** 1/2 (50.0%)" in md
    assert "**Python:** 2/2 (100.0% of analyzed; Low confidence)" in md
    assert "## Clarification Transcript" in md
    assert "Q: Which role?" in md
    assert "### Limitations" in md
