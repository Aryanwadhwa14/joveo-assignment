# TalentScout AI — Engineering Memory

## Current Phase
- **Phase:** Phase 0 — Environment and Feasibility (Complete, awaiting review before Phase 1)
- **Date:** 2026-12-12

## Phase 0 Audit: Specification Contradictions & Risks
1. **Python version:** `Architecture.md` and `Rules.md` specify Python 3.11/3.12; local machine has **Python 3.13.5**. Verified `langgraph==1.3.3`, `langchain==1.6.0`, `langchain-google-genai==4.6.0`, `pydantic==2.14.4`, `fastapi==0.168.0`, `httpx==0.29.0`, `pytest==9.2.0`, and `ruff==0.17.7` install and import cleanly on 3.13.5, and offline `StateGraph` + `InMemorySaver` + `interrupt()` + `Command(resume=...)` smoke test passed.
2. **Docs location vs `.gitignore`:** Existing `.gitignore` ignores `docs/`, where the 5 spec docs (`PRD.md`, `Architecture.md`, `Rules.md`, `Phases.md`, `Design.md`) currently reside. `Architecture.md` / `Phases.md` also reference `docs/writeup.md` as a deliverable. Before Phase 6 submission, either un-ignore `docs/writeup.md` (`!docs/writeup.md`) or place `writeup.md` explicitly as tracked while keeping confidential PDFs excluded.
3. **Deslop npm registry mismatch:** `npm view deslop` returned `deslop@0.1.1` maintained by `ericzakariasson`, NOT `dabit3/deslop` (`1.0.0`, MIT). Per `Rules.md`, we did NOT install the unverified npm package; instead we cloned `https://github.com/dabit3/deslop.git` at pinned commit `a594d94306b44feddba1633ce92082f3820b2a04` into `.tools/deslop` (gitignored) and verified `node .tools/deslop/bin/deslop.js --help`.
4. **Live API & LLM credentials:** `.env` is currently 0 bytes (empty). Live Adzuna search smoke test (country coverage, quota, `results_per_page` limits) and live Gemini tool-calling / `with_structured_output` smoke test are **blocked** until `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GOOGLE_API_KEY` are populated in `.env`.
5. **Browser DevTools live audit:** Chrome remote debugging (`DevToolsActivePort`) was unavailable, so live computed-style screenshots at 1440/1024/768/390px are **blocked** until Chrome remote debugging is enabled. However, we fetched `https://adapty.io/`, its main CSS chunk (`e4a07f166741259f.css`), and `01-section/preview.html` to `$env:TEMP\adapty-audit` (outside repo) and extracted actual CSS tokens and `@font-face` declarations.

## Verified Environment & Versions
- **OS:** Windows
- **Python:** 3.13.5 (`.venv`)
- **Node.js / npm:** v24.18.0 / 11.17.0
- **Git:** 2.48.1.windows.1
- **Python packages:** `langgraph==1.3.3`, `langchain==1.6.0`, `langchain-google-genai==4.6.0`, `pydantic==2.14.4`, `httpx==0.29.0`, `fastapi==0.168.0`, `uvicorn==0.56.0`, `python-dotenv==1.2.4`, `pytest==9.2.0`, `ruff==0.17.7`
- **Deslop:** `github.com/dabit3/deslop` @ `a594d94306b44feddba1633ce92082f3820b2a04` (local `.tools/deslop`, MIT, v1.0.0)

## Adapty Reference CSS Audit (Phase 0 Preliminary)
| Source | Token / Selector | Measured Value | TalentScout Token | Evidence | License / Notes |
|---|---|---|---|---|---|
| `01-preview.html` + `main.css` | Heading font | `Manrope` (200–800) | `--font-heading` | `--font-heading: var(--font-manrope)` | Google Font (OFL) via `next/font/google` |
| `01-preview.html` + `main.css` | Body font | `Inter` (100–900) | `--font-sans` | `--font-sans: var(--font-inter), ui-sans-serif, system-ui, sans-serif` | Google Font (OFL) via `next/font/google` |
| `main.css` | Mono font | `JetBrains Mono` | `--font-mono` | `--font-mono: var(--font-jetbrains-mono, ui-monospace)` | Google Font (OFL) via `next/font/google` |
| `main.css` | Warm neutral surfaces | `#fafaf9`, `#f2f2ef`, `#e5e5df` | `--surface-sunken`, `--surface-selected`, `--border` | `--gray-25`, `--gray-50`, `--gray-100` | CSS token values |
| `main.css` | Text hierarchy | `#070706`, `#69695f`, `#6f6f68`, `#a2a29a` | `--text-strong`, `--text-description`, `--text-tertiary`, `--text-subtle` | `--gray-1300`, `#69695f`, `#6f6f68`, `--gray-400` | Verify WCAG AA contrast in Phase 5 |
| `main.css` | Brand accent | `#7456fc`, `#8878fd`, `#5e3dd8`, `#f0f0fc` | `--accent-primary`, `--accent-soft` | `--purple-600`, `--purple-500`, `--purple-700`, `--purple-50` | CSS token values |
| `main.css` | Radius & motion | `0.625rem` (10px), `0.15s`, `cubic-bezier(0,0,0.2,1)` | `--radius`, `--duration-default`, `--ease-out` | `--radius: .625rem`, `--default-transition-duration: .15s` | Live DevTools screenshot comparison still pending |

## Unresolved Blockers
1. **API Credentials (`.env`):** Need `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GOOGLE_API_KEY` to run live Adzuna & Gemini smoke tests. Core Phase 1–4 development can proceed offline using injected fake models/transports.
2. **Chrome DevTools (`DevToolsActivePort`):** Needed in Phase 5 for live rendered screenshot & `getComputedStyle` verification at 1440/1024/768/390px.

## Next Tasks
- Await user review of Phase 0.
- Begin **Phase 1 — Typed core and human-in-the-loop** (`config.py`, `schemas.py`, `state.py`, `graph.py`, `nodes/`, `cli.py`, and offline unit/graph tests).

