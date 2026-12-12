"""Phase 2 unit and graph integration tests for gathering, dedupe, retries, and broadening."""

from __future__ import annotations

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
    SearchArgs,
    SearchPlan,
)
from talentscout.services.dedupe import dedupe_postings
from talentscout.services.relevance import classify_unseen_postings
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


def _make_raw_adzuna_item(
    idx: int,
    *,
    title: str = "Data Analyst",
    company: str = "Acme Corp",
    location: str = "Bangalore, Karnataka",
    salary_min: float | None = 800000,
    salary_max: float | None = 1200000,
) -> dict[str, Any]:
    return {
        "id": f"job-{idx}",
        "title": title,
        "company": {"display_name": company},
        "location": {"display_name": location},
        "created": "2026-12-10T10:00:00Z",
        "description": f"<p>Looking for a {title} with SQL & Python skills (#{idx}).</p>",
        "redirect_url": f"https://www.adzuna.in/details/{idx}?app_id=leak",
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_is_predicted": "0",
    }


class FakeGatherModel:
    """Deterministic model that emits real AIMessage tool_calls and tracks relevance calls."""

    def __init__(self, *, emit_duplicate_once: bool = False) -> None:
        self.emit_duplicate_once = emit_duplicate_once
        self.relevance_calls: list[list[str]] = []
        self._did_dup = False

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        return ClarificationDecision(
            is_clear=True,
            reason="Clear request.",
            extracted_request=current_request.model_copy(
                update={
                    "role": current_request.role or "Data Analyst",
                    "city": current_request.city or "Bangalore",
                    "country": "India",
                    "country_code": "in",
                }
            ),
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        return SearchPlan(
            variants=[request.role, f"{request.role} II"],
            location=request.city or "Bangalore",
            country_code=request.country_code or "in",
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
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        if self.emit_duplicate_once and history_summary and not self._did_dup:
            self._did_dup = True
            prev = history_summary[0]
            dup_args = SearchArgs(
                what=prev["query"],
                where=prev["where"],
                country_code=plan.country_code,
                page=prev["page"],
                max_days_old=prev["max_days_old"],
            )
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": search_tool.name,
                        "args": dup_args.model_dump(),
                        "id": "dup_1",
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
                    "args": chosen.model_dump(mode="json"),
                    "id": f"call_{len(history_summary) + 1}",
                    "type": "tool_call",
                }
            ],
        )

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        self.relevance_calls.append([p.canonical_id for p in postings])
        decisions: list[RelevanceDecision] = []
        for p in postings:
            label = "relevant" if "analyst" in p.title.lower() else "irrelevant"
            decisions.append(
                RelevanceDecision(
                    posting_id=p.canonical_id,
                    label=label,
                    reason=f"Title '{p.title}' classified as {label}.",
                    scope_match=True,
                )
            )
        return decisions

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
        from talentscout.services.briefing import build_degraded_brief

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


def test_adzuna_transport_errors_and_secret_redaction() -> None:
    secret_id = "SUPER_SECRET_ID_123"
    secret_key = "SUPER_SECRET_KEY_456"

    # 1. 401 auth_error: zero retries, no secrets in detail/warning.
    attempts_401 = 0

    def handle_401(req: httpx.Request) -> httpx.Response:
        nonlocal attempts_401
        attempts_401 += 1
        return httpx.Response(401, json={"error": f"bad {secret_id}"})

    c401 = AdzunaClient(
        app_id=secret_id,
        app_key=secret_key,
        http_client=httpx.Client(transport=httpx.MockTransport(handle_401)),
        sleep_fn=lambda _: None,
    )
    args = SearchArgs(what="Data Analyst", where="Bangalore", country_code="in")
    r401 = c401.search(args)
    assert attempts_401 == 1
    assert r401.attempt.status == "auth_error"
    assert secret_id not in (r401.attempt.error_detail or "")
    assert secret_key not in (r401.attempt.error_detail or "")

    # 2. 429 rate limit retries up to 2 extra times then succeeds.
    attempts_429 = 0

    def handle_429(req: httpx.Request) -> httpx.Response:
        nonlocal attempts_429
        attempts_429 += 1
        if attempts_429 < 3:
            return httpx.Response(429, headers={"Retry-After": "0.1"})
        return httpx.Response(200, json={"count": 5, "results": [_make_raw_adzuna_item(1)]})

    c429 = AdzunaClient(
        app_id=secret_id,
        app_key=secret_key,
        http_client=httpx.Client(transport=httpx.MockTransport(handle_429)),
        sleep_fn=lambda _: None,
    )
    r429 = c429.search(args)
    assert attempts_429 == 3
    assert r429.attempt.status == "ok"
    assert r429.attempt.http_attempts == 3
    assert r429.postings[0].source_url == "https://www.adzuna.in/details/1"

    # 3. Timeout retries up to 2 extra times and reports timeout.
    attempts_to = 0

    def handle_timeout(req: httpx.Request) -> httpx.Response:
        nonlocal attempts_to
        attempts_to += 1
        raise httpx.ReadTimeout(f"timeout for {secret_key}", request=req)

    cto = AdzunaClient(
        app_id=secret_id,
        app_key=secret_key,
        http_client=httpx.Client(transport=httpx.MockTransport(handle_timeout)),
        sleep_fn=lambda _: None,
    )
    rto = cto.search(args)
    assert attempts_to == 3
    assert rto.attempt.status == "timeout"
    assert secret_key not in (rto.attempt.error_detail or "")

    # 4. Empty vs malformed JSON.
    cempty = AdzunaClient(
        app_id=secret_id,
        app_key=secret_key,
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"count": 0, "results": []})
            )
        ),
        sleep_fn=lambda _: None,
    )
    assert cempty.search(args).attempt.status == "empty"

    cbad = AdzunaClient(
        app_id=secret_id,
        app_key=secret_key,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, text="not-json"))
        ),
        sleep_fn=lambda _: None,
    )
    assert cbad.search(args).attempt.status == "invalid_json"


