# NeuroRoute AI

**Self-Optimizing AI Inference Architecture**  
*SpectoV National Hackathon 2026 — Artificial Intelligence Track (`SNH-AI-02`)*

NeuroRoute AI is an adaptive inference infrastructure platform that dynamically combines deterministic tools, lexical document retrieval, vision validation, complexity estimation, provider-independent models, and SQLite telemetry.

## Phase 4 Lovable UI Integration

The premium Neural Command Center visual design has been adapted into the existing Vite/React frontend. The seven-page app uses the live FastAPI API for inference, documents, model registry, telemetry, workflow inspection, routing policy, and feedback. Lovable mock fixtures and its separate TanStack SSR application are not used by the production frontend. Phase 4C browser, responsive, cleanup, and regression verification is complete; visual approval remains pending before merge.

---

## Current Status

**Phase 5A Checkpoints 1–3 — benchmark datasets, execution API, persistence, and Benchmark Lab UI** are implemented and verified (plus December 4, 2026 Antigravity handover connectivity repair); no live benchmark has been run and visual browser approval remains pending before merge into `main`. The Phase 3 correctness and reliability pass remains verified:
- **Adaptive Inference**: `POST /api/v1/infer` dynamically plans, validates (Kahn's topological sort), and executes computational DAGs asynchronously with `BudgetController` reservations, task-specific verification, heuristic confidence, bounded escalation, and `RoutingOptimizer` feedback (`/api/v1/feedback`, `/api/v1/routing/policy`).
- **Frontend Application**: Live React/Vite app at `http://127.0.0.1:5173/` with Overview, Inference Playground, Workflow Explorer, Model Registry, Benchmark Lab, Execution History, and Architecture pages.
- **Manual Demo Guide**: See [docs/PHASE2_DEMO_GUIDE.md](./docs/PHASE2_DEMO_GUIDE.md).
- **SQLite Persistence**: `inference_runs`, `component_executions`, `documents`, `document_chunks`, and `verification_escalation_events` (WAL mode + foreign keys).
- **Allowlisted Computational Components** (`GET /api/v1/components`):
  - Safe AST Deterministic Calculator (`POST /api/v1/tools/calculator/execute`, zero LLM / zero `eval()`).
  - PDF/TXT Document Ingestion (`POST /api/v1/documents/upload`, `GET /api/v1/documents`, `GET /api/v1/documents/{id}`).
  - Pure-Python Lexical TF-IDF Retrieval Engine (`POST /api/v1/documents/retrieve`, lexical cosine similarity with page/source references and document isolation).
  - Bounded PNG/JPEG Vision Handler (`POST /api/v1/vision/analyze`).
  - Explainable Heuristic Complexity & Modality Estimator (`POST /api/v1/complexity/analyze`).
  - Guarded Model Slots (`model.lightweight`, `model.advanced`, `model.vision`, `model.verifier`).
- **Telemetry & Reliability** (`GET /api/v1/telemetry/runs`, `GET /api/v1/telemetry/runs/{run_id}`, `GET /api/v1/telemetry/summary`):
  - Monotonic timing, thinking-token accounting, preserved `raw_usage`, separated `actual_billed_cost_usd` / `estimated_equivalent_cost_usd` / `unknown`, bounded transient retries (never retrying HTTP 429).
- **Preserved Phase 0 Endpoints**: `/health`, `/api/v1/health`, `/api/v1/models/status`, `/api/v1/models/test-connectivity`, plus minimal React + TypeScript connectivity console.
- **Benchmark API (Phase 5A Checkpoint 2)**: versioned datasets, no-call dry runs, explicitly started sequential sessions, progress/results, cancellation/resume, and JSON/CSV exports under `/api/v1/benchmarks`. See [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md) and [docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md).
- **Benchmark Lab (Phase 5A Checkpoint 3)**: connected smoke/full dataset controls, resource limits, provider-free estimates, confirmation-gated live runs, bounded progress updates, cancellation/resume, matched-cohort comparisons, result inspection, and exports. The observed smoke dry run estimated 16 calls with a configured maximum of 23 across 18 pairs; these are planning values, not measurements. No live provider requests or mock sessions were used for browser verification.

See [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md), [ARCHITECTURE.md](./ARCHITECTURE.md), and [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) for full details and Phase 2 roadmap.

### Assurance and stopping semantics
- `verified`: a deterministic arithmetic or other independent required check established the answer.
- `unverified`: a response was produced, but correctness was not independently established.
- `insufficient_evidence`: required document or image evidence is missing.
- `failed`: execution or required verification failed.
- Low-risk factual answers stop after one successful lightweight model call unless verification is explicitly required.

No live adaptive performance benchmark has been executed. Mock-provider test responses and dry-run estimates are not benchmark measurements; no measured accuracy improvements are claimed.

---

## Quick Start (Windows / PowerShell)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and set credentials for any provider(s) you wish to use (for example `GEMINI_API_KEY`, `GROQ_API_KEY`, or local `OLLAMA_BASE_URL`):

```powershell
Copy-Item .env.example .env
```

> **Note**: Never commit `.env` or `*.db` files. Leaving keys blank is safe; NeuroRoute reports unconfigured slots honestly without fabricating responses.

### 2. Backend Setup & Run

Recommended managed startup (checks dependencies and ports, avoids duplicate
NeuroRoute services, and waits for readiness):

```powershell
.\scripts\start-dev.ps1
```

The launcher prints the service URLs. Backend root: `http://127.0.0.1:8000/`,
health: `http://127.0.0.1:8000/api/v1/health`, API docs:
`http://127.0.0.1:8000/docs`, frontend: `http://127.0.0.1:5173/`.

To stop only server windows started by this launcher:

```powershell
.\scripts\stop-dev.ps1
```

The stop script verifies the recorded process ID, start time, launcher marker,
and repository path, then requests a graceful window close. It never force
terminates a process or stops an unrelated listener. If a port is occupied by
another service, the launcher reports the conflict and leaves it untouched.

Manual startup is also available in separate terminals:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Stop manually started services with **Ctrl+C** in each terminal.

### 4. Run Automated Tests

```powershell
# Backend tests
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend tests & production build
cd ..\frontend
npm test
npm run build
```

---

## Project Documentation

- [AGENTS.md](./AGENTS.md) — Engineering rules, invariants, security boundaries, and AI session workflow.
- [PROJECT_SPEC.md](./PROJECT_SPEC.md) — Official problem mapping and system requirements.
- [ARCHITECTURE.md](./ARCHITECTURE.md) — Component topology, SQLite schema, adapter contracts, and Phase 2 interface.
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) — Phased roadmap toward December 6, 2026 submission.
- [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md) — Live phase status, test logs, and known limitations.
- [docs/CLEANUP_REPORT.md](./docs/CLEANUP_REPORT.md) — Phase 4C cleanup findings.
- [docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md) — Pipeline fairness, grading, metrics, and resource boundaries.
- [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md) — Benchmark API paths, request examples, and lifecycle guide.
- [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) — Attributions for libraries, models, and AI tools.
