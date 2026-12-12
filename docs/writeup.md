# TalentScout AI — One-Page Architecture & Design Write-Up

## 1. Problem & Architecture
TalentScout AI turns a hiring request into a traceable, decision-ready talent-market brief using real job postings from the Adzuna API. Rather than letting a single prompt-loop invent statistics, the system separates **semantic decisions** (clarification, query selection, relevance classification, skill/pay extraction, narrative synthesis) from **deterministic computation** (deduplication, alias merging, salary unit normalization, inclusive Q1/median/Q3 quantiles, confidence thresholds, and outlook rules) inside an explicit **LangGraph `StateGraph`**.

The graph executes six stages:
1. **Intake & Clarification (`intake` → `assess_request` ↔ `clarify_interrupt` → `needs_input_stop`):** Evaluates whether the request specifies a concrete role and geography.
2. **Search Planning & Optional Plan Approval (`plan_search` → `plan_approval_interrupt`):** Produces 1–3 title variants, verified Adzuna country code, date window, and immutable user constraints, with an optional second `interrupt()` to approve, edit, or cancel the plan.
3. **Model-Driven Gathering (`agent_decide_tool` → `execute_jobs_tool` → `normalize_dedupe_filter` ↔ `broaden_search`):** The LLM selects untried queries via a bound `@tool` (`search_jobs`). Deterministic guards validate arguments against the approved plan, enforce physical HTTP retry budgets, block duplicate queries, deduplicate postings (`provider_id` → canonical URL → fallback fingerprint only when `provider_id` is absent), and broaden at most twice without altering explicit city or seniority.
4. **Parallel Bounded Batch Extraction (`prepare_batches` → LangGraph `Send` → `analyze_batch`):** Splits relevant postings into batches (`<= 40` postings and `<= 24,000` chars), fans out via LangGraph `Send` into bounded-concurrency workers with `operator.add` reducer, rejects unknown/duplicate IDs, and verifies skill evidence spans.
5. **Deterministic Aggregation (`aggregate`):** Computes `MarketMetrics` (demand, recency, top employers, canonical skills counted once per posting, compensation quartiles excluding predicted pay and unverified hourly/mixed-currency entries, confidence, and outlook).
6. **Brief & Parity Export (`generate_brief` → `validate_evidence_and_export`):** Fact-checks `MarketBrief` against `MarketMetrics` (up to 2 repair retries + deterministic degraded fallback) and renders JSON and Markdown from the same validated object.

## 2. Human-in-the-Loop (HITL) Design
Ambiguous requests (e.g., `"Engineer, Texas"`) route to `clarify_interrupt`, which calls LangGraph's native `interrupt()` with 1–3 structured questions and persists state via `InMemorySaver` keyed by `thread_id`. On resume (`Command(resume=answers)`), LangGraph replays the interrupted node from the top; therefore `assess_request` (which calls the LLM and updates `clarification_round`) is isolated from `clarify_interrupt` (which performs zero external calls or counter mutations before `interrupt()`). Vague answers re-ask up to `max_clarification_rounds=2`, then route cleanly to `needs_input_stop` without inventing constraints. Over HTTP, FastAPI enforces per-thread locks and `409` stale-revision/`interrupt_id` guards.

## 3. Failure Modes & Guardrails
- **Provider errors:** `401/403` stops immediately without retries; `429` (honoring `Retry-After`) and `timeout`/`5xx` retry at most twice within physical call budgets; empty results (`status="empty"`) are distinct from provider failures (`status="failed"`/`"partial"`). All credentials are redacted from errors and logs.
- **Prompt injection & hallucination:** Job descriptions are HTML-stripped, length-capped, and delimited as `<untrusted_postings>`. Hallucinated posting IDs, ungrounded skills, and `MarketBrief` metric mismatches are rejected/repaired or fall back to a deterministic metrics brief.
- **Analytical honesty:** Predicted salaries (`salary_is_predicted`) and mixed currencies without FX are excluded; `Favourable` outlook is never inferred from low vacancy counts without independent candidate-supply data.

## 4. Long-Term Memory, Hardening & Next Steps
- **Long-Term Memory:** `InMemoryStore` persists explicitly approved `UserPreferences` (`currency`, `default_work_mode`, `preferred_location`) in isolated `("users", user_id, "preferences")` namespaces separate from `InMemorySaver` checkpoints; explicit request constraints always override remembered preferences.
- **Production Hardening:** FastAPI applies sliding-window rate limiting, bounded concurrent run semaphores, and Dockerfiles (`--workers 1` for `InMemorySaver`), while Next.js proxies `/api/backend/*` server-side.
- **Next Steps:** Swap `InMemorySaver`/`InMemoryStore` for durable Postgres persistence (`PostgresSaver`/`PostgresStore`) for multi-worker scaling and add verified FX conversion for multi-currency briefs.

