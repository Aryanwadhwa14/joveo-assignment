"""Model-driven job gathering, deduplication, relevance filtering, and broadening nodes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.schemas import (
    HiringRequest,
    Posting,
    RunWarning,
    SearchArgs,
    SearchPlan,
    ToolResult,
)
from talentscout.services.dedupe import dedupe_postings
from talentscout.services.relevance import classify_unseen_postings
from talentscout.state import TalentScoutState


def _query_key(
    what: str, where: str, country_code: str, page: int, max_days_old: int
) -> tuple[str, str, str, int, int]:
    return (
        what.strip().lower(),
        where.strip().lower(),
        country_code.strip().lower(),
        page,
        max_days_old,
    )


def _attempted_keys(history: list[dict[str, Any]]) -> set[tuple[str, str, str, int, int]]:
    return {
        _query_key(
            h["query"],
            h["where"],
            h["country_code"],
            int(h["page"]),
            int(h["max_days_old"]),
        )
        for h in history
    }


def _candidate_args_for_plan(
    plan: SearchPlan,
    history: list[dict[str, Any]],
    *,
    max_pages: int = 3,
) -> list[SearchArgs]:
    tried = _attempted_keys(history)
    candidates: list[SearchArgs] = []
    for page in range(1, max_pages + 1):
        for variant in plan.variants[:3]:
            key = _query_key(variant, plan.location, plan.country_code, page, plan.date_window_days)
            if key not in tried:
                candidates.append(
                    SearchArgs(
                        what=variant,
                        where=plan.location,
                        country_code=plan.country_code,
                        page=page,
                        results_per_page=50,
                        max_days_old=plan.date_window_days,
                    )
                )
    return candidates


def make_agent_decide_tool_node(
    model: ScoutModelProtocol,
    search_tool: BaseTool,
    settings: Settings,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Ask the bound model to select the next search_jobs tool call within budget."""

    def agent_decide_tool_node(state: TalentScoutState) -> dict[str, Any]:
        plan_raw = state.get("search_plan")
        if not plan_raw:
            return {"pending_tool_call": None, "gather_stop_reason": "missing_plan"}

        if int(state.get("api_call_count", 0)) >= settings.max_api_calls:
            return {"pending_tool_call": None, "gather_stop_reason": "api_budget_exhausted"}
        if int(state.get("round_call_count", 0)) >= settings.max_round_calls:
            return {"pending_tool_call": None, "gather_stop_reason": "round_budget_exhausted"}

        plan = SearchPlan.model_validate(plan_raw)
        history = list(state.get("search_history", []))
        candidates = _candidate_args_for_plan(plan, history)
        if not candidates:
            return {"pending_tool_call": None, "gather_stop_reason": "no_untried_candidates"}

        history_summary = [
            {
                "query": h["query"],
                "where": h["where"],
                "page": h["page"],
                "max_days_old": h["max_days_old"],
                "status": h["status"],
                "results_count": h["results_count"],
            }
            for h in history
        ]
        ai_msg = model.decide_search_call(search_tool, plan, candidates, history_summary)
        tool_msgs = list(state.get("tool_messages", []))[-10:]
        tool_msgs.append({"role": "ai", "tool_calls": ai_msg.tool_calls})

        if not ai_msg.tool_calls:
            return {
                "tool_messages": tool_msgs,
                "pending_tool_call": None,
                "gather_stop_reason": "model_declined_tool",
            }

        call = ai_msg.tool_calls[0]
        if call.get("name") != search_tool.name:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="invalid_tool_name",
                    message=f"Rejected unexpected tool call '{call.get('name')}'.",
                    stage="agent_decide_tool",
                ).model_dump(mode="json")
            )
            return {
                "tool_messages": tool_msgs,
                "pending_tool_call": None,
                "warnings": warnings,
                "gather_stop_reason": "invalid_tool_name",
            }

        try:
            args = SearchArgs.model_validate(call.get("args") or {})
        except Exception:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="invalid_tool_args",
                    message="Model emitted invalid search_jobs arguments.",
                    stage="agent_decide_tool",
                ).model_dump(mode="json")
            )
            return {
                "tool_messages": tool_msgs,
                "pending_tool_call": None,
                "warnings": warnings,
                "gather_stop_reason": "invalid_tool_args",
            }

        allowed_variants = {v.strip().lower() for v in plan.variants}
        out_of_plan = (
            args.country_code.lower() != plan.country_code.lower()
            or args.what.strip().lower() not in allowed_variants
            or args.where.strip().lower() != plan.location.strip().lower()
            or args.max_days_old > plan.date_window_days
        )
        if out_of_plan:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="out_of_plan_tool_args",
                    message=(
                        f"Blocked out-of-plan search call for '{args.what}' in '{args.where}' "
                        f"({args.country_code}, {args.max_days_old}d)."
                    ),
                    stage="agent_decide_tool",
                ).model_dump(mode="json")
            )
            return {
                "tool_messages": tool_msgs,
                "pending_tool_call": None,
                "warnings": warnings,
                "gather_stop_reason": "out_of_plan_tool_args",
            }

        tried = _attempted_keys(history)
        key = _query_key(args.what, args.where, args.country_code, args.page, args.max_days_old)
        if key in tried:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="duplicate_query_blocked",
                    message=f"Blocked duplicate search call for '{args.what}' page {args.page}.",
                    stage="agent_decide_tool",
                ).model_dump(mode="json")
            )
            return {
                "tool_messages": tool_msgs,
                "pending_tool_call": None,
                "warnings": warnings,
                "gather_stop_reason": "duplicate_query_blocked",
            }

        return {
            "tool_messages": tool_msgs,
            "pending_tool_call": {
                "id": call.get("id") or f"call_{len(history) + 1}",
                "args": args.model_dump(mode="json"),
            },
            "gather_stop_reason": None,
        }

    return agent_decide_tool_node


