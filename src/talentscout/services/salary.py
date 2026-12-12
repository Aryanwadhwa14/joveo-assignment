"""Compensation normalization, exclusion rules, and inclusive quantiles."""

from __future__ import annotations

import math
from collections import Counter
from typing import Literal

from talentscout.schemas import CompensationStats, Posting, PostingExtraction

_PERIOD_MULTIPLIERS: dict[str, float] = {
    "annual": 1.0,
    "monthly": 12.0,
    "weekly": 52.0,
    "hourly": 2080.0,
}


def inclusive_quantile(sorted_vals: list[float], q: float) -> float:
    """Compute inclusive linear-interpolated quantile for q in [0, 1]."""
    if not sorted_vals:
        raise ValueError("Cannot compute quantile of empty sequence.")
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    val = sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])
    return round(val, 2)


def normalize_posting_salary(
    posting: Posting,
    extraction: PostingExtraction | None,
    target_currency: str | None,
) -> tuple[bool, float | None, str | None, str | None]:
    """Return (disclosed, annual_amount, assumption_note, exclusion_reason)."""
    if posting.salary_is_predicted:
        return False, None, None, "predicted_salary_excluded"

    # Prefer provider structured salary fields when present.
    s_min = posting.salary_min
    s_max = posting.salary_max
    currency = posting.salary_currency or target_currency
    period: str = posting.salary_period or "unknown"
    is_ft: bool | None = True if posting.salary_period == "annual" else None

    if s_min is None and s_max is None and extraction and extraction.pay:
        pay = extraction.pay
        s_min = pay.min_amount
        s_max = pay.max_amount
        currency = pay.currency or currency
        period = pay.period
        is_ft = pay.is_full_time

    if s_min is None and s_max is None:
        return False, None, None, None

    # Validate nonnegative, plausible positive, and min <= max.
    if (s_min is not None and s_min < 0) or (s_max is not None and s_max < 0):
        return True, None, None, "negative_salary_excluded"
    if s_min is not None and s_max is not None and s_min > s_max:
        return True, None, None, "invalid_range_min_gt_max"

    if s_min is not None and s_max is not None:
        point = (s_min + s_max) / 2.0
    else:
        point = s_min if s_min is not None else s_max

    if point is None or point <= 0:
        return True, None, None, "non_positive_salary"

    if target_currency and currency and currency.upper() != target_currency.upper():
        return True, None, None, "mixed_currency_no_fx"

    if period == "unknown" or period not in _PERIOD_MULTIPLIERS:
        return True, None, None, "ambiguous_period"

    if period == "hourly" and is_ft is not True:
        return True, None, None, "hourly_full_time_unknown"

    annual = point * _PERIOD_MULTIPLIERS[period]
    note = None
    if period != "annual":
        note = f"Normalized {period} pay to annual (x{int(_PERIOD_MULTIPLIERS[period])})."
    return True, round(annual, 2), note, None


def compute_compensation_stats(
    relevant_postings: list[Posting],
    extractions_by_id: dict[str, PostingExtraction],
    target_currency: str | None,
    confidence_fn: callable,  # type: ignore[valid-type]
) -> CompensationStats:
    """Compute compensation coverage, usable observations, and Q1/median/Q3."""
    disclosed_count = 0
    usable_values: list[float] = []
    evidence_ids: list[str] = []
    assumptions: list[str] = []
    excluded: Counter[str] = Counter()

    for posting in relevant_postings:
        disclosed, annual, note, excl = normalize_posting_salary(
            posting,
            extractions_by_id.get(posting.canonical_id),
            target_currency,
        )
        if disclosed:
            disclosed_count += 1
        if excl:
            excluded[excl] += 1
        if annual is not None:
            usable_values.append(annual)
            evidence_ids.append(posting.canonical_id)
            if note and note not in assumptions:
                assumptions.append(note)

    total_relevant = len(relevant_postings)
    coverage = round(disclosed_count / total_relevant, 4) if total_relevant > 0 else 0.0
    usable_coverage = round(len(usable_values) / total_relevant, 4) if total_relevant > 0 else 0.0

    q1 = median = q3 = None
    if usable_values:
        sorted_vals = sorted(usable_values)
        q1 = inclusive_quantile(sorted_vals, 0.25)
        median = inclusive_quantile(sorted_vals, 0.50)
        q3 = inclusive_quantile(sorted_vals, 0.75)

    conf: Literal["High", "Medium", "Low"] = confidence_fn(len(usable_values), usable_coverage)
    return CompensationStats(
        currency=target_currency if usable_values or disclosed_count else None,
        disclosed_count=disclosed_count,
        usable_count=len(usable_values),
        disclosure_coverage=coverage,
        q1=q1,
        median=median,
        q3=q3,
        confidence=conf,
        evidence_ids=evidence_ids,
        assumptions=assumptions,
        excluded_reasons=dict(excluded),
    )
