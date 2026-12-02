# DEVELOPMENT_STATUS.md — Live Project Progress Log

**Last Updated**: 2026-12-02 (Phase 0 complete; GitHub & live Gemini Free Tier verified)
**Current Phase**: Phase 0 — Workspace Setup, Foundation & Connectivity (Complete — **Ready for Phase 1**)

---

## Phase 0 Checklist

### Completed
- [x] Inspected workspace and verified toolchain (`Git 2.52.0.windows.1`, `Python 3.13.12`, `Node v24.12.0`, `npm 11.6.2`, `uv 0.13.0`).
- [x] Initialized clean Git repository on `main` branch and created monorepo directory layout (`backend/`, `frontend/`, `scripts/`).
- [x] Created all persistent project documentation (`AGENTS.md`, `PROJECT_SPEC.md`, `IMPLEMENTATION_PLAN.md`, `ARCHITECTURE.md`, `THIRD_PARTY_NOTICES.md`, `DEVELOPMENT_STATUS.md`, `README.md`, `.env.example`, `.gitignore`).
- [x] Configured Python virtual environment (`backend/.venv`) with minimal dependencies (`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`, `python-dotenv`, `pytest`, `pytest-asyncio`).
- [x] Implemented FastAPI backend (`app/main.py`, `app/core/config.py`, `app/core/logging.py`, `/health`, `/api/v1/health`, `/api/v1/models/status`, `/api/v1/models/test-connectivity`).
- [x] Implemented provider-independent model adapter interface (`BaseModelAdapter`, `OpenAICompatibleAdapter`, `GeminiAdapter`, `OllamaAdapter`, `AdapterRegistry`) and CLI connectivity probe (`python -m app.check_connectivity`).
- [x] Initialized React + Vite + TypeScript + Tailwind CSS frontend (`frontend/`) with typed API client (`src/lib/api.ts`) and Phase 0 Connectivity Console (`src/App.tsx`).
- [x] Connected GitHub remote `origin` (`https://github.com/ganeshvallabhm/NeuroRoute-AI.git`), verified `.gitignore` exclusions and zero committed secrets, and pushed `main`.
- [x] Created gitignored root `.env` with `GEMINI_API_KEY` (zero secrets tracked), discovered available Gemini models via `GET /v1beta/models`, and configured verified free-tier models across all 4 slots (`lightweight`, `advanced`, `vision`, `verifier`).
- [x] Updated `BaseModelAdapter.check_connectivity` (`max_tokens=256`, `20.0s` probe timeout) and `GeminiAdapter` (`thought` part filtering) so reasoning-capable models probe cleanly.
- [x] Started both FastAPI (`http://127.0.0.1:8000`) and Vite (`http://127.0.0.1:5173/`) and verified live HTTP/CORS connectivity, real inference responses, and automated tests.

### Remaining / Deferred to Subsequent Phases
- [ ] Live Chrome DevTools automated browser verification could not connect because Chrome remote debugging (`DevToolsActivePort`) was not active on the host; open `http://127.0.0.1:5173/` in Chrome (or enable `chrome://inspect/#remote-debugging`) to verify interactive UI in browser directly.
- [ ] Optional secondary providers (`GROQ_API_KEY`, `OPENROUTER_API_KEY`, local `ollama`) are not configured yet; can be added later if desired for Pro/70B fallback beyond Gemini Free Tier.

---

## Live Gemini Model Discovery & Slot Configuration

Discovered `generateContent`-capable models via `GET https://generativelanguage.googleapis.com/v1beta/models` and verified free-tier behavior:
- **Configured Working Free-Tier Slots (`.env`)**:
  - `lightweight`: `gemini` / `gemini-3.5-flash-lite` (fast, non-thinking)
  - `advanced`: `gemini` / `gemini-3-flash-preview` (stronger reasoning model; requires `max_tokens >= 256` to allow internal thinking tokens)
  - `vision`: `gemini` / `gemini-3.5-flash-lite` (verified multimodal PNG image input)
  - `verifier`: `gemini` / `gemini-3-flash-preview`
- **Other Discovered Models Probed**:
  - Working alternatives: `gemini-flash-lite-latest` (`1786.97 ms`, `"OK."`), `gemma-4-26b-a4b-it` (`2975.12 ms`, 26 tokens on 24-token probe; timed out on 256-token probe).
  - Unavailable / Free-Tier Limited: `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.5-pro` returned `HTTP 404` (closed to new users); `gemini-pro-latest`, `gemini-3.1-pro-preview`, `gemini-4-neon`, `gemini-4-argon`, `gemini-omni-1.2-flash` returned `HTTP 429` (Free Tier quota exceeded / 0); `gemini-3.5-flash`, `gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-flash-latest`, `gemini-4-hydrogen`, `gemma-4-31b-it` experienced transient `HTTP 503` high demand or `>15s–25s` timeouts.

---

## Observed Test & Verification Results (Phase 0)

- **Backend Pytest** (`backend\.venv\Scripts\python.exe -m pytest -v`):
  - **Result**: `7 passed, 1 warning in 1.28s`
