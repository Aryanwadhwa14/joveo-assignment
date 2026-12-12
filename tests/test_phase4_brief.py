"""Phase 4 unit and integration tests: MarketBrief validation, repair, fallback, and parity."""

from __future__ import annotations

from pathlib import Path

from talentscout.cli import save_run_artifacts
from talentscout.nodes.brief import make_generate_brief_node, validate_evidence_and_export_node
from talentscout.renderers.markdown import render_brief_markdown
from talentscout.schemas import (
    BriefInsight,
    BriefRecommendations,
    CompensationStats,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    OutlookSummary,
    Posting,
    RunNotes,
    RunStatus,
    SalaryBand,
    SkillStat,
)
from talentscout.services.briefing import build_degraded_brief
from talentscout.state import create_initial_state


def _sample_metrics(*, usable_pay: int = 2, collection_status: str = "complete") -> MarketMetrics:
    comp = CompensationStats(
        currency="INR" if usable_pay else None,
        disclosed_count=usable_pay,
        usable_count=usable_pay,
        disclosure_coverage=1.0 if usable_pay else 0.0,
        q1=900000.0 if usable_pay else None,
        median=1000000.0 if usable_pay else None,
        q3=1100000.0 if usable_pay else None,
        confidence="Low",
        evidence_ids=["adzuna:1", "adzuna:2"] if usable_pay else [],
    )
    return MarketMetrics(
        raw_fetched_count=2,
        deduped_count=2,
        relevant_count=2,
        analyzed_count=2,
        failed_analysis_count=0,
        recent_14d_count=2,
        known_dates_count=2,
        distinct_employers_count=2,
        skills=[
            SkillStat(
                skill="SQL",
                count=2,
                analyzed_denominator=2,
                relevant_denominator=2,
                share_of_analyzed=1.0,
                confidence="Low",
                evidence_ids=["adzuna:1", "adzuna:2"],
            )
        ],
        compensation=comp,
        demand_confidence="Low",
        outlook=OutlookSummary(
            label="Competitive",
            reason="Sample of 2 postings; job ads alone do not measure candidate supply.",
            confidence="Low",
        ),
        evidence_ids=["adzuna:1", "adzuna:2"],
        scope="Data Analyst, Bangalore",
        collection_status=collection_status,  # type: ignore[arg-type]
    )


def _sample_state(metrics: MarketMetrics) -> dict:
    state = create_initial_state(
        "Data Analyst, Bangalore",
        run_id="brief-test-1",
        structured_overrides={"role": "Data Analyst", "city": "Bangalore", "currency": "INR"},
        started_at="2026-12-13T00:00:00Z",
    )
    state["postings"] = {
        "adzuna:1": Posting(
            canonical_id="adzuna:1",
            provider_id="1",
            title="Data Analyst",
            employer="Acme",
            location="Bangalore",
            source_url="https://www.adzuna.in/details/1",
            fetched_at="2026-12-13T00:00:00Z",
        ).model_dump(mode="json"),
        "adzuna:2": Posting(
            canonical_id="adzuna:2",
            provider_id="2",
            title="Junior Data Analyst",
            employer="Beta",
            location="Bangalore",
            source_url="https://www.adzuna.in/details/2",
            fetched_at="2026-12-13T00:00:00Z",
        ).model_dump(mode="json"),
    }
    state["relevant_ids"] = ["adzuna:1", "adzuna:2"]
    state["aggregate"] = metrics.model_dump(mode="json")
    return state


