"""Injectable model protocol and Gemini structured-output adapter."""

from __future__ import annotations

from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from talentscout.config import Settings
from talentscout.prompts import ASSESS_REQUEST_PROMPT_V1, PLAN_SEARCH_PROMPT_V1
from talentscout.schemas import ClarificationDecision, ClarificationTurn, HiringRequest, SearchPlan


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


class GeminiScoutModel:
    """Production Gemini adapter using LangChain structured output."""

    def __init__(self, model_name: str, temperature: float = 0.0) -> None:
        self._llm = ChatGoogleGenerativeAI(model=model_name, temperature=temperature)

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
