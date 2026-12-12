"""Intake node for normalizing initial request state."""

from __future__ import annotations

from typing import Any

from talentscout.schemas import HiringRequest, RunStatus, resolve_country
from talentscout.state import TalentScoutState


def intake_node(state: TalentScoutState) -> dict[str, Any]:
    """Normalize raw request and any structured overrides without external calls."""
    req = HiringRequest.model_validate(state.get("request") or {})
    location_hint = (
        ", ".join(p for p in (req.city, req.region, req.country) if p) or state["raw_request"]
    )
    code, default_currency = resolve_country(location_hint, req.country_code)

    updates: dict[str, Any] = {}
    if code and not req.country_code:
        updates["country_code"] = code
    if default_currency and not req.currency:
        updates["currency"] = default_currency
    if updates:
        req = req.model_copy(update=updates)

    return {
        "request": req.model_dump(mode="json"),
        "status": RunStatus.RUNNING.value,
    }