def make_execute_jobs_tool_node(
    search_tool: BaseTool,
    settings: Settings | None = None,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Execute the validated search_jobs @tool and record bounded attempt metadata."""

    def execute_jobs_tool_node(state: TalentScoutState) -> dict[str, Any]:
        pending = state.get("pending_tool_call")
        if not pending:
            return {"pending_postings": []}

        invoke_args = dict(pending["args"])
        if settings is not None:
            rem_api = max(0, settings.max_api_calls - int(state.get("api_call_count", 0)))
            rem_round = max(0, settings.max_round_calls - int(state.get("round_call_count", 0)))
            invoke_args["remaining_budget"] = min(rem_api, rem_round)

        raw_json = search_tool.invoke(invoke_args)
        result = ToolResult.model_validate_json(raw_json)

        history = list(state.get("search_history", []))
        history.append(result.attempt.model_dump(mode="json"))

        warnings = list(state.get("warnings", []))
        if result.warning is not None:
            warnings.append(result.warning.model_dump(mode="json"))

        compact_summary = (
            f"status={result.attempt.status} results={result.attempt.results_count} "
            f"provider_count={result.attempt.provider_count}"
        )
        tool_msgs = list(state.get("tool_messages", []))[-10:]
        tool_msgs.append(
            ToolMessage(content=compact_summary, tool_call_id=pending["id"]).model_dump(mode="json")
        )

        return {
            "search_history": history,
            "api_call_count": int(state.get("api_call_count", 0)) + result.attempt.http_attempts,
            "round_call_count": int(state.get("round_call_count", 0))
            + result.attempt.http_attempts,
            "pending_postings": [p.model_dump(mode="json") for p in result.postings],
            "pending_tool_call": None,
            "tool_messages": tool_msgs,
            "warnings": warnings,
        }

    return execute_jobs_tool_node


def make_normalize_dedupe_filter_node(
    model: ScoutModelProtocol,
    settings: Settings,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Deduplicate fetched postings and classify unseen postings for relevance."""

    def normalize_dedupe_filter_node(state: TalentScoutState) -> dict[str, Any]:
        incoming = [Posting.model_validate(p) for p in state.get("pending_postings", [])]
        prev_relevant = set(state.get("relevant_ids", []))

        updated_postings, _new_ids, _dups = dedupe_postings(
            state.get("postings", {}),
            incoming,
            max_candidates=settings.max_candidates,
        )
        request = HiringRequest.model_validate(state.get("request") or {})
        updated_relevance = classify_unseen_postings(
            updated_postings,
            state.get("relevance", {}),
            request,
            model,
        )

        relevant_ids = [
            pid
            for pid, dec in updated_relevance.items()
            if dec.get("label") == "relevant" and pid in updated_postings
        ]
        gained_relevant = len(set(relevant_ids) - prev_relevant)
        no_progress = 0 if gained_relevant > 0 else int(state.get("no_progress_rounds", 0)) + 1

        warnings = list(state.get("warnings", []))
        plan_raw = state.get("search_plan")
        if plan_raw:
            plan = SearchPlan.model_validate(plan_raw)
            hit_cap = (
                len(updated_postings) >= settings.max_candidates
                or int(state.get("api_call_count", 0)) >= settings.max_api_calls
            )
            if (
                len(relevant_ids) < plan.sufficiency_threshold
                and hit_cap
                and not any(w.get("code") == "insufficient_relevant_sample" for w in warnings)
            ):
                warnings.append(
                    RunWarning(
                        code="insufficient_relevant_sample",
                        message=(
                            f"Gathered {len(relevant_ids)} relevant postings (below target "
                            f"threshold {plan.sufficiency_threshold}) before hitting cap."
                        ),
                        stage="normalize_dedupe_filter",
                    ).model_dump(mode="json")
                )

        return {
            "postings": updated_postings,
            "pending_postings": [],
            "relevance": updated_relevance,
            "relevant_ids": relevant_ids,
            "no_progress_rounds": no_progress,
            "warnings": warnings,
        }

    return normalize_dedupe_filter_node


def _date_is_locked(plan: SearchPlan) -> bool:
    joined = " ".join(plan.immutable_constraints).lower()
    return any(tok in joined for tok in ("days", "week", "month", "date", "window"))


def make_broaden_search_node(settings: Settings) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Broaden search variants or date window within user constraints (max 2 rounds)."""

    def broaden_search_node(state: TalentScoutState) -> dict[str, Any]:
        plan = SearchPlan.model_validate(state["search_plan"])
        request = HiringRequest.model_validate(state.get("request") or {})
        round_num = int(state.get("broadening_count", 0)) + 1
        assumptions = list(state.get("assumptions", []))
        warnings = list(state.get("warnings", []))

        new_variants = list(plan.variants)
        new_window = plan.date_window_days
        broadened = False

        if round_num == 1:
            base_role = request.role or plan.variants[0]
            # Add broader title variant without dropping explicit seniority.
            if request.seniority:
                candidate_variant = f"{request.seniority} {base_role}"
            else:
                candidate_variant = f"{base_role} Specialist"
            if candidate_variant not in new_variants and len(new_variants) < 3:
                new_variants.append(candidate_variant)
                broadened = True
                assumptions.append(f"Broadening 1: added title variant '{candidate_variant}'.")

        if (round_num >= 2 or not broadened) and not _date_is_locked(plan):
            next_window = 60 if plan.date_window_days < 60 else 90
            if next_window > plan.date_window_days:
                new_window = next_window
                broadened = True
                assumptions.append(
                    f"Broadening {round_num}: widened date window to {new_window} days."
                )

        if not broadened:
            warnings.append(
                RunWarning(
                    code="no_legal_broadening",
                    message=("No legal search broadening available without violating constraints."),
                    stage="broaden_search",
                ).model_dump(mode="json")
            )

        updated_plan = plan.model_copy(
            update={"variants": new_variants[:3], "date_window_days": new_window}
        )
        return {
            "search_plan": updated_plan.model_dump(mode="json"),
            "broadening_count": round_num,
            "round_call_count": 0,
            "no_progress_rounds": 0,
            "assumptions": assumptions,
            "warnings": warnings,
        }

    return broaden_search_node


def route_after_decide(state: TalentScoutState) -> Literal["execute", "check_sufficiency"]:
    """Conditional edge after agent_decide_tool."""
    if state.get("pending_tool_call"):
        return "execute"
    return "check_sufficiency"


def make_route_after_filter(
    settings: Settings,
) -> Callable[[TalentScoutState], Literal["more", "broaden", "done"]]:
    """Conditional edge checking sufficiency, auth failures, budget, and broadening."""

    def route_after_filter(state: TalentScoutState) -> Literal["more", "broaden", "done"]:
        history = state.get("search_history", [])
        if history and history[-1].get("status") == "auth_error":
            return "done"

        plan_raw = state.get("search_plan")
        if not plan_raw:
            return "done"
        plan = SearchPlan.model_validate(plan_raw)

        relevant_count = len(state.get("relevant_ids", []))
        if relevant_count >= plan.sufficiency_threshold:
            return "done"
        if len(state.get("postings", {})) >= settings.max_candidates:
            return "done"
        if int(state.get("api_call_count", 0)) >= settings.max_api_calls:
            return "done"
        if int(state.get("no_progress_rounds", 0)) >= 2:
            if int(state.get("broadening_count", 0)) < settings.max_broadenings:
                return "broaden"
            return "done"

        untried = _candidate_args_for_plan(plan, history)
        if untried and int(state.get("round_call_count", 0)) < settings.max_round_calls:
            return "more"

        if int(state.get("broadening_count", 0)) < settings.max_broadenings:
            return "broaden"

        return "done"

    return route_after_filter
