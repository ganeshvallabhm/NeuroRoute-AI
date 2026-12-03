# IMPLEMENTATION_PLAN.md — NeuroRoute AI Phased Roadmap

Target Hackathon Submission Deadline: **December 6, 2026**

## Phase 0: Workspace Setup, Foundation & Connectivity (Completed)
- **Objectives**:
  - Inspect environment (Python 3.13, Node 24, Git, uv/npm) and initialize Git repository.
  - Establish clean monorepo folder layout (`backend/`, `frontend/`, `scripts/`).
  - Author persistent project documentation (`AGENTS.md`, `PROJECT_SPEC.md`, `IMPLEMENTATION_PLAN.md`, `DEVELOPMENT_STATUS.md`, `ARCHITECTURE.md`, `THIRD_PARTY_NOTICES.md`, `README.md`, `.env.example`, `.gitignore`).
  - Build FastAPI skeleton (`/health`, `/api/v1/health`) and provider-independent async model adapter layer (`OpenAICompatibleAdapter`, `GeminiAdapter`, `OllamaAdapter`, `AdapterRegistry`).
  - Verify live Gemini Free Tier model discovery and connectivity (`gemini-3.5-flash-lite`, `gemini-3-flash-preview`), plus minimal React + TypeScript + Vite connectivity console.
- **Status**: Complete and verified.

## Phase 1: Foundational Computational Components, Estimator, Persistence & Telemetry (Completed)
- **Objectives**:
  - **SQLite Persistence**: Lightweight SQLAlchemy ORM + SQLite WAL/busy_timeout safeguards persisting `inference_runs`, `component_executions`, `documents`, `document_chunks`, and `verification_escalation_events` (reserved for Phase 2).
  - **Registered Allowlisted Component Registry**: Schema-typed computational registry (`ComponentRegistry`) rejecting non-allowlisted component IDs and enforcing per-component timeouts.
  - **Genuine Computational Components**:
    - Safe AST-validated Deterministic Calculator (`tool.calculator`, zero `eval()`/`exec()`).
    - Bounded PDF/TXT Document Ingestion & Chunker (`tool.document_ingestion`, no OCR).
    - Pure-Python Lexical TF-IDF Retrieval Engine (`tool.tfidf_retriever`, explicitly lexical cosine similarity rather than semantic embeddings).
    - Bounded PNG/JPEG Vision Handler (`tool.vision_handler`, Pillow format/dimension validation + `vision` slot).
    - Guarded AI Model Slot Components (`model.lightweight`, `model.advanced`, `model.vision`, `model.verifier` separate verification pass).
  - **Explainable Heuristic Complexity Estimator**: Deterministic rule-based analyzer (`estimator.complexity`) supporting compound capabilities, 5 complexity bands, verification triggers, decision factors, and disclosed limitations.
  - **Telemetry & Reliability**: Separated token accounting (`input`, `output`, `thinking`, `provider_total` + preserved `raw_usage`), separated cost states (`actual_billed_cost_usd`, `estimated_equivalent_cost_usd`, `unknown`), concurrency semaphore, prompt/upload bounds, and bounded transient retries (never retrying HTTP 429).
  - **Phase 1 REST APIs**: Endpoints for components, calculator, document upload/list/detail/retrieve, complexity analysis, vision analysis, and telemetry inspection.
- **Status**: Complete and verified.

## Phase 2: Dynamic DAG Planning, Orchestration, Confidence, Escalation & Optimization (Completed)
- **Objectives**:
  - Implement Dynamic DAG Generator & Strict Pre-Execution DAG Validator (`backend/app/engine/dag.py`) enforcing topological acyclicity, node/depth limits (`NEUROROUTE_MAX_GRAPH_NODES`), and component allowlist validation.
  - Implement Asynchronous DAG Executor (`backend/app/engine/executor.py`) running independent branches concurrently via `asyncio` and aggregating trace telemetry at `POST /api/v1/infer`.
  - Implement Confidence Estimator (`backend/app/engine/confidence.py`) derived from deterministic tool results, retrieval grounding scores, and `model.verifier` outputs.
  - Implement Bounded Escalation Controller (`backend/app/engine/escalation.py`) enforcing `NEUROROUTE_MAX_ESCALATIONS` and recording `verification_escalation_events`.
  - Implement Historical Performance Router (`backend/app/engine/optimizer.py`) querying SQLite telemetry to adaptively tune routing decisions.
- **Exit Gate**: Multi-branch DAGs execute via `/api/v1/infer`; cyclic/invalid graphs rejected; low-confidence runs escalate within bounds; historical metrics influence routing; tests pass.

## Phase 3: Enterprise Observability UI (React Flow, Recharts, shadcn/ui)
- **Objectives**:
  - Integrate shadcn/ui primitives, React Flow (`@xyflow/react`), and Recharts in `frontend/`.
  - Build Inference Workbench: prompt input, image upload, document upload/selector, budget controls, live/completed DAG graph view with per-node latency/status badges.
  - Build Trace & Escalation Inspector: per-node inputs/outputs, confidence breakdown, token/thinking-token and cost ledger.
  - Build Historical Analytics View: Recharts comparing adaptive routing distribution, latency trends, token usage, and escalation rates.
