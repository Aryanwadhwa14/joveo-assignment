# TalentScout AI — Engineering Memory

## Current Phase
- **Phase:** Phase 4 — Brief, Exports, and Robustness (Complete, awaiting review before Phase 5)
- **Date:** 2026-12-13

## Phase 4 Completed Tasks & Files Changed
- `src/talentscout/schemas.py`: Added `BriefInsight`, `SalaryBand`, `BriefRecommendations`, `RunNotes`, `SourceRecord`, and `MarketBrief`.
- `src/talentscout/prompts/__init__.py`, `src/talentscout/models.py`: Added `GENERATE_BRIEF_PROMPT_V1` and `generate_brief` (`with_structured_output(MarketBrief)` with optional `validation_errors` for repair).
- `src/talentscout/services/briefing.py`: Added `validate_brief_against_metrics` (checks outlook enum, valid evidence IDs, and salary band parity), `align_brief_with_state` (attaches canonical `run_notes` & `source_index`), and `build_degraded_brief` (deterministic fallback).
- `src/talentscout/renderers/markdown.py`: Deterministic `render_brief_markdown(MarketBrief)` with full JSON parity (null salary rendered as `Unavailable`).
- `src/talentscout/nodes/brief.py`, `src/talentscout/graph.py`: Added `make_generate_brief_node` (up to 2 repair retries then degraded fallback) and `validate_evidence_and_export_node` (`complete` / `partial` / `failed` semantics).
- `src/talentscout/cli.py`: Added `save_run_artifacts` and `--output-dir` (`brief.json`, `brief.md`, `questions.json`, `run_metadata.json`).
- `tests/test_phase4_brief.py`: Verified validation repair retry, degraded fallback, null pay rendering, `failed` status, JSON/Markdown parity, and artifact saving.

## Verification Results (Phase 4)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `19 passed, 1 skipped` (all Phase 1–4 tests).
- Live end-to-end graph run (`Data Analyst, Bangalore`, `gemini-3.5-flash-lite` + live Adzuna): `STATUS: complete`, `RELEVANT: 20`, `POSTINGS: 20`, `BRIEF_DEGRADED: False`, `OUTLOOK: Competitive`, `TOP_SKILLS: ['SQL', 'Power BI', 'Data Analytics', 'Python', 'Databricks']`.

## Phase 3 Completed Tasks & Files Changed
- `src/talentscout/schemas.py`: Added `SkillEvidence`, `PayExtraction`, `PostingExtraction`, `BatchExtractionOutput`, `BatchResult`, `SkillStat`, `EmployerStat`, `CompensationStats`, `OutlookSummary`, and `MarketMetrics`.
- `src/talentscout/prompts/__init__.py`, `src/talentscout/models.py`: Added `EXTRACT_BATCH_PROMPT_V1` and `extract_batch` to `ScoutModelProtocol` and `GeminiScoutModel`.
- `src/talentscout/services/skills.py`: Explicit `SKILL_ALIASES` map (merging `Postgres`/`PostgreSQL`, `JS`/`JavaScript`, `MS Excel`/`Excel`, etc., keeping `Java` and `JavaScript` distinct) and `is_evidence_grounded` text-span verification.
- `src/talentscout/services/salary.py`: `normalize_posting_salary` (annual/monthly/weekly/hourly-FT, excluding predicted pay, unknown hourly FT, ambiguous period, and mixed currency without FX) and `inclusive_quantile` (Q1/median/Q3) + `compute_compensation_stats`.
- `src/talentscout/services/metrics.py`: Deterministic `compute_market_metrics`, `compute_confidence` (PRD thresholds, demand capped at Medium), and `Hard to fill` / `Competitive` outlook policy.
- `src/talentscout/nodes/analyze.py`, `src/talentscout/state.py`, `src/talentscout/graph.py`: Added `prepare_batches_node` (count <=40 & char budget <=24k), `analyze_batches_node` (per-ID merge, hallucinated/duplicate ID rejection, partial/failed visibility), and `aggregate_node`.
- `tests/test_phase3_analytics.py`: Verified 201+ postings split across >=6 batches, alias merging, single-count-per-posting, unit normalizations, exclusions, exact inclusive quantiles, and partial batch failure coverage isolation.

## Verification Results (Phase 3)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `16 passed, 1 skipped in 3.73s` (11 prior + 5 new Phase 3 tests).

## Phase 2 Completed Tasks & Files Changed
- `.env.example`, `src/talentscout/config.py`: Updated default `LLM_MODEL` to `gemini-3.5-flash-lite` (verified `gemini-2.5-flash` returned `404 NOT_FOUND` on current API key; `gemini-4-hydrogen` also verified working at higher latency). Used `find_dotenv(usecwd=True)` in `config.py`.
- `src/talentscout/schemas.py`: Added `SearchArgs`, `Posting`, `SearchAttempt`, `RelevanceDecision`, `RelevanceBatchOutput`, `ToolResult`.
- `src/talentscout/models.py`: Added `decide_search_call` (`bind_tools`) and `classify_relevance` (`with_structured_output`) to `ScoutModelProtocol` and `GeminiScoutModel`.
- `src/talentscout/tools/adzuna.py`: Implemented `AdzunaClient` with fixed Adzuna host, secret redaction, HTML stripping/capping, HTTP(S) `source_url` sanitization, bounded retries (max 2 on timeout/5xx/429 with `Retry-After`, 0 on 401/403 or malformed JSON), and `make_search_jobs_tool`.
- `src/talentscout/services/dedupe.py`: Deterministic deduplication (`provider_id` -> canonical URL -> normalized title+employer+location+desc fingerprint) preserving `query_provenance`.
- `src/talentscout/services/relevance.py`: Deterministic city/work-mode scope checks + cached LLM relevance classification.
- `src/talentscout/nodes/gather.py`, `src/talentscout/graph.py`: Added `agent_decide_tool`, `execute_jobs_tool`, `normalize_dedupe_filter`, `broaden_search` (max 2 broadenings preserving explicit city/seniority), and two explicit conditional routing edges (`route_after_decide`, `route_after_filter`).
- `tests/test_phase2_gather.py`, `tests/test_live_smoke.py`: Mocked transport/error/dedupe/relevance/broadening/duplicate-call tests + opt-in live Adzuna smoke test.

## Verification Results (Phase 2)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `11 passed, 1 skipped in 3.47s`.
- `RUN_LIVE_SMOKE=1 pytest tests/test_live_smoke.py -v`: `1 passed in 2.24s` (live Adzuna search for `Data Analyst`, `Bangalore`, `in` returned `200 OK`).
- Live Gemini smoke (`gemini-3.5-flash-lite` & `gemini-4-hydrogen`): both passed `with_structured_output` and `bind_tools`.

## Phase 1 Summary (Retained)
- Commit `3ffb776`: HITL `StateGraph` + `InMemorySaver` + `interrupt()`/`Command(resume=...)` + CLI skeleton; Deslop score `0` across 13 Python files.

## Unresolved Blockers
1. **Chrome DevTools (`DevToolsActivePort`):** Needed in Phase 5 for live `getComputedStyle` & desktop/mobile screenshot verification.

## Next Tasks
- Await user review of Phase 4.
- Begin **Phase 5 — Minimal polished web UI** (thin FastAPI adapter `src/talentscout/api.py`, Next.js App Router + TypeScript `/scout` workspace and `/` landing page with Adapty-derived `tokens.css`, CSS Modules, custom SVGs, and browser/visual verification).
