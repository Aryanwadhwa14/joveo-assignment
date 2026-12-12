"""Search planning node preserving user constraints and scope."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from langgraph.types import interrupt

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.schemas import HiringRequest, RunStatus, RunWarning, SearchPlan, resolve_country
from talentscout.state import TalentScoutState


def make_plan_search_node(
    model: ScoutModelProtocol,
    settings: Settings,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Create the plan_search node bound to an injectable model and settings."""

    def plan_search_node(state: TalentScoutState) -> dict[str, Any]:
        req = HiringRequest.model_validate(state.get("request") or {})
        plan = model.plan_search(req, settings)

        # Preserve immutable constraints and verified country code.
        merged_constraints = list(req.explicit_constraints)
        for c in plan.immutable_constraints:
            if c and c not in merged_constraints:
                merged_constraints.append(c)

        resolved_code, _ = resolve_country(plan.location, req.country_code or plan.country_code)
        if not resolved_code:
            warnings = list(state.get("warnings", []))
            warnings.append(
                RunWarning(
                    code="unsupported_location",
                    message=(
                        f"Location '{plan.location}' is not mapped to a supported Adzuna country."
                    ),
                    stage="plan_search",
                ).model_dump(mode="json")
            )
            return {
                "warnings": warnings,
                "status": RunStatus.NEEDS_INPUT.value,
            }

        validated_plan = SearchPlan(
            variants=plan.variants[:3],
            location=plan.location,
            country_code=resolved_code,
            date_window_days=min(max(1, plan.date_window_days), 90),
            target_sample=min(plan.target_sample, settings.max_candidates),
            sufficiency_threshold=min(plan.sufficiency_threshold, settings.target_ads),
            immutable_constraints=merged_constraints,
        )

        assumptions = list(state.get("assumptions", []))
        default_note = (
            f"Search window={validated_plan.date_window_days}d, "
            f"target={validated_plan.target_sample}, "
            f"sufficiency={validated_plan.sufficiency_threshold}"
        )
        if default_note not in assumptions:
            assumptions.append(default_note)

        return {
            "search_plan": validated_plan.model_dump(mode="json"),
            "assumptions": assumptions,
            "status": (
                RunStatus.AWAITING_INPUT.value
                if state.get("require_plan_approval") and not state.get("plan_approved")
                else RunStatus.RUNNING.value
            ),
        }

    return plan_search_node


def plan_approval_interrupt_node(state: TalentScoutState) -> dict[str, Any]:
    """Pause via LangGraph interrupt() for search-plan approval, edit, or cancellation."""
    plan = SearchPlan.model_validate(state["search_plan"])
    req = HiringRequest.model_validate(state.get("request") or {})
    payload = interrupt(
        {
            "type": "plan_approval",
            "run_id": state["run_id"],
            "search_plan": plan.model_dump(mode="json"),
        }
    )

    if isinstance(payload, dict) and (
        payload.get("cancelled") is True or payload.get("action") == "cancel"
    ):
        return {"cancelled": True, "status": RunStatus.CANCELLED.value}

    assumptions = list(state.get("assumptions", []))
    warnings = list(state.get("warnings", []))
    updated_plan = plan

    if isinstance(payload, dict) and payload.get("action") == "edit":
        raw_variants = payload.get("variants")
        variants = (
            [str(v).strip() for v in raw_variants if str(v).strip()][:3]
            if isinstance(raw_variants, list)
            else plan.variants
        )
        if not variants:
            variants = plan.variants

        raw_location = str(payload.get("location") or plan.location).strip() or plan.location
        # Preserve explicit city constraint if set by user.
        if req.city and req.city.lower() not in raw_location.lower():
            raw_location = plan.location
            warnings.append(
                RunWarning(
                    code="plan_edit_constraint_preserved",
                    message=f"Preserved explicit city constraint '{req.city}' in search location.",
                    stage="plan_approval",
                ).model_dump(mode="json")
            )

        resolved_code, _ = resolve_country(raw_location, req.country_code or plan.country_code)
        if not resolved_code:
            raw_location = plan.location
            resolved_code = plan.country_code

        raw_days = payload.get("date_window_days", plan.date_window_days)
        try:
            days = min(max(1, int(raw_days)), 90)
        except (TypeError, ValueError):
            days = plan.date_window_days

        updated_plan = plan.model_copy(
            update={
                "variants": variants,
                "location": raw_location,
                "country_code": resolved_code,
                "date_window_days": days,
                "immutable_constraints": list(
                    dict.fromkeys([*req.explicit_constraints, *plan.immutable_constraints])
                ),
            }
        )
        assumptions.append("User edited and approved the search plan.")
    else:
        assumptions.append("User approved the search plan.")

    return {
        "search_plan": updated_plan.model_dump(mode="json"),
        "plan_approved": True,
        "assumptions": assumptions,
        "warnings": warnings,
        "status": RunStatus.RUNNING.value,
    }


def route_after_plan(
    state: TalentScoutState,
) -> Literal["approve_plan", "gather", "stop"]:
    """Route to plan_approval_interrupt when requested, or straight to gathering."""
    if state.get("status") == RunStatus.NEEDS_INPUT.value or not state.get("search_plan"):
        return "stop"
    if state.get("require_plan_approval") and not state.get("plan_approved"):
        return "approve_plan"
    return "gather"


def route_after_plan_approval(
    state: TalentScoutState,
) -> Literal["gather", "stop"]:
    """Route to gathering if approved, or safe-stop if cancelled."""
    if state.get("cancelled") or state.get("status") == RunStatus.CANCELLED.value:
        return "stop"
    return "gather"
