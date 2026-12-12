# TalentScout AI — Engineering Memory

## Current Phase
- **Phase:** Phase 1 — Typed Core and Human-in-the-Loop (Complete, awaiting review before Phase 2)
- **Date:** 2026-12-13

## Phase 1 Completed Tasks & Files Changed
- `src/talentscout/config.py`: `Settings` dataclass with env-backed budgets (`search_window_days=30`, `target_ads=100`, `min_relevant=30`, `max_candidates=300`, `max_round_calls=12`, `max_api_calls=30`, `max_broadenings=2`, `max_clarification_rounds=2`, `batch_size=40`).
- `src/talentscout/schemas.py`: Pydantic v2 contracts (`WorkMode`, `RunStatus`, `HiringRequest`, `Question`, `ClarificationTurn`, `ClarificationDecision`, `SearchPlan`, `RunWarning`, `resolve_country`).
- `src/talentscout/state.py`: `TalentScoutState` TypedDict and `create_initial_state()` single-source initializer.
- `src/talentscout/prompts/__init__.py`: Versioned prompts (`ASSESS_REQUEST_PROMPT_V1`, `PLAN_SEARCH_PROMPT_V1`) delimiting untrusted input.
- `src/talentscout/models.py`: Injectable `ScoutModelProtocol` and `GeminiScoutModel` (`ChatGoogleGenerativeAI.with_structured_output`).
- `src/talentscout/nodes/intake.py`, `clarify.py`, `plan.py`: `intake_node`, `assess_request_node`, `clarify_interrupt_node` (clean `interrupt()` with no pre-interrupt mutations), `needs_input_stop_node`, `route_after_assess`, `plan_search_node`.
- `src/talentscout/graph.py`: `build_graph()` with `InMemorySaver` and `render_graph_mermaid()`.
- `src/talentscout/cli.py`: CLI skeleton (`--query`, `--visualize`, `--offline-demo`) with `Command(resume=...)` loop and `KeyboardInterrupt` cancellation.
- `tests/test_phase1_hitl.py`: 6 offline unit & graph integration tests covering clear path, ambiguous pause/resume on same thread, vague re-ask + safe stop, cancellation, thread isolation, and Mermaid visualization.

## Verification Results (Phase 1)
- `uv sync --extra dev`: synced 62 packages including `pytest==9.2.0`, `ruff==0.17.7`, `talentscout==0.1.0`.
- `ruff check src tests`: `All checks passed!` (0 errors).
- `pytest -v`: `6 passed in 2.40s` (all offline with `FakePhase1Model`).
- `python -m talentscout.cli --offline-demo --query "Data Analyst, Bangalore"`: produced valid `SearchPlan` (`country_code="in"`, `currency="INR"`) without interrupt.

## Phase 0 Audit & Preliminary Reference Tokens (Retained)
- **Python:** 3.13.5 (installed via `uv` with `uv.lock`).
- **Deslop:** `github.com/dabit3/deslop` @ `a594d94306b44feddba1633ce92082f3820b2a04` (local `.tools/deslop`, MIT, v1.0.0).
- **Adapty CSS tokens:** `Manrope` (`--font-heading`), `Inter` (`--font-sans`), `JetBrains Mono` (`--font-mono`), warm neutrals (`#fafaf9`, `#f2f2ef`, `#e5e5df`), ink `#070706`, violet accent (`#7456fc`, `#8878fd`), `--radius: 0.625rem`, `--default-transition-duration: 0.15s`.

## Unresolved Blockers
1. **API Credentials (`.env`):** Need `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GOOGLE_API_KEY` for Phase 2 live Adzuna & Gemini smoke tests.
2. **Chrome DevTools (`DevToolsActivePort`):** Needed in Phase 5 for live `getComputedStyle` & desktop/mobile screenshot verification.

## Next Tasks
- Await user review of Phase 1.
- Begin **Phase 2 — Model-driven real gathering and retries** (`tools/adzuna.py`, `services/dedupe.py`, `services/relevance.py`, `nodes/gather.py`, bounded `@tool` calling, broadening, and transport retries).