class RepairableBriefModel:
    """First emits invalid evidence_id + wrong outlook; repairs on retry."""

    def __init__(self, *, always_fail: bool = False) -> None:
        self.always_fail = always_fail
        self.calls = 0

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        self.calls += 1
        if self.always_fail or self.calls == 1:
            return MarketBrief(
                scope=metrics.scope,
                generated_at="2026-12-13T00:00:00Z",
                summary="Observed demand for Data Analyst in Bangalore across two postings.",
                insights=[
                    BriefInsight(
                        metric_key="demand",
                        finding="2 postings observed.",
                        confidence="Low",
                        evidence_count=2,
                        evidence_ids=["invented:999"],
                    )
                ],
                recommendations=BriefRecommendations(
                    title="Data Analyst",
                    salary_band=None,
                    top_skills=["SQL"],
                    rationale="Grounded in sample.",
                ),
                outlook=OutlookSummary(
                    label="Favourable",
                    reason="Wrongly inferred.",
                    confidence="Low",
                ),
                run_notes=RunNotes(),
            )

        return MarketBrief(
            scope=metrics.scope,
            generated_at="2026-12-13T00:00:00Z",
            summary="Observed 2 relevant Data Analyst postings in Bangalore; pay is included.",
            insights=[
                BriefInsight(
                    metric_key="demand",
                    finding="2 relevant postings observed.",
                    confidence="Low",
                    evidence_count=2,
                    evidence_ids=["adzuna:1", "adzuna:2"],
                )
            ],
            recommendations=BriefRecommendations(
                title="Data Analyst",
                salary_band=SalaryBand(
                    q1=900000.0,
                    median=1000000.0,
                    q3=1100000.0,
                    currency="INR",
                ),
                currency="INR",
                top_skills=["SQL"],
                rationale="Matches observed Q1-Q3 and SQL prevalence.",
            ),
            outlook=metrics.outlook,
            run_notes=RunNotes(),
        )


def test_brief_repair_on_validation_error_and_markdown_parity(tmp_path: Path) -> None:
    metrics = _sample_metrics(usable_pay=2, collection_status="complete")
    state = _sample_state(metrics)
    model = RepairableBriefModel(always_fail=False)

    res = make_generate_brief_node(model)(state)  # type: ignore[arg-type]
    state.update(res)
    state.update(validate_evidence_and_export_node(state))

    assert model.calls == 2
    assert state["status"] == RunStatus.COMPLETE.value
    brief = MarketBrief.model_validate(state["brief"])
    assert brief.is_degraded is False
    assert brief.outlook.label == "Competitive"
    assert len(brief.source_index) == 2

    md = render_brief_markdown(brief)
    assert brief.scope in md
    assert "Q1 900,000 | Median 1,000,000 | Q3 1,100,000" in md
    assert "adzuna:1" in md
    assert "https://www.adzuna.in/details/1" in md

    save_run_artifacts(state, tmp_path)
    assert (tmp_path / "brief.json").exists()
    assert (tmp_path / "brief.md").exists()
    assert (tmp_path / "questions.json").exists()
    assert (tmp_path / "run_metadata.json").exists()


def test_brief_degraded_fallback_and_null_pay_rendering() -> None:
    metrics = _sample_metrics(usable_pay=0, collection_status="partial")
    state = _sample_state(metrics)
    model = RepairableBriefModel(always_fail=True)

    res = make_generate_brief_node(model)(state)  # type: ignore[arg-type]
    state.update(res)
    state.update(validate_evidence_and_export_node(state))

    assert model.calls == 3  # Initial + 2 repair retries
    assert state["status"] == RunStatus.PARTIAL.value
    assert any(w["code"] == "brief_degraded_fallback" for w in state["warnings"])
    brief = MarketBrief.model_validate(state["brief"])
    assert brief.is_degraded is True
    assert brief.recommendations.salary_band is None

    md = render_brief_markdown(brief)
    assert "Salary Band:** Unavailable" in md


def test_failed_collection_status_sets_failed_run_status() -> None:
    metrics = _sample_metrics(usable_pay=0, collection_status="failed")
    state = _sample_state(metrics)
    brief = build_degraded_brief(
        metrics, HiringRequest(role="Data Analyst"), state, is_degraded=True
    )
    state["brief"] = brief.model_dump(mode="json")
    out = validate_evidence_and_export_node(state)
    assert out["status"] == RunStatus.FAILED.value
