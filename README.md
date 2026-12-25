# TalentScout AI
 
An evidence-backed Talent Market Scout Agent built with **LangGraph**, **LangChain**, **Pydantic v2**, **FastAPI**, and **Next.js App Router**.   
      
TalentScout turns a free-text hiring request (e.g., `"Data Analyst, Bangalore"` or `"Engineer, Texas"`) into a traceable market brief grounded in real job advertisements from the **Adzuna Jobs API**.
  
## Architecture

```mermaid
flowchart TD
  A(["START"]) --> B["intake"]
  B --> C["assess_request"] 
  C -->|"ambiguous"| D["clarify_interrupt"] 
  D --> C
  C -->|"needs_input or cancelled"| X["needs_input_stop"]
  C -->|"clear"| E["plan_search"]
  E -->|"approve_plan"| PA["plan_approval_interrupt"]
  PA -->|"gather"| F["agent_decide_tool"]
  PA -->|"stop"| X
  E -->|"gather"| F
  F -->|"valid tool call"| G["execute_jobs_tool"]
  G --> H["normalize_dedupe_filter"]
  H --> I{"enough or budget?"}
  I -->|"more pages in round"| F
  I -->|"too few and retry available"| J["broaden_search"]
  J --> F
  I -->|"enough or exhausted"| K["prepare_batches"]
  K -->|"LangGraph Send fan-out"| L["analyze_batch"]
  L --> M["aggregate"]
  M --> N["generate_brief"]
  N --> O["validate_evidence_and_export"]
  O --> P(["END"])
  X --> P
```

### Key Engineering Properties
- **Two-Stage LangGraph HITL (`interrupt()` + `Command(resume=...)`):** Ambiguous requests pause at `clarify_interrupt` and resume on the same `thread_id`; optional `plan_approval_interrupt` lets users approve, edit, or cancel the search plan before gathering.
- **Model-Driven `@tool` Dispatch with Deterministic Guards:** The LLM selects queries via `bind_tools([search_jobs])`; Python enforces plan-variant/location/window validation, physical HTTP budget caps inside retries, duplicate-query blocking, and bounded broadening (max 2 rounds without altering explicit city or seniority).
- **LangGraph `Send` Parallel Batching & `InMemoryStore`:** `prepare_batches` fans out via `Send` into bounded-concurrency `analyze_batch` workers and fans into deterministic `aggregate`. `InMemoryStore` retains explicitly saved user preferences (`currency`, `default_work_mode`, `preferred_location`) in isolated `("users", user_id, "preferences")` namespaces without overriding explicit request constraints.
- **Fact-Checked Brief & Parity Exports:** `MarketBrief` is validated against canonical `MarketMetrics` (counts, confidence tags, currency, period, grounded skills, evidence IDs) with up to 2 repair retries and a deterministic degraded fallback. JSON and Markdown exports render from the same validated object.

## Tested Environment & Versions
- **Python:** `3.13.5` (`langgraph==1.3.3`, `langchain==1.6.0`, `langchain-google-genai==4.6.0`, `pydantic==2.14.4`, `httpx==0.29.0`, `fastapi==0.168.0`, `uvicorn==0.56.0`, `pytest==9.2.0`, `ruff==0.17.7`)
- **Frontend:** `Node v24.18.0`, `Next.js 15.5.29`, `React 19`, strict TypeScript, CSS Modules, custom SVGs

## Setup

1. **Install Python dependencies (via `uv`):**
   ```powershell
   uv sync --extra dev
   ```
2. **Configure environment variables:**
   Copy `.env.example` to `.env` and populate:
   - `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` (from https://developer.adzuna.com/)
   - `GOOGLE_API_KEY` (from https://aistudio.google.com/apikey)
   - `LLM_MODEL=gemini-3.5-flash-lite`
3. **Install frontend dependencies:**
   ```powershell
   npm --prefix frontend install
   ```

## Running

### CLI
```powershell
# Visualize graph
uv run talentscout --visualize --offline-demo

# Run interactive query and save artifacts
uv run talentscout --query "Data Analyst, Bangalore" --output-dir ./out
```

### Web UI (FastAPI + Next.js)
1. **Start FastAPI backend:**
   ```powershell
   uv run uvicorn talentscout.api:get_default_app --factory --host 127.0.0.1 --port 8000
   ```
2. **Start Next.js frontend:**
   ```powershell
   npm --prefix frontend run dev
   ```
3. Open **http://localhost:3000** (overview) or **http://localhost:3000/scout** (live workspace).

## Tests & Quality Gates
```powershell
# Python lint & offline unit/integration suite
uv run ruff check src tests
uv run pytest -v

# Opt-in live Adzuna smoke test (requires .env credentials)
$env:RUN_LIVE_SMOKE="1"; uv run pytest tests/test_live_smoke.py -v

# Frontend checks
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
```

## Sample Runs
Genuine live sample outputs (metadata and aggregates only; no raw job descriptions or secrets) are saved in:
- [samples/clear/](samples/clear/) (`Data Analyst, Bangalore` — `complete`, 46 relevant postings)
- [samples/ambiguous/](samples/ambiguous/) (`Engineer, Texas` → clarified via `interrupt()` / `Command(resume=...)` to `Software Engineer, Austin` — `partial`, 34 relevant postings; `brief_degraded_fallback` triggered after bounded narrative validation retries, returning a deterministic metrics brief)

## Verification & Deployment Status
- **Implemented:** All 6 mandatory requirements, all 5 recommended features (two-stage HITL, `Send` parallel batching, `InMemoryStore` preferences, Next.js + FastAPI UI, Docker/rate-limit hardening), and bonus GitHub Actions CI + Deslop gate.
- **Locally verified:** Offline `pytest` suite, `ruff`, `tsc --noEmit`, `next lint`, offline `next build` (`next/font/local`), live Adzuna smoke test, and two live end-to-end sample runs.
- **CI:** Automated offline backend (Python 3.12 & 3.13) and frontend builds run via [.github/workflows/ci.yml](.github/workflows/ci.yml).
- **Deployment:** Live at **https://talentscoutai-sage.vercel.app/** (Vercel Next.js frontend) backed by **https://talentscout-qouh.onrender.com/** (Render Docker FastAPI backend, `--workers 1`), verified end-to-end with live HITL clarification, resume, and Markdown export. Also containerized via [Dockerfile](Dockerfile), [frontend/Dockerfile](frontend/Dockerfile), [docker-compose.yml](docker-compose.yml), and [render.yaml](render.yaml).
- FastAPI enforces per-client sliding-window rate limiting (`TALENT_SCOUT_RATE_LIMIT_PER_MIN=20`), bounded concurrent runs (`TALENT_SCOUT_MAX_CONCURRENT_RUNS=4`), `409` stale-revision guards, and server-side-only credentials (`TALENTSCOUT_API_ORIGIN` proxy).

## Known Limitations & Attribution
- **In-memory persistence:** Both `InMemorySaver` execution checkpoints and `InMemoryStore` user preferences reset when the API process restarts; the UI detects expired `404` sessions cleanly.
- **Job ads ≠ candidate supply:** Observed counts reflect sampled employer job postings only, not total market vacancies, candidate availability, or time-to-hire.
- **One-page architecture write-up:** [docs/writeup.md](docs/writeup.md)
- **Data attribution:** Job listings sourced via the **Adzuna API** (`https://developer.adzuna.com/`).

