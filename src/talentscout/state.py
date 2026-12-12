"""Typed LangGraph state and single-source initializer."""

from __future__ import annotations

import operator
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from talentscout.schemas import HiringRequest, RunStatus


class TalentScoutState(TypedDict):
    run_id: str
    user_id: str | None
    raw_request: str
    request: dict[str, Any]
    clarification_questions: list[dict[str, Any]]
    clarification_history: list[dict[str, Any]]
    clarification_round: int
    require_plan_approval: bool
    plan_approved: bool
    search_plan: dict[str, Any] | None
    search_history: list[dict[str, Any]]
    broadening_count: int
    api_call_count: int
    round_call_count: int
    tool_messages: list[Any]
    pending_tool_call: dict[str, Any] | None
    pending_postings: list[dict[str, Any]]
    no_progress_rounds: int
    gather_stop_reason: str | None
    postings: dict[str, dict[str, Any]]
    relevance: dict[str, dict[str, Any]]
    relevant_ids: list[str]
    planned_batches: list[list[str]]
    batch_results: Annotated[list[dict[str, Any]], operator.add]
    aggregate: dict[str, Any] | None
    brief: dict[str, Any] | None
    warnings: list[dict[str, Any]]
    assumptions: list[str]
    status: str
    started_at: str
    cancelled: bool


def create_initial_state(
    raw_request: str,
    *,
    run_id: str | None = None,
    structured_overrides: dict[str, Any] | None = None,
    started_at: str | None = None,
    require_plan_approval: bool = False,
    user_id: str | None = None,
) -> TalentScoutState:
    """Build a complete, JSON-compatible initial graph state."""
    base_request = HiringRequest.model_validate(structured_overrides or {})
    return {
        "run_id": run_id or str(uuid4()),
        "user_id": user_id.strip() if user_id and user_id.strip() else None,
        "raw_request": raw_request.strip(),
        "request": base_request.model_dump(mode="json"),
        "clarification_questions": [],
        "clarification_history": [],
        "clarification_round": 0,
        "require_plan_approval": require_plan_approval,
        "plan_approved": False,
        "search_plan": None,
        "search_history": [],
        "broadening_count": 0,
        "api_call_count": 0,
        "round_call_count": 0,
        "tool_messages": [],
        "pending_tool_call": None,
        "pending_postings": [],
        "no_progress_rounds": 0,
        "gather_stop_reason": None,
        "postings": {},
        "relevance": {},
        "relevant_ids": [],
        "planned_batches": [],
        "batch_results": [],
        "aggregate": None,
        "brief": None,
        "warnings": [],
        "assumptions": [],
        "status": RunStatus.RUNNING.value,
        "started_at": started_at or datetime.now(UTC).isoformat(),
        "cancelled": False,
    }


class BatchWorkerState(TypedDict):
    """Typed state passed to each parallel LangGraph Send worker."""

    batch_index: int
    batch_ids: list[str]
    postings: dict[str, dict[str, Any]]
    request: dict[str, Any]
