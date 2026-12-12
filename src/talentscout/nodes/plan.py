"""Search planning node preserving user constraints and scope."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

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
            "status": RunStatus.RUNNING.value,
        }

    return plan_search_node
