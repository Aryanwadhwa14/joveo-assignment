"""Batch splitting, LangGraph Send parallel extraction, and deterministic aggregation."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from langgraph.types import Send

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.schemas import BatchResult, HiringRequest, Posting, PostingExtraction, RunWarning
from talentscout.services.metrics import compute_market_metrics
from talentscout.state import BatchWorkerState, TalentScoutState

_DEFAULT_MAX_BATCH_CHARS = 24_000


def split_into_batches(
    postings: list[Posting],
    *,
    max_postings: int = 40,
    max_chars: int = _DEFAULT_MAX_BATCH_CHARS,
) -> list[list[Posting]]:
    """Split postings into bounded batches respecting both count and character budget."""
    if not postings:
        return []
    batches: list[list[Posting]] = []
    current: list[Posting] = []
    current_chars = 0

    for posting in postings:
        cost = len(posting.title) + len(posting.description_excerpt) + 120
        exceeds_count = len(current) >= max_postings
        exceeds_chars = current and (current_chars + cost > max_chars)
        if exceeds_count or exceeds_chars:
            batches.append(current)
            current = []
            current_chars = 0
        current.append(posting)
        current_chars += cost

    if current:
        batches.append(current)
    return batches


def make_prepare_batches_node(
    settings: Settings,
    *,
    max_chars: int = _DEFAULT_MAX_BATCH_CHARS,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Create prepare_batches node splitting relevant postings into bounded ID batches."""

    def prepare_batches_node(state: TalentScoutState) -> dict[str, Any]:
        postings_map = state.get("postings", {})
        relevant_postings = [
            Posting.model_validate(postings_map[pid])
            for pid in state.get("relevant_ids", [])
            if pid in postings_map
        ]
        batches = split_into_batches(
            relevant_postings,
            max_postings=settings.batch_size,
            max_chars=max_chars,
        )
        return {"planned_batches": [[p.canonical_id for p in b] for b in batches]}

    return prepare_batches_node


def fan_out_batches(state: TalentScoutState) -> list[Send] | str:
    """Conditional edge using LangGraph Send API to fan out planned batches."""
    planned = state.get("planned_batches", [])
    if not planned:
        return "aggregate"

    postings_map = state.get("postings", {})
    request_raw = state.get("request") or {}
    return [
        Send(
            "analyze_batch",
            BatchWorkerState(
                batch_index=idx,
                batch_ids=id_list,
                postings={pid: postings_map[pid] for pid in id_list if pid in postings_map},
                request=request_raw,
            ),
        )
        for idx, id_list in enumerate(planned)
    ]


def _extract_single_batch(
    model: ScoutModelProtocol,
    request: HiringRequest,
    batch_postings: list[Posting],
    batch_index: int,
) -> BatchResult:
    expected_ids = {p.canonical_id for p in batch_postings}
    try:
        raw_records = model.extract_batch(request, batch_postings)
    except Exception as exc:
        return BatchResult(
            batch_index=batch_index,
            input_ids=sorted(expected_ids),
            records=[],
            failed_ids=sorted(expected_ids),
            status="failed",
            error=str(exc)[:280],
        )

    accepted: list[PostingExtraction] = []
    seen_ids: set[str] = set()
    for rec in raw_records:
        if rec.posting_id in expected_ids and rec.posting_id not in seen_ids:
            accepted.append(rec)
            seen_ids.add(rec.posting_id)

    missing_ids = sorted(expected_ids - seen_ids)
    status = "ok"
    if missing_ids and accepted:
        status = "partial"
    elif missing_ids and not accepted:
        status = "failed"

    return BatchResult(
        batch_index=batch_index,
        input_ids=[p.canonical_id for p in batch_postings],
        records=accepted,
        failed_ids=missing_ids,
        status=status,  # type: ignore[arg-type]
    )


