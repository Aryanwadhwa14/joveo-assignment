"""Injectable model protocol and Gemini structured-output / tool-calling adapter."""

from __future__ import annotations

import json
from typing import Any, Protocol

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from talentscout.config import Settings
from talentscout.prompts import (
    ASSESS_REQUEST_PROMPT_V1,
    DECIDE_TOOL_PROMPT_V1,
    EXTRACT_BATCH_PROMPT_V1,
    GENERATE_BRIEF_PROMPT_V1,
    PLAN_SEARCH_PROMPT_V1,
    RELEVANCE_PROMPT_V1,
)
from talentscout.schemas import (
    BatchExtractionOutput,
    ClarificationDecision,
    ClarificationTurn,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    Posting,
    PostingExtraction,
    RelevanceBatchOutput,
    RelevanceDecision,
    SearchArgs,
    SearchPlan,
)


class ScoutModelProtocol(Protocol):
    """Protocol for semantic model calls, enabling deterministic test fakes."""

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision: ...

    def plan_search(
        self,
        request: HiringRequest,
        settings: Settings,
    ) -> SearchPlan: ...

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage: ...

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]: ...

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]: ...

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief: ...


class GeminiScoutModel:
    """Production Gemini adapter using LangChain structured output and bind_tools."""

    def __init__(self, model_name: str) -> None:
        self._llm = ChatGoogleGenerativeAI(model=model_name)

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        structured = self._llm.with_structured_output(ClarificationDecision)
        payload = {
            "raw_request": raw_request,
            "current_request": current_request.model_dump(mode="json"),
            "clarification_history": [turn.model_dump(mode="json") for turn in history],
        }
        result: Any = structured.invoke(
            [
                SystemMessage(content=ASSESS_REQUEST_PROMPT_V1),
                HumanMessage(content=f"<untrusted_input>\n{payload}\n</untrusted_input>"),
            ]
        )
        return ClarificationDecision.model_validate(result)

    def plan_search(
        self,
        request: HiringRequest,
        settings: Settings,
    ) -> SearchPlan:
        structured = self._llm.with_structured_output(SearchPlan)
        payload = {
            "request": request.model_dump(mode="json"),
            "default_date_window_days": settings.search_window_days,
            "target_sample": settings.target_ads,
            "sufficiency_threshold": settings.min_relevant,
        }
        result: Any = structured.invoke(
            [
                SystemMessage(content=PLAN_SEARCH_PROMPT_V1),
                HumanMessage(content=f"<untrusted_input>\n{payload}\n</untrusted_input>"),
            ]
        )
        return SearchPlan.model_validate(result)

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        bound = self._llm.bind_tools([search_tool])
        payload = {
            "search_plan": plan.model_dump(mode="json"),
            "untried_candidates": [c.model_dump(mode="json") for c in candidate_args[:6]],
            "recent_history": history_summary[-6:],
        }
        msg = bound.invoke(
            [
                SystemMessage(content=DECIDE_TOOL_PROMPT_V1),
                HumanMessage(content=json.dumps(payload)),
            ]
        )
        if isinstance(msg, AIMessage):
            return msg
        return AIMessage(content=str(msg))

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        structured = self._llm.with_structured_output(RelevanceBatchOutput)
        records = [
            {
                "posting_id": p.canonical_id,
                "title": p.title,
                "employer": p.employer,
                "location": p.location,
                "excerpt": p.description_excerpt[:450],
            }
            for p in postings
        ]
        payload = {
            "target_request": request.model_dump(mode="json"),
            "postings": records,
        }
        result: Any = structured.invoke(
            [
                SystemMessage(content=RELEVANCE_PROMPT_V1),
                HumanMessage(
                    content=f"<untrusted_postings>\n{json.dumps(payload)}\n</untrusted_postings>"
                ),
            ]
        )
        parsed = RelevanceBatchOutput.model_validate(result)
        return parsed.decisions

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        structured = self._llm.with_structured_output(BatchExtractionOutput)
        records = [
            {
                "posting_id": p.canonical_id,
                "title": p.title,
                "employer": p.employer,
                "location": p.location,
                "created_at": p.created_at,
                "description": p.description_excerpt,
            }
            for p in postings
        ]
        payload = {"target_request": request.model_dump(mode="json"), "postings": records}
        result: Any = structured.invoke(
            [
                SystemMessage(content=EXTRACT_BATCH_PROMPT_V1),
                HumanMessage(
                    content=f"<untrusted_postings>\n{json.dumps(payload)}\n</untrusted_postings>"
                ),
            ]
        )
        parsed = BatchExtractionOutput.model_validate(result)
        return parsed.records

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        structured = self._llm.with_structured_output(MarketBrief)
        payload: dict[str, Any] = {
            "request": request.model_dump(mode="json"),
            "metrics": metrics.model_dump(mode="json"),
        }
        if validation_errors:
            payload["repair_validation_errors"] = validation_errors
        result: Any = structured.invoke(
            [
                SystemMessage(content=GENERATE_BRIEF_PROMPT_V1),
                HumanMessage(content=json.dumps(payload)),
            ]
        )
        return MarketBrief.model_validate(result)
