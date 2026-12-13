# TalentScout AI — Engineering Memory

## Current Phase
- **Phase:** Phase 8 — Reproducibility, Deployment, and Submission Readiness (Complete)
- **Date:** 2026-12-13

## Phase 8 Completed Tasks & Files Changed
- **Task 1 (`d670ccd`):** Added `tests/__init__.py`, updated `pyproject.toml` `pythonpath = ["src", "."]`, and added Python `3.12`/`3.13` matrix to `.github/workflows/ci.yml` to fix `ModuleNotFoundError: No module named 'tests'` on Linux CI.
- **Task 2 (`9434213`):** Replaced `next/font/google` with `next/font/local` using licensed OFL `.woff2` variable fonts (`@fontsource-variable/manrope`, `@fontsource-variable/inter`, `@fontsource-variable/jetbrains-mono`) in `frontend/src/app/layout.tsx` so `next build` compiles 100% offline.
- **Task 3 (`1e047d3`):** Replaced Windows `file:///` links in `README.md` with relative GitHub links, separated local vs CI vs deployment status, documented `InMemoryStore` + `InMemorySaver` reset behavior, and explained Austin sample's `brief_degraded_fallback`.
- **Task 4 (`c15ed0d`):** Replaced build-time `rewrites()` with a runtime Next.js App Router proxy (`frontend/src/app/api/backend/[...path]/route.ts`) and ran full Playwright Chromium E2E + visual verification at `1440×900` and `390×844` (landing tabs, clarification interrupt, plan approval/edit, report, JSON/Markdown downloads, `404` expired session recovery, zero horizontal overflow).
- **Task 5:** Verified Dockerfiles and `docker-compose.yml` configuration; local Docker daemon/CLI is not installed on this Windows host (documented as blocker for local container smoke test).
- **Task 6:** Ran full `ruff`, `pytest` (`35 passed, 1 skipped`), `tsc --noEmit`, `next lint`, offline `next build`, Playwright E2E, Deslop (`score: 0`), secret scan (`[]`), and pushed to GitHub to verify Actions CI.

- **Live Deployment (2026-12-14):** Deployed FastAPI backend to `https://talentscout-qouh.onrender.com/` and Next.js frontend to `https://talentscoutai-sage.vercel.app/` (`TALENTSCOUT_API_ORIGIN` runtime proxy + `maxDuration=60`). Verified `RENDER={"status":"ok"}`, `VERCEL_PROXY={"status":"ok"}`, and full Playwright live HITL E2E (`Engineer, Texas` → 2 clarification questions → `Software Engineer, Austin` → report & Markdown export: `LIVE_DEPLOYED_E2E_PASSED`).

## Phase 7 Completed Tasks & Files Changed
- **Task 1 (`80f795f`):** Fixed insufficient-sample routing/status (`insufficient_relevant_sample` warning + `partial` status when `< sufficiency_threshold`), enforced `remaining_budget` inside `AdzunaClient` retries, validated `search_jobs` args against approved `SearchPlan`, fixed `dedupe_postings` fallback fingerprint so distinct `provider_id`s are never merged, strengthened `validate_brief_against_metrics` (counts, confidence, currency, period, canonical skills), and included top employers, recency, disclosure rate, skill frequencies, Q&A, and limitations in both JSON & Markdown (`tests/test_phase7_task1_regression.py`).
- **Task 2 (`1a10caf`):** Added second HITL `interrupt()` (`plan_approval_interrupt_node`, approve/edit/cancel) across `graph.py`, `api.py`, `cli.py`, and `ScoutWorkspace.tsx` (`tests/test_phase7_task2_plan_approval.py`).
- **Task 3 (`e214562`):** Implemented LangGraph `Send` fan-out/fan-in (`fan_out_batches`, `BatchWorkerState`, `operator.add` reducer on `batch_results`, bounded concurrency semaphore, deterministic `batch_index` sorting) tested with 201 postings (`tests/test_phase7_task3_parallel_send.py`).
- **Task 4 (`f3d83c5`):** Implemented LangGraph `InMemoryStore` user preferences (`currency`, `default_work_mode`, `preferred_location`) in isolated `("users", user_id, "preferences")` namespaces with explicit request override (`GET/PUT /preferences`, `tests/test_phase7_task4_store.py`).
- **Task 5 (`a7fbe37`):** Added per-client sliding-window rate limiter, concurrent run semaphore, `Dockerfile`, `frontend/Dockerfile`, `frontend/.env.example`, `docker-compose.yml`, and security tests (`tests/test_phase7_task5_security.py`).
- **Task 6:** Added `.github/workflows/ci.yml`, regenerated genuine live samples (`samples/clear/` `complete` 46 relevant; `samples/ambiguous/` `partial` 34 relevant), and updated `README.md`, `docs/writeup.md`, and `Memory.md`.