def make_analyze_batch_worker(
    model: ScoutModelProtocol,
    *,
    max_concurrency: int = 4,
) -> Callable[[BatchWorkerState], dict[str, Any]]:
    """Create bounded-concurrency LangGraph Send worker for a single batch."""
    sem = threading.Semaphore(max(1, max_concurrency))

    def analyze_batch_worker(state: BatchWorkerState) -> dict[str, Any]:
        postings_map = state.get("postings", {})
        request = HiringRequest.model_validate(state.get("request") or {})
        batch_postings = [
            Posting.model_validate(postings_map[pid])
            for pid in state.get("batch_ids", [])
            if pid in postings_map
        ]
        with sem:
            batch = _extract_single_batch(
                model,
                request,
                batch_postings,
                int(state.get("batch_index", 0)),
            )
        return {"batch_results": [batch.model_dump(mode="json")]}

    return analyze_batch_worker


def make_analyze_batches_node(
    model: ScoutModelProtocol,
) -> Callable[[TalentScoutState], dict[str, Any]]:
    """Sequential helper retained for direct unit testing of batch extraction."""

    def analyze_batches_node(state: TalentScoutState) -> dict[str, Any]:
        postings_map = state.get("postings", {})
        request = HiringRequest.model_validate(state.get("request") or {})
        planned_batches = state.get("planned_batches", [])
        warnings = list(state.get("warnings", []))
        batch_results: list[dict[str, Any]] = []

        for idx, id_list in enumerate(planned_batches):
            batch_postings = [
                Posting.model_validate(postings_map[pid]) for pid in id_list if pid in postings_map
            ]
            batch = _extract_single_batch(model, request, batch_postings, idx)
            batch_results.append(batch.model_dump(mode="json"))
            if batch.status == "failed":
                warnings.append(
                    RunWarning(
                        code="batch_extraction_failed",
                        message=(
                            f"Batch {idx} extraction failed ({len(batch.failed_ids)} postings)."
                        ),
                        stage="analyze_batch",
                    ).model_dump(mode="json")
                )
            elif batch.status == "partial":
                warnings.append(
                    RunWarning(
                        code="batch_extraction_partial",
                        message=f"Batch {idx} missed {len(batch.failed_ids)} posting(s).",
                        stage="analyze_batch",
                    ).model_dump(mode="json")
                )

        return {"batch_results": batch_results, "warnings": warnings}

    return analyze_batches_node


def aggregate_node(state: TalentScoutState) -> dict[str, Any]:
    """Sort parallel batch results by batch_index and compute canonical MarketMetrics."""
    sorted_batches = sorted(
        state.get("batch_results", []),
        key=lambda b: int(b.get("batch_index", 0)),
    )
    warnings = list(state.get("warnings", []))
    for b in sorted_batches:
        idx = int(b.get("batch_index", 0))
        status = b.get("status")
        failed_count = len(b.get("failed_ids", []))
        if status == "failed" and not any(
            w.get("code") == "batch_extraction_failed" and f"Batch {idx} " in w.get("message", "")
            for w in warnings
        ):
            warnings.append(
                RunWarning(
                    code="batch_extraction_failed",
                    message=f"Batch {idx} extraction failed ({failed_count} postings).",
                    stage="analyze_batch",
                ).model_dump(mode="json")
            )
        elif status == "partial" and not any(
            w.get("code") == "batch_extraction_partial" and f"Batch {idx} " in w.get("message", "")
            for w in warnings
        ):
            warnings.append(
                RunWarning(
                    code="batch_extraction_partial",
                    message=f"Batch {idx} missed {failed_count} posting(s).",
                    stage="analyze_batch",
                ).model_dump(mode="json")
            )

    plan_raw = state.get("search_plan") or {}
    threshold = plan_raw.get("sufficiency_threshold")
    metrics = compute_market_metrics(
        postings_map=state.get("postings", {}),
        relevant_ids=state.get("relevant_ids", []),
        batch_results_raw=sorted_batches,
        search_history=state.get("search_history", []),
        request_raw=state.get("request") or {},
        started_at=state["started_at"],
        sufficiency_threshold=int(threshold) if threshold is not None else None,
    )
    return {
        "aggregate": metrics.model_dump(mode="json"),
        "warnings": warnings,
    }
