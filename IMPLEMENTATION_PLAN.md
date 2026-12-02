# IMPLEMENTATION_PLAN.md — NeuroRoute AI Phased Roadmap

Target Hackathon Submission Deadline: **December 6, 2026**

## Phase 0: Workspace Setup, Foundation & Connectivity (Current Phase)
- **Objectives**:
  - Inspect environment (Python 3.13, Node 24, Git, uv/npm) and initialize Git repository.
  - Establish clean monorepo folder layout (`backend/`, `frontend/`, `scripts/`).
  - Author all persistent project documentation (`AGENTS.md`, `PROJECT_SPEC.md`, `IMPLEMENTATION_PLAN.md`, `DEVELOPMENT_STATUS.md`, `ARCHITECTURE.md`, `THIRD_PARTY_NOTICES.md`, `README.md`, `.env.example`, `.gitignore`).
  - Build FastAPI skeleton with health endpoints (`/health`, `/api/v1/health`).
  - Build provider-independent async AI adapter interface (`OpenAICompatibleAdapter`, `GeminiAdapter`, `OllamaAdapter`) and `AdapterRegistry`.
  - Expose model status & real connectivity test endpoints (`/api/v1/models/status`, `/api/v1/models/test-connectivity`).
  - Initialize minimal React + Vite + TypeScript + Tailwind CSS frontend proving live backend health and model connectivity checks.
  - Write and run initial Pytest and Vitest suites; verify both servers start and communicate.
- **Exit Gate**: Health + connectivity endpoints tested, both apps run on localhost, tests pass, `DEVELOPMENT_STATUS.md` updated.

## Phase 1: Core Inference Engine, Tools, DAG Builder & SQLite Telemetry
- **Objectives**:
  - Add SQLite + SQLAlchemy models and session management (`runs`, `node_executions`, `knowledge_documents`).
  - Implement Complexity & Modality Estimator (`backend/app/engine/estimator.py`).
  - Implement Registered Tools:
    - Safe AST Deterministic Calculator (`backend/app/tools/calculator.py`).
    - Lightweight TF-IDF Document Retriever (`backend/app/tools/retriever.py`) with document ingestion API.
    - Multimodal Vision input preparation (`backend/app/tools/vision.py`).
  - Implement Dynamic DAG Generator & Strict DAG Validator (`backend/app/engine/dag.py`).
  - Implement Async DAG Executor (`backend/app/engine/executor.py`) supporting parallel independent branches via `asyncio`, per-node timeouts, token/cost tracking, and `/api/v1/infer`.
- **Exit Gate**: Multi-branch DAGs execute end-to-end; invalid/cyclic graphs rejected; traces persisted in SQLite; Pytest coverage for tools, validator, and executor.

## Phase 2: Confidence Estimation, Verifier, Bounded Escalation & Adaptive Router
- **Objectives**:
  - Implement Task-Specific Verifier node (`backend/app/engine/verifier.py`) checking arithmetic consistency, retrieval grounding, or constraint adherence.
  - Implement Confidence Estimator (`backend/app/engine/confidence.py`) aggregating observable execution signals.
  - Implement Bounded Escalation Controller (`backend/app/engine/escalation.py`) enforcing `NEUROROUTE_MAX_ESCALATIONS` and tracking escalation diffs.
  - Implement Historical Performance Router (`backend/app/engine/optimizer.py`) querying SQLite metrics to refine complexity thresholds and model slot selection over time.
- **Exit Gate**: Low-confidence runs automatically escalate within bounds; historical metrics visibly influence routing decisions; unit/integration tests pass.

## Phase 3: Enterprise Observability UI (React Flow, Recharts, shadcn/ui)
- **Objectives**:
  - Integrate shadcn/ui primitives, React Flow (`@xyflow/react`), and Recharts in `frontend/`.
  - Build Inference Workbench: prompt input, image upload, knowledge base selector, budget slider, live/completed DAG graph view with node latency/status badges.
  - Build Trace & Escalation Inspector: per-node inputs/outputs, confidence breakdown, cost & latency ledger.
  - Build Historical Analytics View: Recharts comparing adaptive routing distribution, cost savings, latency trends, and escalation rates.
- **Exit Gate**: Full interactive UI connected to live FastAPI endpoints; Vitest component tests pass.

## Phase 4: Benchmark Suite vs Fixed Pipelines, QA & Submission Readiness
- **Objectives**:
  - Build reproducible benchmark suite comparing NeuroRoute Adaptive DAG vs Fixed Lightweight and Fixed Advanced baselines across diverse task suites (trivial, math, RAG, vision, complex reasoning).
  - Expose benchmark trigger & comparison view in backend + UI with honest trade-off analysis.
  - Run browser-based end-to-end integration verification, full regression suite, security audit (`.env`, untrusted input bounds, DAG validation), and finalize `README.md` + demo walkthrough.
- **Exit Gate**: All tests green, measured benchmark results documented honestly, ready for SpectoV National Hackathon 2026 submission.