def test_dedupe_preserves_provenance_and_distinct_openings() -> None:
    p1 = Posting(
        canonical_id="adzuna:101",
        provider_id="101",
        source_url="https://www.adzuna.in/details/101?utm_source=x",
        title="Data Analyst",
        employer="Acme",
        location="Bangalore",
        description_excerpt="SQL and Tableau role in fintech team.",
        fetched_at="2026-12-13T00:00:00Z",
        query_provenance=["q1"],
    )
    p1_dup = p1.model_copy(update={"query_provenance": ["q2"]})
    p2_diff_desc = p1.model_copy(
        update={
            "canonical_id": "adzuna:fp:other",
            "provider_id": None,
            "source_url": None,
            "description_excerpt": "Supply chain analytics role in logistics.",
            "query_provenance": ["q2"],
        }
    )

    merged, new_ids, dups = dedupe_postings({}, [p1, p1_dup, p2_diff_desc])
    assert dups == 1
    assert len(new_ids) == 2
    assert merged["adzuna:101"]["query_provenance"] == ["q1", "q2"]


def test_relevance_scope_and_caching() -> None:
    req = HiringRequest(role="Data Analyst", city="Bangalore", country_code="in")
    model = FakeGatherModel()
    postings = {
        "p1": Posting(
            canonical_id="p1",
            title="Data Analyst",
            location="Bangalore, Karnataka",
            fetched_at="2026-12-13T00:00:00Z",
        ).model_dump(mode="json"),
        "p2": Posting(
            canonical_id="p2",
            title="Data Analyst",
            location="Mumbai, Maharashtra",
            fetched_at="2026-12-13T00:00:00Z",
        ).model_dump(mode="json"),
    }
    rel1 = classify_unseen_postings(postings, {}, req, model)
    assert rel1["p1"]["label"] == "relevant"
    assert rel1["p2"]["label"] == "irrelevant"
    assert rel1["p2"]["scope_match"] is False
    assert model.relevance_calls == [["p1"]]

    # Re-running with same postings should hit cache and make zero model calls.
    classify_unseen_postings(postings, rel1, req, model)
    assert len(model.relevance_calls) == 1


def test_graph_gather_broadens_at_most_twice_and_preserves_scope() -> None:
    def sparse_handler(req: httpx.Request) -> httpx.Response:
        # Return only 2 items per query so sufficiency=10 triggers 2 broadenings.
        page = req.url.path.split("/")[-1]
        what = req.url.params.get("what", "q")
        items = [
            _make_raw_adzuna_item(hash((what, page, 1)) % 100000),
            _make_raw_adzuna_item(hash((what, page, 2)) % 100000),
        ]
        return httpx.Response(200, json={"count": 999, "results": items})

    settings = Settings(
        min_relevant=10,
        target_ads=20,
        max_broadenings=2,
        max_round_calls=2,
        max_api_calls=10,
    )
    client = AdzunaClient(
        app_id="test-id",
        app_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(sparse_handler)),
        sleep_fn=lambda _: None,
    )
    model = FakeGatherModel()
    graph = build_graph(
        model, checkpointer=InMemorySaver(), settings=settings, search_client=client
    )

    initial = create_initial_state(
        "Senior Data Analyst, Bangalore",
        run_id="gather-broaden-1",
        structured_overrides={
            "role": "Data Analyst",
            "city": "Bangalore",
            "seniority": "Senior",
            "country_code": "in",
            "explicit_constraints": ["city=Bangalore", "seniority=Senior"],
        },
    )
    res = graph.invoke(initial, {"configurable": {"thread_id": "gather-broaden-1"}})

    assert res["broadening_count"] <= 2
    assert res["api_call_count"] <= settings.max_api_calls
    assert res["request"]["city"] == "Bangalore"
    assert res["request"]["seniority"] == "Senior"
    # Provider count is never summed into relevant_ids.
    assert len(res["relevant_ids"]) < 999


def test_graph_blocks_duplicate_tool_calls() -> None:
    def ok_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 1, "results": [_make_raw_adzuna_item(1)]})

    settings = Settings(min_relevant=10, max_broadenings=0, max_round_calls=2, max_api_calls=5)
    client = AdzunaClient(
        app_id="test-id",
        app_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
        sleep_fn=lambda _: None,
    )
    model = FakeGatherModel(emit_duplicate_once=True)
    graph = build_graph(
        model, checkpointer=InMemorySaver(), settings=settings, search_client=client
    )

    initial = create_initial_state("Data Analyst, Bangalore", run_id="dup-block-1")
    res = graph.invoke(initial, {"configurable": {"thread_id": "dup-block-1"}})
    assert any(w["code"] == "duplicate_query_blocked" for w in res["warnings"])