## Verification Results (Phase 7)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `35 passed, 1 skipped in 8.07s`.
- `RUN_LIVE_SMOKE=1 pytest tests/test_live_smoke.py -v`: `1 passed in 1.40s`.
- `npm --prefix frontend run typecheck` / `lint` / `build`: 0 errors, 0 warnings, production build succeeded (`/` 2.25 kB, `/scout` 3.82 kB).
- **Blocked:** Automated browser screenshots & browser E2E (`DevToolsActivePort` not present in Chrome profile).

## Phase 6 Completed Tasks & Files Changed
- `samples/clear/`: Genuine live run (`Data Analyst, Bangalore`, `gemini-3.5-flash-lite` + Adzuna `in`) saved `brief.json`, `brief.md`, `questions.json`, `run_metadata.json` (`status=complete`, `relevant=41`, `outlook=Competitive`).
- `samples/ambiguous/`: Genuine live HITL run (`Engineer, Texas` → `interrupt()` → `Command(resume=...)` to `Software Engineer, Austin`, Adzuna `us`) saved `brief.json`, `brief.md`, `questions.json`, `run_metadata.json` (`status=complete`, `relevant=11`, `outlook=Competitive`).
- `README.md`: Setup (`uv sync --extra dev`), Mermaid architecture diagram, tested versions, CLI & Web UI commands, test/lint gates, sample run summary, known limitations, and Adzuna attribution.
- `docs/writeup.md` & `.gitignore`: One-page architecture, HITL node-replay safety, failure modes/guardrails, and next steps; `.gitignore` updated to track `docs/writeup.md` while keeping confidential planning docs/PDFs ignored.

## Verification Results (Phase 6)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `20 passed, 1 skipped in 9.48s`.
- `RUN_LIVE_SMOKE=1 pytest tests/test_live_smoke.py -v`: `1 passed in 1.38s`.
- `npm --prefix frontend run typecheck` / `lint` / `build`: 0 errors, 0 warnings, production build succeeded.
- Secret scan: `SECRET_SCAN_HITS: []`.
- Deslop (`node .tools/deslop/bin/deslop.js -b assessment-base -j`): verified on final Phase 6 commit.

## Phase 5 Completed Tasks & Files Changed
- `src/talentscout/api.py`: Thin FastAPI adapter (`GET /health`, `POST /runs`, `POST /runs/{id}/resume`, `GET /runs/{id}`, `GET /runs/{id}/export?format=json|markdown`) with single compiled `StateGraph` + `InMemorySaver`, per-thread locks, idempotency key support, and `409` stale revision / `interrupt_id` guards.
- `tests/test_phase5_api.py`: Offline `TestClient` tests verifying HITL interrupt/resume, idempotency, 409 stale guard, 404 unknown session, and JSON/Markdown export parity.
- `frontend/`: Minimal Next.js 15 App Router + strict TypeScript UI (`package.json`, `tsconfig.json`, `next.config.ts` `/api/backend` proxy, `.eslintrc.json`). Zero `lucide-react`, zero `shadcn`, zero `NEXT_PUBLIC_` keys.
- `frontend/src/styles/tokens.css`, `globals.css`, `app/layout.tsx`: Adapty-derived `Manrope`, `Inter`, and `JetBrains Mono` via `next/font/google`, warm stone palette (`#fafaf9`, `#f2f2ef`, `#e5e5df`), `#070706` ink, `#7456fc` violet accent, `prefers-reduced-motion` support.
- `frontend/src/components/`: `Icons.tsx` (custom SVGs), `TopNav`, `SalaryPlot` (Q1–Median–Q3 SVG range plot + `—` unavailable state), `ReportCanvas` (shared between `/scout` and `/` preview), `ScoutWorkspace` (`/scout` with `sessionStorage` thread persistence, inline clarification with focus management, honest loading state, exports, and error/expired recovery), `LandingPreview` (`/` hero, tabbed `"Example interface"` preview, workflow SVG, methodology).

## Verification Results (Phase 5)
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v` (offline): `20 passed, 1 skipped in 10.81s` (includes `test_phase5_api.py`).
- `npm --prefix frontend run typecheck`: `0` TypeScript errors.
- `npm --prefix frontend run lint`: `No ESLint warnings or errors`.
- `npm --prefix frontend run build`: Production build succeeded (`/` 2.25 kB, `/scout` 3.2 kB).
- Deslop (`node .tools/deslop/bin/deslop.js -b assessment-base -j`): `analyzedFiles: 47`, `totalMatches: 0`, `score: 0`.
- **Pending visual check:** Live browser screenshots at 1440×900 and 390×844 remain blocked until Chrome remote debugging (`DevToolsActivePort`) is enabled.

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
- Record your 2–3 minute walkthrough video (0:00 problem, 0:20 graph/state, 0:50 ambiguous pause/resume, 1:30 real data/evidence/brief, 2:10 limits/tests & next steps).
- Push to a public GitHub repository when ready and submit the repo link, `docs/writeup.md`, and demo recording.
