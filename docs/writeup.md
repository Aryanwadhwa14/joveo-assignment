# TalentScout AI — Architecture & Design Rationale

## 1. What TalentScout AI Does
TalentScout AI turns a free-text hiring request (such as `"Data Analyst, Bangalore"` or `"Engineer, Texas"`) into a traceable, decision-ready talent-market brief backed by real job postings from the Adzuna API. Instead of letting an LLM guess market statistics from memory, every number in the final brief traces back to deduplicated job IDs, explicit normalization rules, and disclosed sample limits.

---

## 2. Key Design Decisions (Why This, Not That)

### Explicit `StateGraph` vs. a Single ReAct Agent Loop
- **What we built:** An explicit LangGraph `StateGraph` with typed `TalentScoutState` (`TypedDict` + Pydantic v2 schemas at node boundaries) and deterministic conditional edges (`route_after_assess`, `route_after_plan`, `route_after_decide`, `route_after_filter`, `fan_out_batches`).
- **Why not a single `create_react_agent` loop:** A free-running agent loop can repeat identical searches, ignore budget limits, silently broaden a user's city or seniority, or skip straight to writing a brief on 3 postings. Explicit conditional edges guarantee deterministic routing: at most 2 clarification rounds, at most 2 search broadenings, hard physical HTTP call caps, and guaranteed `prepare_batches` → `aggregate` → `generate_brief` execution.

### Two-Stage Human-in-the-Loop (`interrupt()` + `Command(resume=...)`) & Node Replay Safety
- **What we built:** Two native LangGraph interrupts on the same `thread_id`:
  1. `clarify_interrupt` for ambiguous requests (e.g., `"Engineer, Texas"` → 1–3 structured questions; vague answers re-ask up to 2 rounds, then stop cleanly at `needs_input_stop` without inventing constraints).
  2. Optional `plan_approval_interrupt` between `plan_search` and gathering so users can approve, edit variants/date window (without breaking explicit city/country constraints), or cancel.
- **Why `assess_request` and `clarify_interrupt` are separate nodes:** When LangGraph resumes a paused thread via `Command(resume=...)`, it replays the interrupted node from the very first line. If LLM calls or counter increments lived inside the interrupted node, resuming would re-run the LLM call and double-count `clarification_round`. Keeping `clarify_interrupt` and `plan_approval_interrupt` pure (only `interrupt()` + answer validation) makes resume idempotent and safe.
- **Why not restart a new run on user reply:** Resuming the original `thread_id` preserves `clarification_history`, `request`, and `assumptions` in the checkpointer (`InMemorySaver`). Over HTTP, FastAPI protects this with per-thread locks, `idempotency_key` deduplication, and `409 Conflict` guards on stale `revision` or `interrupt_id`.

### LLM Semantics vs. Deterministic Python Math & Guards
- **What we built:** The LLM handles semantic tasks (`assess_request`, `plan_search`, `search_jobs` tool selection via `bind_tools`, relevance classification, per-posting skill/pay extraction, and brief narrative). Python handles all state guards and arithmetic.
- **Why not let the LLM call APIs directly or compute totals:**
  - **Tool validation:** `agent_decide_tool` validates that the model's `search_jobs` arguments match the approved `SearchPlan` (`what` in `variants`, `where` == `location`, `country_code`, `max_days_old <= date_window_days`) and blocks duplicate queries. `AdzunaClient.search` enforces `remaining_budget` even inside transport retries so physical HTTP calls never exceed `max_api_calls` or `max_round_calls`.
  - **Deduplication order:** `dedupe_postings` matches exact `provider_id` first, then canonical URL, and uses a normalized `(title, employer, location, description)` fingerprint **only when `provider_id` is absent**—preventing distinct job IDs with similar titles from being merged. Provider-reported `count` is kept separate and never summed across overlapping queries.
  - **Skill & salary math:** Skills are canonicalized via explicit aliases (`Postgres` → `PostgreSQL`, `JS` → `JavaScript` kept separate from `Java`), verified against posting text (`is_evidence_grounded`), and counted once per posting. Salaries prefer provider fields, exclude `salary_is_predicted` and mixed currencies without FX, normalize explicit periods (`monthly × 12`, `weekly × 52`, `hourly × 2,080` only when `is_full_time=True`), and compute Q1/median/Q3 using inclusive linear interpolation.

