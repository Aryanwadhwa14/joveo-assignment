"""Phase 3 unit and integration tests: batching (201+), skills, salary, and metrics."""

from __future__ import annotations

from talentscout.config import Settings
from talentscout.nodes.analyze import (
    aggregate_node,
    make_analyze_batches_node,
    make_prepare_batches_node,
    split_into_batches,
)
from talentscout.schemas import (
    BatchResult,
    HiringRequest,
    MarketMetrics,
    PayExtraction,
    Posting,
    PostingExtraction,
    SkillEvidence,
)
from talentscout.services.metrics import compute_confidence, compute_market_metrics
from talentscout.services.salary import inclusive_quantile, normalize_posting_salary
from talentscout.services.skills import canonicalize_skill
from talentscout.state import create_initial_state


def _synthetic_posting(
    idx: int,
    *,
    employer: str = "SynthCo",
    created_at: str = "2026-12-10T00:00:00Z",
    description: str = "Looking for SQL, Postgres, JS, and Java experience.",
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_period: str | None = None,
    salary_currency: str | None = None,
    salary_is_predicted: bool = False,
) -> Posting:
    return Posting(
        canonical_id=f"synth:{idx}",
        provider_id=str(idx),
        title="Data Analyst",
        employer=employer,
        location="Bangalore, India",
        created_at=created_at,
        description_excerpt=description,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_period=salary_period,
        salary_currency=salary_currency,
        salary_is_predicted=salary_is_predicted,
        fetched_at="2026-12-13T00:00:00Z",
    )


class FakeBatchModel:
    """Fake model for 201+ batch extraction and partial failure testing."""

    def __init__(self, *, fail_batch_index: int | None = None) -> None:
        self.fail_batch_index = fail_batch_index
        self.calls: list[list[str]] = []

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        batch_idx = len(self.calls)
        self.calls.append([p.canonical_id for p in postings])
        if self.fail_batch_index is not None and batch_idx == self.fail_batch_index:
            raise RuntimeError("Simulated batch timeout")

        out: list[PostingExtraction] = []
        for i, p in enumerate(postings):
            skills = [
                SkillEvidence(skill="Postgres", evidence_span="Postgres"),
                SkillEvidence(skill="PostgreSQL", evidence_span="Postgres"),
                SkillEvidence(skill="JS", evidence_span="JS"),
                SkillEvidence(skill="Java", evidence_span="Java"),
                SkillEvidence(skill="Rust", evidence_span="Rust"),  # Ungrounded -> rejected
            ]
            out.append(PostingExtraction(posting_id=p.canonical_id, skills=skills))
            if i == 0:
                # Duplicate ID + hallucinated ID must both be rejected.
                out.append(PostingExtraction(posting_id=p.canonical_id, skills=skills))
                out.append(PostingExtraction(posting_id="hallucinated:999", skills=skills))
        return out


def test_skill_aliases_and_java_js_separation() -> None:
    assert canonicalize_skill("postgres") == "PostgreSQL"
    assert canonicalize_skill("PostgreSQL") == "PostgreSQL"
    assert canonicalize_skill("js") == "JavaScript"
    assert canonicalize_skill("java") == "Java"
    assert canonicalize_skill("MS Excel") == "Excel"
    assert canonicalize_skill("powerbi") == "Power BI"


def test_salary_normalization_units_and_exclusions() -> None:
    p_ann = _synthetic_posting(
        1, salary_min=100000, salary_max=140000, salary_period="annual", salary_currency="USD"
    )
    assert normalize_posting_salary(p_ann, None, "USD") == (True, 120000.0, None, None)

    p_mon = _synthetic_posting(2)
    ext_mon = PostingExtraction(
        posting_id="synth:2",
        pay=PayExtraction(min_amount=5000, max_amount=5000, currency="USD", period="monthly"),
    )
    disclosed, ann, note, excl = normalize_posting_salary(p_mon, ext_mon, "USD")
    assert (disclosed, ann, excl) == (True, 60000.0, None)
    assert note and "monthly" in note

    p_wk = _synthetic_posting(3)
    ext_wk = PostingExtraction(
        posting_id="synth:3",
        pay=PayExtraction(min_amount=1000, max_amount=1000, currency="USD", period="weekly"),
    )
    assert normalize_posting_salary(p_wk, ext_wk, "USD")[1] == 52000.0

    p_hr_ft = _synthetic_posting(4)
    ext_hr_ft = PostingExtraction(
        posting_id="synth:4",
        pay=PayExtraction(
            min_amount=50, max_amount=50, currency="USD", period="hourly", is_full_time=True
        ),
    )
    assert normalize_posting_salary(p_hr_ft, ext_hr_ft, "USD")[1] == 104000.0

    # Hourly with unknown full-time must be excluded.
    ext_hr_unk = PostingExtraction(
        posting_id="synth:4",
        pay=PayExtraction(
            min_amount=50, max_amount=50, currency="USD", period="hourly", is_full_time=None
        ),
    )
    assert normalize_posting_salary(p_hr_ft, ext_hr_unk, "USD") == (
        True,
        None,
        None,
        "hourly_full_time_unknown",
    )

    # Predicted salary excluded.
    p_pred = _synthetic_posting(
        5, salary_min=90000, salary_max=110000, salary_period="annual", salary_is_predicted=True
    )
    assert normalize_posting_salary(p_pred, None, "USD") == (
        False,
        None,
        None,
        "predicted_salary_excluded",
    )

    # Mixed currency without FX excluded.
    p_eur = _synthetic_posting(
        6, salary_min=60000, salary_max=80000, salary_period="annual", salary_currency="EUR"
    )
    assert normalize_posting_salary(p_eur, None, "USD") == (
        True,
        None,
        None,
        "mixed_currency_no_fx",
    )


