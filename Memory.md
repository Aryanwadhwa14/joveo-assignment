# TalentScout AI — Engineering Memory

## Current Phase
- **Phase:** Phase 2 — Model-Driven Real Gathering and Retries (Complete, awaiting review before Phase 3)
- **Date:** 2026-12-13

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
- Await user review of Phase 2.
- Begin **Phase 3 — Evidence extraction, deterministic analytics** (batch splitting, per-ID extraction, skill alias canonicalization, compensation normalization & IQR, demand/recency/confidence/outlook computation).
