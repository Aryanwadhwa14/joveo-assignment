"""Request assessment, human-in-the-loop interrupt, and safe-stop nodes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from langgraph.types import interrupt

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.schemas import (
    ClarificationTurn,
    HiringRequest,
    Question,
    RunStatus,
    RunWarning,
    resolve_country,
)
from talentscout.state import TalentScoutState


def _normalize_answers(raw_payload: Any, questions: list[Question]) -> dict[str, str]:
    if isinstance(raw_payload, str):
        text = raw_payload.strip()
        if questions:
            return {questions[0].id: text[:300]}
        return {"response": text[:300]}
    if isinstance(raw_payload, dict):
        answers: dict[str, str] = {}
        for q in questions:
            val = raw_payload.get(q.id)
            if val is None and q.field in raw_payload:
                val = raw_payload.get(q.field)
            if val is not None:
                answers[q.id] = str(val).strip()[:300]
        return answers
    return {}


def make_assess_request_node(
    model: ScoutModelProtocol,
    settings: Settings,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Create the assess_request node bound to an injectable model and settings."""

    def assess_request_node(state: TalentScoutState) -> dict[str, Any]:
        if state.get("cancelled"):
            return {"status": RunStatus.CANCELLED.value}

        current_req = HiringRequest.model_validate(state.get("request") or {})
        history = [
            ClarificationTurn.model_validate(t) for t in state.get("clarification_history", [])
        ]
        decision = model.assess_request(state["raw_request"], current_req, history)

        req = decision.extracted_request
        location_hint = ", ".join(p for p in (req.city, req.region, req.country) if p)
        code, default_currency = resolve_country(location_hint, req.country_code)
        if code and not req.country_code:
            req = req.model_copy(update={"country_code": code})
        if default_currency and not req.currency:
            req = req.model_copy(update={"currency": default_currency})

        merged_assumptions = list(state.get("assumptions", []))
        for item in decision.assumptions:
            if item and item not in merged_assumptions:
                merged_assumptions.append(item)

        if decision.is_clear:
            return {
                "request": req.model_dump(mode="json"),
                "clarification_questions": [],
                "assumptions": merged_assumptions,
                "status": RunStatus.RUNNING.value,
            }

        current_round = int(state.get("clarification_round", 0))
        if current_round >= settings.max_clarification_rounds:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="clarification_exhausted",
                    message=(
                        "Request remained ambiguous after maximum clarification rounds; "
                        "stopped without inventing constraints."
                    ),
                    stage="assess_request",
                ).model_dump(mode="json")
            )
            return {
                "request": req.model_dump(mode="json"),
                "clarification_questions": [],
                "assumptions": merged_assumptions,
                "warnings": warnings,
                "status": RunStatus.NEEDS_INPUT.value,
            }

        return {
            "request": req.model_dump(mode="json"),
            "clarification_questions": [q.model_dump(mode="json") for q in decision.questions],
            "clarification_round": current_round + 1,
            "assumptions": merged_assumptions,
            "status": RunStatus.AWAITING_INPUT.value,
        }

    return assess_request_node


def clarify_interrupt_node(state: TalentScoutState) -> dict[str, Any]:
    """Pause the graph via LangGraph interrupt() and record validated resume answers."""
    questions = [Question.model_validate(q) for q in state.get("clarification_questions", [])]
    payload = interrupt(
        {
            "run_id": state["run_id"],
            "round": state.get("clarification_round", 1),
            "questions": [q.model_dump(mode="json") for q in questions],
        }
    )

    if isinstance(payload, dict) and payload.get("cancelled") is True:
        return {
            "cancelled": True,
            "status": RunStatus.CANCELLED.value,
        }

    answers = _normalize_answers(payload, questions)
    turn = ClarificationTurn(
        round=max(1, int(state.get("clarification_round", 1))),
        questions=questions,
        answers=answers,
    )
    history = list(state.get("clarification_history", []))
    history.append(turn.model_dump(mode="json"))

    return {
        "clarification_history": history,
        "status": RunStatus.RUNNING.value,
    }


def needs_input_stop_node(state: TalentScoutState) -> dict[str, Any]:
    """Terminal safe-stop node for cancelled runs or exhausted clarification budgets."""
    if state.get("cancelled") or state.get("status") == RunStatus.CANCELLED.value:
        warnings = list(state.get("warnings", []))
        if not any(w.get("code") == "run_cancelled" for w in warnings):
            warnings.append(
                RunWarning(
                    code="run_cancelled",
                    message="Run was cancelled during clarification.",
                    stage="clarify",
                ).model_dump(mode="json")
            )
        return {"status": RunStatus.CANCELLED.value, "warnings": warnings}

    return {"status": RunStatus.NEEDS_INPUT.value}


def route_after_assess(
    state: TalentScoutState,
) -> Literal["clear", "clarify", "needs_input"]:
    """Deterministic conditional edge after assess_request."""
    status = state.get("status")
    if state.get("cancelled") or status in (RunStatus.NEEDS_INPUT.value, RunStatus.CANCELLED.value):
        return "needs_input"
    if status == RunStatus.AWAITING_INPUT.value and state.get("clarification_questions"):
        return "clarify"
    return "clear"
