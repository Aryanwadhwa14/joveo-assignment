"""Brief generation, fact-checking repair, degraded fallback, and final status nodes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from talentscout.models import ScoutModelProtocol
from talentscout.schemas import HiringRequest, MarketBrief, MarketMetrics, RunStatus, RunWarning
from talentscout.services.briefing import (
    align_brief_with_state,
    build_degraded_brief,
    validate_brief_against_metrics,
)
from talentscout.state import TalentScoutState

_MAX_REPAIR_ATTEMPTS = 2


def make_generate_brief_node(
    model: ScoutModelProtocol,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Generate a validated MarketBrief with bounded repair and deterministic fallback."""

    def generate_brief_node(state: TalentScoutState) -> dict[str, Any]:
        metrics = MarketMetrics.model_validate(state["aggregate"])
        request = HiringRequest.model_validate(state.get("request") or {})
        warnings = list(state.get("warnings", []))

        if metrics.relevant_count == 0:
            brief = build_degraded_brief(metrics, request, state, is_degraded=False)
            return {"brief": brief.model_dump(mode="json"), "warnings": warnings}

        validation_errors: list[str] | None = None
        for attempt in range(_MAX_REPAIR_ATTEMPTS + 1):
            try:
                candidate = model.generate_brief(
                    request,
                    metrics,
                    validation_errors=validation_errors,
                )
            except Exception as exc:
                validation_errors = [
                    f"Model output error (attempt {attempt + 1}): {str(exc)[:200]}"
                ]
                continue

            errors = validate_brief_against_metrics(candidate, metrics)
            if not errors:
                aligned = align_brief_with_state(candidate, metrics, state)
                return {"brief": aligned.model_dump(mode="json"), "warnings": warnings}
            validation_errors = errors

        warnings.append(
            RunWarning(
                code="brief_degraded_fallback",
                message=(
                    "Narrative brief failed validation after bounded retries; "
                    "returned deterministic metrics brief."
                ),
                stage="generate_brief",
            ).model_dump(mode="json")
        )
        fallback = build_degraded_brief(metrics, request, state, is_degraded=True)
        return {"brief": fallback.model_dump(mode="json"), "warnings": warnings}

    return generate_brief_node


def validate_evidence_and_export_node(state: TalentScoutState) -> dict[str, Any]:
    """Finalize run status (complete, partial, or failed) after brief validation."""
    metrics = MarketMetrics.model_validate(state["aggregate"])
    brief = MarketBrief.model_validate(state["brief"])

    if metrics.collection_status == "failed":
        status = RunStatus.FAILED.value
    elif metrics.collection_status in ("partial", "empty") or brief.is_degraded:
        status = RunStatus.PARTIAL.value
    else:
        status = RunStatus.COMPLETE.value

    return {"status": status}