- **Exit Gate**: Interactive UI connected to live FastAPI Phase 1–2 endpoints; Vitest component tests pass.

### Phase 3 Correctness Pass (Completed 2026-12-02)
- Added reason-coded stopping and explicit assurance states.
- Hardened DAG references, edges, timeout/deadline handling, and cancellation telemetry.
- Added stale-verifier protection, complete numeric comparison, safe arithmetic extraction, and JSON-only syntax validation.
- Added feedback deduplication, final-answer attribution, and SQLite safe migration.
- Redacted image base64 from persisted/public workflow metadata.
- Verification: 54 backend tests, 3 frontend tests, and production build passed.

## Phase 4: Benchmark Suite vs Fixed Pipelines, QA & Submission Readiness
- **Lovable UI Integration (Completed; visual approval pending)**:
  - Premium Neural Command Center shell and visual tokens adapted into the existing Vite frontend.
  - Real playground, workflow graph, overview, model registry, history, benchmark empty state, and architecture views.
  - Lovable mock fixtures and TanStack-specific routing are not imported into production.
  - React Flow graph and API integration verified with frontend tests and production build.
- **Phase 4C Final Verification (Completed; merge gated on visual approval)**:
  - Verified all seven app pages at 1440, 1280, 768, and 390 CSS pixels in the integrated browser.
  - Audited safe cleanup candidates, documented removals, and passed complete regression suites.
  - Merge to `main` remains blocked until visual approval is explicitly received.
- **Objectives**:
  - Build reproducible benchmark suite comparing NeuroRoute Adaptive DAG vs Fixed Lightweight and Fixed Advanced baselines across diverse task suites (trivial, math, RAG, vision, compound reasoning).
  - Expose benchmark runner & comparison view in backend + UI with honest trade-off analysis.
  - Run browser-based end-to-end integration verification, full regression suite, security audit, and finalize `README.md` + demo walkthrough before December 6, 2026.
- **Exit Gate**: All tests green, measured benchmark results documented honestly, ready for SpectoV National Hackathon 2026 submission.

## Phase 5A: Benchmark Dataset and Evaluation Engine

### Checkpoint 1: Dataset and Offline Evaluation Engine (Completed)
- Add versioned full and smoke evaluation suites with original arithmetic, factual, document, compound, JSON, and vision cases.
- Include local synthetic source documents and compact vision images; validate dataset shape and referenced assets before use.
- Implement deterministic graders and metric aggregation that preserve missing measurements rather than presenting fabricated zeroes.
- Validate the benchmark layer with focused backend tests and make no provider calls.
- **Observed**: 20 full-suite cases in the required category distribution, 6 smoke cases, and 7 focused tests passing. No benchmark executions or comparative results are claimed.

### Checkpoint 2: Execution Integration (Completed 2026-12-03)
- Added fixed-lightweight and fixed-advanced adapter pipelines plus the actual adaptive inference orchestrator, using equivalent original document sources and explicit unsupported-vision outcomes where required.
- Added sequential deterministic execution, unique sessions, version/config/model recording, monotonic per-pair latency, call/attempt/token/cost fields, objective grading, partial persistence, incremental aggregates, and JSON/CSV exports.
- Added a benchmark-specific SQLite store, separate from application documents and inference records; startup migrations are idempotent and application DB initialization does not create benchmark tables.
- Enforced logical-call reservations, case/session timeouts, configurable pacing, bounded provider attempts, cooperative cancellation, terminal HTTP 429 handling, partial resume without duplicate pairs, and recovery of interrupted in-flight pairs without reissuing them.
- Added `/api/v1/benchmarks` dataset, dry-run, start, progress, history, results, cancellation, resume, and export APIs. See `docs/BENCHMARK_RUN_GUIDE.md`.
- Focused mocked-provider suite: 15 passed, 1 existing Starlette/httpx deprecation warning. The smoke dry-run test plans 18 pairs and estimates 16 model calls with a configured vision slot and a maximum permitted cap of 23; it asserts that no provider requests are made. These are planning/test facts, not measured benchmark results.
- No live Gemini requests or live benchmark sessions were performed. Multi-worker execution coordination remains unsupported.

### Checkpoint 3: Benchmark Lab Frontend Integration (Completed 2026-12-03)
- Connected the existing Benchmark Lab to dataset, dry-run, session, progress, result, cancel, resume, and export endpoints without redesigning unrelated pages.
- Added smoke/full selection, category breakdown, resource controls, no-call estimates, deliberate live-run confirmation, bounded session polling, responsive comparisons/charts, partial coverage and per-case inspection.
- Verified with mocked frontend tests, the complete backend suite, browser dry-run at desktop/tablet/mobile sizes, TypeScript, and a production build. No live model requests or benchmark sessions were made.
- **Exit Gate**: Complete for the implementation/integration scope. Phase 5B live benchmark execution remains a separate explicit-approval gate; no comparative measurements are claimed.