- **Frontend Vitest** (`npm --prefix frontend test`):
  - **Result**: `1 passed (1)`, `2 passed (2)` in `12.80s`
- **Frontend Production Build** (`npm --prefix frontend run build`):
  - **Result**: `tsc -b && vite build` succeeded cleanly (`30 modules transformed`, built in `918ms`)
- **CLI Model Connectivity Checker** (`python -m app.check_connectivity`):
  - **Result**: Exit `0`, all `4 / 4` slots `"connected"`:
    - `lightweight` (`gemini-3.5-flash-lite`): `2101.74 ms`, `"OK."`, `prompt=5, completion=2, total=7`
    - `advanced` (`gemini-3-flash-preview`): `2515.44 ms`, `"OK."`, `prompt=5, completion=2, total=36`
    - `vision` (`gemini-3.5-flash-lite`): `1296.24 ms`, `"OK."`, `prompt=5, completion=2, total=7`
    - `verifier` (`gemini-3-flash-preview`): `1801.6 ms`, `"OK."`, `prompt=5, completion=2, total=36`
- **Real End-to-End Inference Tests** (`AdapterRegistry.generate`):
  - `lightweight` (`gemini-3.5-flash-lite`, capital of France): `"Paris"` (`1259.39 ms`, `prompt=10, completion=1, total=11, finish_reason=STOP`)
  - `advanced` (`gemini-3-flash-preview`, `144 / 12 + 7`): `"19"` (`1725.72 ms`, `prompt=20, completion=2, total=142, finish_reason=STOP`)
  - `vision` (`gemini-3.5-flash-lite`, 1x1 red PNG): `"Red"` (`4234.89 ms`, `prompt=1101, completion=1, total=1102, finish_reason=STOP`)
- **Live Server HTTP & CORS Verification**:
  - `GET http://127.0.0.1:8000/api/v1/health` (`Origin: http://127.0.0.1:5173`) -> `200 OK`, `Access-Control-Allow-Origin: http://127.0.0.1:5173`, `configured_slots: 4`, `total_slots: 4`
  - `GET http://127.0.0.1:8000/api/v1/models/status` -> `200 OK` (`4 / 4` configured, `has_api_key: true`)
  - `POST http://127.0.0.1:8000/api/v1/models/test-connectivity` -> `200 OK` (`connected_count: 4`, latencies `1619.26 ms`–`3430.34 ms`)
  - `GET http://127.0.0.1:5173/` -> `200 OK`, `NeuroRoute AI` title verified

---

## Live Application URLs

- **Frontend Console**: `http://127.0.0.1:5173/`
- **Backend Health**: `http://127.0.0.1:8000/api/v1/health`
- **Backend OpenAPI Docs**: `http://127.0.0.1:8000/docs`
- **Models Status Endpoint**: `http://127.0.0.1:8000/api/v1/models/status`

---

## GitHub Repository & Remote Status

- **Remote (`origin`)**: `https://github.com/ganeshvallabhm/NeuroRoute-AI.git`
- **Tracked Branch**: `main` -> `origin/main`
- **Exclusion & Secret Audit**: `.env`, `.env.*`, `backend/.venv/`, `frontend/node_modules/`, `frontend/dist/`, `backend/.pytest_cache/`, `__pycache__/`, and `*.db` verified ignored via `.gitignore`; commit history secret scan returned zero exposed credentials.

## Known Limitations

- **Gemini Free Tier Pro Quota**: Pro-class Gemini models (`gemini-pro-latest`, `gemini-3.1-pro-preview`, `gemini-4-neon`, `gemini-4-argon`) returned `HTTP 429` on Free Tier without billing, and `gemini-2.5-*` models returned `HTTP 404`. Advanced reasoning currently uses `gemini-3-flash-preview`, which is free-tier accessible and fast (`~1.7s–3.4s`), though heavy multi-step reasoning may benefit from adding an optional free-tier Groq (`llama-3.3-70b-versatile`) or local Ollama key in later phases.
- **Browser Subagent**: Automated Chrome connection failed (`DevToolsActivePort` `ENOENT`) because Chrome remote debugging is not active on the host.

## Readiness for Phase 1

**Ready for Phase 1.** All Phase 0 acceptance criteria are satisfied, GitHub sync is active, automated tests pass, and real Gemini model inference is verified across lightweight, advanced/reasoning, vision, and verifier slots.

### Next Steps (Phase 1)
1. Implement SQLite + SQLAlchemy persistence (`runs`, `node_executions`, `knowledge_documents`).
2. Implement Query Complexity & Modality Estimator (`backend/app/engine/estimator.py`).
3. Implement Registered Tools: Safe AST Deterministic Calculator (`backend/app/tools/calculator.py`), TF-IDF Document Retriever (`backend/app/tools/retriever.py`), and Vision preprocessor.
4. Implement Dynamic DAG Builder + Acyclic/Allowlist Validator (`backend/app/engine/dag.py`) and Async DAG Executor (`backend/app/engine/executor.py`) exposed at `/api/v1/infer`.
