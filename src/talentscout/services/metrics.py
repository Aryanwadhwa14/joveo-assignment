"""Deterministic market metrics, confidence thresholds, and outlook policy."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Literal

from talentscout.schemas import (
    BatchResult,
    EmployerStat,
    HiringRequest,
    MarketMetrics,
    OutlookSummary,
    Posting,
    PostingExtraction,
    SkillStat,
)
from talentscout.services.salary import compute_compensation_stats
from talentscout.services.skills import canonicalize_skill, is_evidence_grounded


def compute_confidence(
    supporting_count: int,
    coverage: float,
    *,
    cap_medium: bool = False,
) -> Literal["High", "Medium", "Low"]:
    """Apply PRD confidence heuristics: High (>=50, >=70%), Medium (>=15, >=30%), else Low."""
    if supporting_count >= 50 and coverage >= 0.70 and not cap_medium:
        return "High"
    if supporting_count >= 15 and coverage >= 0.30:
        return "Medium"
    return "Low"


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _determine_collection_status(
    search_history: list[dict[str, Any]],
    relevant_count: int,
    failed_analysis_count: int,
    sufficiency_threshold: int | None = None,
) -> Literal["complete", "partial", "empty", "failed"]:
    if not search_history:
        return "empty" if relevant_count == 0 else "complete"
    statuses = [h.get("status") for h in search_history]
    had_ok = any(s in ("ok", "empty") for s in statuses)
    had_error = any(
        s in ("auth_error", "rate_limited", "timeout", "server_error", "invalid_json")
        for s in statuses
    )
    if not had_ok and had_error:
        return "failed"
    if relevant_count == 0:
        return "empty"
    below_threshold = sufficiency_threshold is not None and relevant_count < sufficiency_threshold
    if had_error or failed_analysis_count > 0 or below_threshold:
        return "partial"
    return "complete"


def _compute_outlook(
    *,
    relevant_count: int,
    distinct_employers: int,
    recent_14d_count: int,
    known_dates_count: int,
    collection_status: str,
) -> OutlookSummary:
    date_coverage = (known_dates_count / relevant_count) if relevant_count > 0 else 0.0
    recent_share = (recent_14d_count / known_dates_count) if known_dates_count > 0 else 0.0

    if (
        relevant_count >= 100
        and distinct_employers >= 20
        and known_dates_count > 0
        and date_coverage >= 0.50
        and recent_share >= 0.50
    ):
        return OutlookSummary(
            label="Hard to fill",
            reason=(
                f"High recent demand ({relevant_count} relevant ads across {distinct_employers} "
                f"employers; {recent_14d_count}/{known_dates_count} dated ads <=14 days old). "
                "Job ads alone do not measure candidate supply or actual time-to-hire."
            ),
            confidence="Medium" if collection_status == "complete" else "Low",
        )

    if relevant_count < 15 or collection_status in ("partial", "empty", "failed"):
        return OutlookSummary(
            label="Competitive",
            reason=(
                f"Default Competitive outlook with uncertainty (relevant sample={relevant_count}, "
                f"status={collection_status}). Job postings reflect employer demand only and "
                "cannot establish candidate supply."
            ),
            confidence="Low",
        )

    return OutlookSummary(
        label="Competitive",
        reason=(
            f"Observed {relevant_count} relevant postings across {distinct_employers} employers. "
            "Job ads alone do not measure candidate supply or actual time-to-hire."
        ),
        confidence="Medium",
    )


def compute_market_metrics(
    *,
    postings_map: dict[str, dict[str, Any]],
    relevant_ids: list[str],
    batch_results_raw: list[dict[str, Any]],
    search_history: list[dict[str, Any]],
    request_raw: dict[str, Any],
    started_at: str,
    sufficiency_threshold: int | None = None,
) -> MarketMetrics:
    """Compute canonical MarketMetrics deterministically from state records."""
    request = HiringRequest.model_validate(request_raw)
    relevant_postings = [
        Posting.model_validate(postings_map[pid]) for pid in relevant_ids if pid in postings_map
    ]
    relevant_set = {p.canonical_id for p in relevant_postings}

    # Merge validated per-ID extractions; reject unknown/duplicate IDs.
    extractions_by_id: dict[str, PostingExtraction] = {}
    failed_ids: set[str] = set()
    for raw_batch in batch_results_raw:
        batch = BatchResult.model_validate(raw_batch)
        for fid in batch.failed_ids:
            if fid in relevant_set:
                failed_ids.add(fid)
        for rec in batch.records:
            if rec.posting_id in relevant_set and rec.posting_id not in extractions_by_id:
                extractions_by_id[rec.posting_id] = rec
                failed_ids.discard(rec.posting_id)

    analyzed_count = len(extractions_by_id)
    failed_analysis_count = len(failed_ids)
    relevant_count = len(relevant_postings)

    # Skills: count each canonical skill at most once per posting, grounded in text.
    skill_to_ids: dict[str, list[str]] = defaultdict(list)
    posting_by_id = {p.canonical_id: p for p in relevant_postings}
    for pid, ext in extractions_by_id.items():
        posting = posting_by_id[pid]
        seen_for_posting: set[str] = set()
        for sk_ev in ext.skills:
            if not is_evidence_grounded(sk_ev, posting):
                continue
            canon = canonicalize_skill(sk_ev.skill)
            if canon and canon not in seen_for_posting:
                seen_for_posting.add(canon)
                skill_to_ids[canon].append(pid)

    skills_stats: list[SkillStat] = []
    for skill_name, pids in sorted(skill_to_ids.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        share = round(len(pids) / analyzed_count, 4) if analyzed_count > 0 else 0.0
        cov = round(len(pids) / relevant_count, 4) if relevant_count > 0 else 0.0
        skills_stats.append(
            SkillStat(
                skill=skill_name,
                count=len(pids),
                analyzed_denominator=analyzed_count,
                relevant_denominator=relevant_count,
                share_of_analyzed=share,
                confidence=compute_confidence(len(pids), cov),
                evidence_ids=pids,
            )
        )

    # Employers & recency.
    employer_ids: dict[str, list[str]] = defaultdict(list)
    ref_dt = _parse_iso_dt(started_at)
    cutoff_14d = (ref_dt - timedelta(days=14)) if ref_dt else None
    known_dates = 0
    recent_14d = 0

    for p in relevant_postings:
        if p.employer:
            emp_name = " ".join(p.employer.split())
            employer_ids[emp_name].append(p.canonical_id)
        dt = _parse_iso_dt(p.created_at)
        if dt is not None:
            known_dates += 1
            if cutoff_14d is not None and dt >= cutoff_14d:
                recent_14d += 1

    top_employers = [
        EmployerStat(employer=emp, count=len(pids), evidence_ids=pids)
        for emp, pids in sorted(employer_ids.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:10]
    ]

    compensation = compute_compensation_stats(
        relevant_postings,
        extractions_by_id,
        request.currency,
        compute_confidence,
    )

    raw_fetched = sum(int(h.get("results_count", 0)) for h in search_history)
    collection_status = _determine_collection_status(
        search_history,
        relevant_count,
        failed_analysis_count,
        sufficiency_threshold=sufficiency_threshold,
    )
    demand_coverage = (analyzed_count / relevant_count) if relevant_count > 0 else 0.0
    # Never label whole-market demand High.
    demand_conf = compute_confidence(
        relevant_count,
        demand_coverage,
        cap_medium=True,
    )
    outlook = _compute_outlook(
        relevant_count=relevant_count,
        distinct_employers=len(employer_ids),
        recent_14d_count=recent_14d,
        known_dates_count=known_dates,
        collection_status=collection_status,
    )

    scope_parts = [p for p in (request.role, request.city, request.region, request.country) if p]
    scope = ", ".join(scope_parts) or "Unspecified scope"

    return MarketMetrics(
        raw_fetched_count=raw_fetched,
        deduped_count=len(postings_map),
        relevant_count=relevant_count,
        analyzed_count=analyzed_count,
        failed_analysis_count=failed_analysis_count,
        recent_14d_count=recent_14d,
        known_dates_count=known_dates,
        distinct_employers_count=len(employer_ids),
        top_employers=top_employers,
        skills=skills_stats,
        compensation=compensation,
        demand_confidence=demand_conf,
        outlook=outlook,
        evidence_ids=[p.canonical_id for p in relevant_postings],
        scope=scope,
        collection_status=collection_status,
    )
