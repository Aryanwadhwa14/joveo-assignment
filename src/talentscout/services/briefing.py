"""MarketBrief validation against canonical MarketMetrics and deterministic fallback."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from talentscout.schemas import (
    BriefInsight,
    BriefRecommendations,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    Posting,
    RunNotes,
    SalaryBand,
    SourceRecord,
)


def validate_brief_against_metrics(
    candidate: MarketBrief,
    metrics: MarketMetrics,
) -> list[str]:
    """Verify MarketBrief does not contradict canonical MarketMetrics or invent IDs."""
    errors: list[str] = []
    valid_ids = set(metrics.evidence_ids)

    if candidate.outlook.label != metrics.outlook.label:
        errors.append(
            f"Outlook label '{candidate.outlook.label}' does not match "
            f"canonical '{metrics.outlook.label}'."
        )

    expected_by_key: dict[str, tuple[int, str]] = {
        "demand": (metrics.relevant_count, metrics.demand_confidence),
        "compensation": (metrics.compensation.usable_count, metrics.compensation.confidence),
        "skills": (
            metrics.analyzed_count,
            metrics.skills[0].confidence if metrics.skills else "Low",
        ),
    }

    for idx, insight in enumerate(candidate.insights):
        unknown = [eid for eid in insight.evidence_ids if eid not in valid_ids]
        if unknown:
            errors.append(
                f"Insight[{idx}] ({insight.metric_key}) cites unknown evidence IDs: {unknown[:3]}"
            )
        if insight.evidence_count < 0:
            errors.append(f"Insight[{idx}] has negative evidence_count.")
        if insight.evidence_count > 0 and not insight.evidence_ids:
            errors.append(
                f"Insight[{idx}] ({insight.metric_key}) has "
                f"evidence_count={insight.evidence_count} but no supporting evidence_ids."
            )
        if insight.metric_key in expected_by_key:
            exp_count, exp_conf = expected_by_key[insight.metric_key]
            if insight.evidence_count != exp_count:
                errors.append(
                    f"Insight[{idx}] ({insight.metric_key}) evidence_count "
                    f"({insight.evidence_count}) != canonical ({exp_count})."
                )
            if insight.confidence != exp_conf:
                errors.append(
                    f"Insight[{idx}] ({insight.metric_key}) confidence "
                    f"('{insight.confidence}') != canonical ('{exp_conf}')."
                )

    comp = metrics.compensation
    band = candidate.recommendations.salary_band
    if comp.usable_count == 0 and band is not None:
        errors.append("salary_band must be null when usable_count == 0.")
    if comp.usable_count > 0:
        if band is None:
            errors.append("salary_band must not be null when usable_count > 0.")
        else:
            if comp.q1 is not None and abs(band.q1 - comp.q1) > 1.0:
                errors.append(f"salary_band.q1 ({band.q1}) does not match metrics ({comp.q1}).")
            if comp.median is not None and abs(band.median - comp.median) > 1.0:
                errors.append(
                    f"salary_band.median ({band.median}) does not match metrics ({comp.median})."
                )
            if comp.q3 is not None and abs(band.q3 - comp.q3) > 1.0:
                errors.append(f"salary_band.q3 ({band.q3}) does not match metrics ({comp.q3}).")
            if comp.currency and band.currency.upper() != comp.currency.upper():
                errors.append(
                    f"salary_band.currency ('{band.currency}') != canonical ('{comp.currency}')."
                )
            if band.period != "annual":
                errors.append(f"salary_band.period ('{band.period}') must be 'annual'.")

    canonical_skills = {s.skill for s in metrics.skills}
    for skill in candidate.recommendations.top_skills:
        if skill not in canonical_skills:
            errors.append(f"Recommended skill '{skill}' is not in canonical extracted skills.")

    return errors


def _build_run_notes(metrics: MarketMetrics, state: Mapping[str, Any]) -> RunNotes:
    qa = [
        {
            "round": t.get("round"),
            "questions": [q.get("prompt") for q in t.get("questions", [])],
            "answers": t.get("answers", {}),
        }
        for t in state.get("clarification_history", [])
    ]
    limitations = [
        (
            "Observed demand reflects unique relevant job ads in the fetched sample, "
            "not total market vacancies."
        ),
        "Job postings cannot measure candidate supply or actual time-to-hire.",
    ]
    if metrics.failed_analysis_count > 0:
        limitations.append(
            f"{metrics.failed_analysis_count} relevant posting(s) failed batch extraction."
        )
    if metrics.compensation.usable_count == 0:
        limitations.append("No usable employer-disclosed annual pay observations in sample.")

    return RunNotes(
        questions_answers=qa,
        counts={
            "raw_fetched": metrics.raw_fetched_count,
            "deduped": metrics.deduped_count,
            "relevant": metrics.relevant_count,
            "analyzed": metrics.analyzed_count,
            "failed_analysis": metrics.failed_analysis_count,
            "disclosed_pay": metrics.compensation.disclosed_count,
            "usable_pay": metrics.compensation.usable_count,
        },
        dates={
            "started_at": state.get("started_at"),
            "known_dates": metrics.known_dates_count,
            "recent_14d": metrics.recent_14d_count,
        },
        top_employers=[{"employer": e.employer, "count": e.count} for e in metrics.top_employers],
        skill_frequencies=[
            {
                "skill": s.skill,
                "count": s.count,
                "analyzed_denominator": s.analyzed_denominator,
                "relevant_denominator": s.relevant_denominator,
                "share_of_analyzed": s.share_of_analyzed,
                "confidence": s.confidence,
            }
            for s in metrics.skills
        ],
        compensation_summary={
            "currency": metrics.compensation.currency,
            "disclosed_count": metrics.compensation.disclosed_count,
            "usable_count": metrics.compensation.usable_count,
            "disclosure_coverage": metrics.compensation.disclosure_coverage,
            "q1": metrics.compensation.q1,
            "median": metrics.compensation.median,
            "q3": metrics.compensation.q3,
        },
        searches=list(state.get("search_history", [])),
        assumptions=list(state.get("assumptions", [])),
        warnings=list(state.get("warnings", [])),
        limitations=limitations,
    )


def _build_source_index(
    postings_map: Mapping[str, dict[str, Any]],
    relevant_ids: list[str],
) -> list[SourceRecord]:
    records: list[SourceRecord] = []
    for pid in relevant_ids:
        raw = postings_map.get(pid)
        if not raw:
            continue
        p = Posting.model_validate(raw)
        records.append(
            SourceRecord(
                canonical_id=p.canonical_id,
                title=p.title,
                employer=p.employer,
                location=p.location,
                source_url=p.source_url,
                created_at=p.created_at,
                fetched_at=p.fetched_at,
            )
        )
    return records


def align_brief_with_state(
    candidate: MarketBrief,
    metrics: MarketMetrics,
    state: Mapping[str, Any],
) -> MarketBrief:
    """Attach canonical run_notes, source_index, and outlook from verified state."""
    return candidate.model_copy(
        update={
            "scope": metrics.scope,
            "generated_at": datetime.now(UTC).isoformat(),
            "outlook": metrics.outlook,
            "run_notes": _build_run_notes(metrics, state),
            "source_index": _build_source_index(
                state.get("postings", {}),
                list(state.get("relevant_ids", [])),
            ),
            "attribution": "Job listings sourced via Adzuna API.",
        }
    )


def build_degraded_brief(
    metrics: MarketMetrics,
    request: HiringRequest,
    state: Mapping[str, Any],
    *,
    is_degraded: bool = True,
) -> MarketBrief:
    """Build a deterministic Pydantic MarketBrief directly from canonical MarketMetrics."""
    comp = metrics.compensation
    top_skill_names = [s.skill for s in metrics.skills[:5]]

    if (
        comp.usable_count > 0
        and comp.q1 is not None
        and comp.median is not None
        and comp.q3 is not None
    ):
        pay_finding = (
            f"Usable annual pay observed in {comp.usable_count}/{metrics.relevant_count} "
            f"relevant postings ({comp.currency}): Q1 {comp.q1:,.0f}, median {comp.median:,.0f}, "
            f"Q3 {comp.q3:,.0f}."
        )
        salary_band = SalaryBand(
            q1=comp.q1,
            median=comp.median,
            q3=comp.q3,
            currency=comp.currency or request.currency or "USD",
            period="annual",
        )
    else:
        pay_finding = (
            f"Usable employer-disclosed annual pay is unavailable in this sample "
            f"({comp.disclosed_count} disclosed, {comp.usable_count} usable of "
            f"{metrics.relevant_count} relevant postings)."
        )
        salary_band = None

    skills_finding = (
        f"Top requested skills across {metrics.analyzed_count} analyzed postings: "
        + ", ".join(f"{s.skill} ({s.count}/{s.analyzed_denominator})" for s in metrics.skills[:5])
        if metrics.skills
        else f"No grounded skills extracted across {metrics.analyzed_count} analyzed postings."
    )

    summary = (
        f"Observed {metrics.relevant_count} relevant postings for {metrics.scope} "
        f"(collection status: {metrics.collection_status}). "
        f"Hiring outlook is {metrics.outlook.label} ({metrics.outlook.confidence} confidence); "
        "findings reflect sampled job advertisements only."
    )

    insights = [
        BriefInsight(
            metric_key="demand",
            finding=(
                f"Observed {metrics.relevant_count} unique relevant postings across "
                f"{metrics.distinct_employers_count} distinct employers."
            ),
            confidence=metrics.demand_confidence,
            evidence_count=metrics.relevant_count,
            evidence_ids=metrics.evidence_ids[:25],
            caveat="Sampled postings only; does not measure total market demand.",
        ),
        BriefInsight(
            metric_key="compensation",
            finding=pay_finding,
            confidence=comp.confidence,
            evidence_count=comp.usable_count,
            evidence_ids=comp.evidence_ids[:25],
            caveat="Excludes predicted salaries and unverified currency/period entries.",
        ),
        BriefInsight(
            metric_key="skills",
            finding=skills_finding,
            confidence=metrics.skills[0].confidence if metrics.skills else "Low",
            evidence_count=metrics.analyzed_count,
            evidence_ids=(metrics.skills[0].evidence_ids[:25] if metrics.skills else []),
            caveat=f"Denominator is {metrics.analyzed_count} analyzed postings.",
        ),
    ]

    recommendations = BriefRecommendations(
        title=request.role or metrics.scope,
        salary_band=salary_band,
        currency=comp.currency or request.currency,
        period="annual",
        top_skills=top_skill_names,
        rationale=(
            "Recommendations are anchored strictly to observed postings and disclosed pay bands."
        ),
    )

    return MarketBrief(
        scope=metrics.scope,
        generated_at=datetime.now(UTC).isoformat(),
        summary=summary,
        insights=insights,
        recommendations=recommendations,
        outlook=metrics.outlook,
        run_notes=_build_run_notes(metrics, state),
        source_index=_build_source_index(
            state.get("postings", {}),
            list(state.get("relevant_ids", [])),
        ),
        is_degraded=is_degraded,
        attribution="Job listings sourced via Adzuna API.",
    )