### LangGraph `Send` Parallel Batching vs. Single-Prompt or `ThreadPoolExecutor`
- **What we built:** `prepare_batches` splits relevant postings into chunks of `<= 40` postings and `<= 24,000` characters (e.g., 201 postings split into 6+ batches). `fan_out_batches` uses LangGraph's native `Send` API with a typed `BatchWorkerState`, an `operator.add` reducer on `batch_results`, a bounded concurrency semaphore (`max_batch_concurrency=4`), and `batch_index` sorting in `aggregate_node`.
- **Why not one big prompt or `ThreadPoolExecutor`:** Passing 200+ postings in one call overflows context and drops IDs; `ThreadPoolExecutor` bypasses LangGraph's state reducer and checkpointing. `Send` keeps every worker inside LangGraph's execution model while bounding concurrency to protect Gemini rate limits, and failed batches are tracked in `failed_ids` so `analyzed_count` never inflates skill coverage.

### `InMemorySaver` Checkpointer vs. `InMemoryStore` Long-Term Memory
- **What we built:** Execution state per run lives in `InMemorySaver` keyed by `thread_id`. Cross-run user preferences (`currency`, `default_work_mode`, `preferred_location`) live separately in LangGraph `InMemoryStore` under isolated `("users", user_id, "preferences")` namespaces.
- **Why separate them & why explicit constraints win:** Checkpoints are ephemeral conversation state for one research thread; `Store` is cross-thread user memory. In `intake_node`, saved preferences only fill missing fields—explicit user constraints in the request always override stored preferences. Both reset on process restart until swapped for a durable Postgres backend.

---

## 3. Analytical Honesty, Failure Modes & Guardrails
- **Insufficient samples & partial runs:** If gathering stops below `sufficiency_threshold` (or any batch fails or hits a transient API error), `collection_status` becomes `"partial"` and `insufficient_relevant_sample` is surfaced—never labeled `"complete"`.
- **Provider errors & prompt injection:** `401/403` stops immediately without retries; `429` (honoring `Retry-After`) and `timeout`/`5xx` retry at most twice within budget; empty results (`status="empty"`) are distinct from provider failures. Job descriptions are HTML-stripped, length-capped, and delimited as `<untrusted_postings>`.
- **Brief fact-checking & fallback:** `validate_brief_against_metrics` checks `outlook.label`, `evidence_ids`, `evidence_count`, `confidence`, `salary_band` currency/period/quartiles, and canonical skills. Up to 2 repair retries run with exact validation errors; if still invalid (as demonstrated in `samples/ambiguous/`), `brief_degraded_fallback` returns a deterministic metrics brief directly from `MarketMetrics`.
- **Outlook honesty:** Job postings measure employer demand, not candidate supply or actual time-to-hire. Default outlook is `Competitive`; `Hard to fill` requires `>= 100` relevant ads, `>= 20` distinct employers, `>= 50%` date coverage, and `>= 50%` posted within 14 days; `Favourable` is never inferred from low vacancy counts.

---

## 4. Web Boundary, Deployment & Next Steps
- **Next.js + FastAPI boundary:** FastAPI (`src/talentscout/api.py`) owns the graph, sliding-window rate limiter, concurrent-run semaphore, and Adzuna/Gemini secrets. Next.js (`frontend/`) proxies `/api/backend/*` through a runtime App Router route handler (`TALENTSCOUT_API_ORIGIN`), keeping all credentials server-side.
- **Single-worker constraint:** Because `InMemorySaver` and `InMemoryStore` live in process memory, the Dockerized backend runs with `--workers 1`.
- **Next steps:** Replace `InMemorySaver` and `InMemoryStore` with Postgres-backed LangGraph persistence (`PostgresSaver` / `PostgresStore`) for horizontal scaling, and add verified dated FX conversion for multi-currency comparisons.
