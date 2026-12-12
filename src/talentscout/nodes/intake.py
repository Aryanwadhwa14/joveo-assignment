"""Intake node for normalizing initial request state and applying explicit user preferences."""

from __future__ import annotations

from typing import Any

from langgraph.config import get_store
from langgraph.store.base import BaseStore

from talentscout.schemas import (
    HiringRequest,
    RunStatus,
    UserPreferences,
    WorkMode,
    resolve_country,
)
from talentscout.state import TalentScoutState


def preference_namespace(user_id: str) -> tuple[str, str, str]:
    """Return isolated LangGraph Store namespace for a user's approved preferences."""
    return ("users", user_id.strip(), "preferences")


def load_user_preferences(store: BaseStore | None, user_id: str | None) -> UserPreferences | None:
    """Read explicitly saved UserPreferences from LangGraph Store if available."""
    if store is None or not user_id:
        return None
    item = store.get(preference_namespace(user_id), "defaults")
    if item is None or not isinstance(item.value, dict):
        return None
    return UserPreferences.model_validate(item.value)


def save_user_preferences(
    store: BaseStore,
    user_id: str,
    prefs: UserPreferences,
) -> UserPreferences:
    """Persist explicitly approved UserPreferences into an isolated user namespace."""
    cleaned = UserPreferences(
        currency=prefs.currency.strip().upper()
        if prefs.currency and prefs.currency.strip()
        else None,
        default_work_mode=prefs.default_work_mode,
        preferred_location=(
            prefs.preferred_location.strip()
            if prefs.preferred_location and prefs.preferred_location.strip()
            else None
        ),
    )
    store.put(preference_namespace(user_id), "defaults", cleaned.model_dump(mode="json"))
    return cleaned


def intake_node(state: TalentScoutState, store: BaseStore | None = None) -> dict[str, Any]:
    """Normalize request and apply non-conflicting stored preferences."""
    req = HiringRequest.model_validate(state.get("request") or {})
    assumptions = list(state.get("assumptions", []))

    active_store = store
    if active_store is None:
        try:
            active_store = get_store()
        except RuntimeError:
            active_store = None

    prefs = load_user_preferences(active_store, state.get("user_id"))
    updates: dict[str, Any] = {}

    if prefs is not None:
        if prefs.currency and not req.currency:
            updates["currency"] = prefs.currency
            assumptions.append(f"Applied saved preference: currency={prefs.currency}.")
        if (
            prefs.default_work_mode != WorkMode.UNSPECIFIED
            and req.work_mode == WorkMode.UNSPECIFIED
        ):
            updates["work_mode"] = prefs.default_work_mode
            assumptions.append(
                f"Applied saved preference: work_mode={prefs.default_work_mode.value}."
            )
        has_explicit_loc = any((req.city, req.region, req.country))
        if prefs.preferred_location and not has_explicit_loc:
            # Only apply preferred_location when raw_request doesn't already name a city/country.
            raw_code, _ = resolve_country(state["raw_request"])
            if raw_code is None and "," not in state["raw_request"]:
                updates["city"] = prefs.preferred_location
                assumptions.append(
                    f"Applied saved preference: preferred_location={prefs.preferred_location}."
                )

    if updates:
        req = req.model_copy(update=updates)

    location_hint = (
        ", ".join(p for p in (req.city, req.region, req.country) if p) or state["raw_request"]
    )
    code, default_currency = resolve_country(location_hint, req.country_code)

    geo_updates: dict[str, Any] = {}
    if code and not req.country_code:
        geo_updates["country_code"] = code
    if default_currency and not req.currency:
        geo_updates["currency"] = default_currency
    if geo_updates:
        req = req.model_copy(update=geo_updates)

    return {
        "request": req.model_dump(mode="json"),
        "assumptions": assumptions,
        "status": RunStatus.RUNNING.value,
    }
