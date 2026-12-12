"""Deterministic scope checks and cached LLM relevance filtering."""

from __future__ import annotations

from typing import Any

from talentscout.models import ScoutModelProtocol
from talentscout.schemas import HiringRequest, Posting, RelevanceDecision, WorkMode


def check_deterministic_scope(posting: Posting, request: HiringRequest) -> RelevanceDecision | None:
    """Reject postings that clearly violate explicit city or work-mode constraints."""
    if request.city and posting.location:
        city_lower = request.city.strip().lower()
        loc_lower = posting.location.lower()
        blr_alias = city_lower in ("bangalore", "bengaluru") and (
            "bangalore" in loc_lower or "bengaluru" in loc_lower
        )
        # Only reject deterministically if location names a specific city/state.
        if city_lower not in loc_lower and not blr_alias and "," in loc_lower:
            return RelevanceDecision(
                posting_id=posting.canonical_id,
                label="irrelevant",
                reason=(
                    f"Location '{posting.location}' does not match requested city '{request.city}'."
                ),
                scope_match=False,
            )

    if request.work_mode == WorkMode.REMOTE:
        text = f"{posting.title} {posting.description_excerpt}".lower()
        if any(
            phrase in text
            for phrase in ("onsite only", "on-site only", "in-office only", "100% onsite")
        ):
            return RelevanceDecision(
                posting_id=posting.canonical_id,
                label="irrelevant",
                reason="Posting requires onsite-only work, conflicting with remote constraint.",
                scope_match=False,
            )

    return None


def classify_unseen_postings(
    postings: dict[str, dict[str, Any]],
    existing_relevance: dict[str, dict[str, Any]],
    request: HiringRequest,
    model: ScoutModelProtocol,
    *,
    batch_size: int = 25,
) -> dict[str, dict[str, Any]]:
    """Classify only postings not yet in existing_relevance, caching results by ID."""
    updated = {k: dict(v) for k, v in existing_relevance.items()}
    to_classify: list[Posting] = []

    for pid, raw in postings.items():
        if pid in updated:
            continue
        posting = Posting.model_validate(raw)
        det = check_deterministic_scope(posting, request)
        if det is not None:
            updated[pid] = det.model_dump(mode="json")
        else:
            to_classify.append(posting)

    for start in range(0, len(to_classify), batch_size):
        chunk = to_classify[start : start + batch_size]
        expected_ids = {p.canonical_id for p in chunk}
        decisions = model.classify_relevance(request, chunk)

        seen_in_chunk: set[str] = set()
        for dec in decisions:
            if dec.posting_id in expected_ids and dec.posting_id not in seen_in_chunk:
                updated[dec.posting_id] = dec.model_dump(mode="json")
                seen_in_chunk.add(dec.posting_id)

        for pid in expected_ids - seen_in_chunk:
            updated[pid] = RelevanceDecision(
                posting_id=pid,
                label="uncertain",
                reason="Missing model classification; marked uncertain.",
                scope_match=True,
            ).model_dump(mode="json")

    return updated