def test_inclusive_quantiles_exact() -> None:
    vals = [40000.0, 60000.0, 80000.0, 100000.0]
    assert inclusive_quantile(vals, 0.25) == 55000.0
    assert inclusive_quantile(vals, 0.50) == 70000.0
    assert inclusive_quantile(vals, 0.75) == 85000.0
    assert inclusive_quantile([75000.0], 0.25) == 75000.0


def test_201_postings_split_and_analyzed_across_multiple_batches() -> None:
    postings = {
        f"synth:{i}": _synthetic_posting(
            i,
            employer=f"Employer-{i % 25}",
            salary_min=800000 if i % 2 == 0 else None,
            salary_max=1200000 if i % 2 == 0 else None,
            salary_period="annual" if i % 2 == 0 else None,
            salary_currency="INR" if i % 2 == 0 else None,
        ).model_dump(mode="json")
        for i in range(201)
    }
    state = create_initial_state(
        "Data Analyst, Bangalore",
        run_id="batch-201",
        structured_overrides={"role": "Data Analyst", "city": "Bangalore", "currency": "INR"},
        started_at="2026-12-13T00:00:00Z",
    )
    state["postings"] = postings
    state["relevant_ids"] = list(postings.keys())
    state["search_history"] = [
        {
            "query": "Data Analyst",
            "where": "Bangalore",
            "country_code": "in",
            "page": 1,
            "max_days_old": 30,
            "timestamp": "2026-12-13T00:00:00Z",
            "results_count": 201,
            "provider_count": 250,
            "status": "ok",
            "http_attempts": 1,
        }
    ]

    settings = Settings(batch_size=40)
    prep = make_prepare_batches_node(settings)
    state.update(prep(state))
    assert len(state["planned_batches"]) >= 6

    model = FakeBatchModel()
    analyze = make_analyze_batches_node(model)
    state.update(analyze(state))
    assert len(model.calls) >= 6

    state.update(aggregate_node(state))
    metrics = MarketMetrics.model_validate(state["aggregate"])

    assert metrics.relevant_count == 201
    assert metrics.analyzed_count == 201
    assert metrics.failed_analysis_count == 0
    # Postgres + PostgreSQL merged and counted once per posting; Rust rejected as ungrounded.
    skill_map = {s.skill: s for s in metrics.skills}
    assert skill_map["PostgreSQL"].count == 201
    assert skill_map["JavaScript"].count == 201
    assert skill_map["Java"].count == 201
    assert "Rust" not in skill_map
    assert metrics.outlook.label == "Hard to fill"
    assert metrics.demand_confidence == "Medium"
    assert metrics.compensation.usable_count == 101
    assert metrics.compensation.median == 1000000.0


def test_partial_batch_failure_does_not_inflate_coverage() -> None:
    postings = {f"synth:{i}": _synthetic_posting(i).model_dump(mode="json") for i in range(6)}
    batches = split_into_batches(
        [Posting.model_validate(v) for v in postings.values()], max_postings=3
    )
    assert len(batches) == 2

    state = create_initial_state(
        "Data Analyst, Bangalore",
        run_id="partial-1",
        structured_overrides={"role": "Data Analyst", "city": "Bangalore", "currency": "INR"},
        started_at="2026-12-13T00:00:00Z",
    )
    state["postings"] = postings
    state["relevant_ids"] = list(postings.keys())
    state["planned_batches"] = [[p.canonical_id for p in b] for b in batches]

    model = FakeBatchModel(fail_batch_index=1)
    state.update(make_analyze_batches_node(model)(state))
    assert BatchResult.model_validate(state["batch_results"][1]).status == "failed"
    assert any(w["code"] == "batch_extraction_failed" for w in state["warnings"])

    metrics = compute_market_metrics(
        postings_map=state["postings"],
        relevant_ids=state["relevant_ids"],
        batch_results_raw=state["batch_results"],
        search_history=[
            {
                "query": "Data Analyst",
                "where": "Bangalore",
                "country_code": "in",
                "page": 1,
                "max_days_old": 30,
                "timestamp": "2026-12-13T00:00:00Z",
                "results_count": 6,
                "status": "ok",
            }
        ],
        request_raw=state["request"],
        started_at=state["started_at"],
    )
    assert metrics.relevant_count == 6
    assert metrics.analyzed_count == 3
    assert metrics.failed_analysis_count == 3
    assert metrics.collection_status == "partial"
    assert metrics.compensation.q1 is None
    assert metrics.compensation.median is None
    assert compute_confidence(50, 0.70) == "High"
    assert compute_confidence(15, 0.30) == "Medium"
    assert compute_confidence(14, 0.90) == "Low"
