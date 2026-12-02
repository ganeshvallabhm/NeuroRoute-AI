# AGENTS.md — Persistent Engineering Rules for NeuroRoute AI

This file defines mandatory project requirements, constraints, architecture rules, and conventions for all human and AI coding sessions working on **NeuroRoute AI** (SpectoV National Hackathon 2026 — Track: Artificial Intelligence, Problem Statement ID: **SNH-AI-02**).

## 1. Project Identity & Core Mission

- **Project Name**: NeuroRoute AI
- **Problem Title**: Self-Optimizing AI Inference Architecture
- **Core Pipeline**:
  `Input -> Complexity Estimator -> Model/Tool Graph Generation -> Execution -> Confidence Check -> Escalation/Termination`
- **Core Differentiator**: NeuroRoute must dynamically construct, validate, and execute directed acyclic computational graphs (DAGs) of models, retrievers, deterministic tools, and verifiers—not merely route to a static chatbot endpoint.
- **Required Deliverables**:
  1. At least three genuine computational components or models (e.g., lightweight model, advanced/vision model, TF-IDF retriever, safe deterministic calculator, task verifier).
  2. Dynamic routing based on input complexity, modality, tool needs, and historical performance.
  3. Confidence estimation derived from observable execution and verification signals.
  4. Real cost and latency tracking.
  5. Automatic bounded escalation on low confidence or verification failure.
  6. Measurable benchmark comparison and honest trade-off analysis against fixed pipelines.

## 2. Target Environment & Resource Constraints

- **OS**: Windows (PowerShell / local dev).
- **Memory Budget**: ~8 GB RAM total. Keep dependencies lightweight; do NOT introduce heavy local ML frameworks (e.g., PyTorch, large local transformer weights, heavy vector DBs) unless strictly optional and tested within RAM limits.
- **Cost Constraint**: Free and open-source stack; free-tier APIs (Groq, Google Gemini, OpenRouter) or optional local Ollama.
- **Backend Stack**: Python 3.13, FastAPI, Pydantic v2, `asyncio`, `httpx`, SQLite (via SQLAlchemy in Phase 1+).
- **Frontend Stack**: React, Vite, TypeScript, Tailwind CSS (plus shadcn/ui, React Flow, Recharts in UI phases).
- **Testing Stack**: Pytest (backend), Vitest + React Testing Library (frontend), browser-based integration verification.

## 3. Non-Negotiable Engineering & Security Rules

1. **Zero Fabrication**: NEVER fabricate model responses, token counts, costs, latency measurements, confidence scores, verification results, or execution traces. When a provider is unconfigured or unreachable, report that exact status honestly.
2. **No Hardcoded Credentials**: NEVER commit or hardcode API keys, tokens, or secrets. Use environment variables loaded from `.env` (gitignored) and document every variable in `.env.example`.
3. **No Arbitrary Code Execution**: NEVER execute user-supplied code or LLM-generated Python/shell code via `eval()`, `exec()`, or subprocesses. Use an explicit AST-validated safe arithmetic/math evaluator for the calculator tool.
4. **DAG Validation Before Execution**: Every dynamically generated execution graph MUST be validated before running:
   - Must be a valid DAG (cycle detection via topological sort).
   - Must respect `NEUROROUTE_MAX_GRAPH_NODES` and depth limits.
   - Must reference ONLY registered computational components/tools and configured model slots.
   - Node input bindings must reference valid upstream nodes or request inputs.
5. **Tool Allowlist & SSRF Prevention**: Permit ONLY registered tools. Never let untrusted API request bodies specify arbitrary internal/external target URLs or arbitrary environment variable names to read secrets from.
6. **Bounded Execution**: Enforce async timeouts (`NEUROROUTE_REQUEST_TIMEOUT_SECONDS`), graph node caps, and bounded escalation attempts (`NEUROROUTE_MAX_ESCALATIONS`).
7. **Untrusted Inputs & Outputs**: Treat uploaded files, retrieved documents, and model outputs as untrusted data. Enforce file size/type limits and sanitize rendered content.
8. **Preserve Working Functionality**: Do not break verified endpoints, schemas, or passing tests when adding new phases.
9. **Workspace Boundary**: Do not modify files outside the project workspace (`NeuroRoute-AI`).
10. **Meaningful Git History & Disclosures**: Make clean, scoped commits and update `THIRD_PARTY_NOTICES.md` whenever adding dependencies, models, or datasets.

## 4. Coding Conventions

### Backend (Python)
- Keep backend code inside `backend/app/` and tests inside `backend/tests/`.
- Use `backend/.venv` for all Python execution and testing (`backend\.venv\Scripts\python.exe`).
- Prefer small, single-purpose modules with clear Pydantic schemas and docstrings on public classes/functions.
- All model provider integrations MUST inherit from `BaseModelAdapter` in `backend/app/adapters/base.py`.
- Keep all async I/O non-blocking (`httpx.AsyncClient`, `asyncio.gather` for independent DAG branches).
- Avoid duplicating adapter request/error logic—extract shared helpers cleanly.

### Frontend (TypeScript / React)
- Keep frontend code inside `frontend/src/`.
- Use TypeScript strict mode (`strict: true`); avoid `any`.
- Keep API access centralized in `frontend/src/lib/api.ts` using typed DTOs matching backend Pydantic schemas.
- Do not hardcode secrets; only use `VITE_*` variables for non-secret client config (like `VITE_API_BASE_URL`).

## 5. Session Workflow Checklist for AI Agents

At the start of any coding session:
1. Read `AGENTS.md` and `DEVELOPMENT_STATUS.md` to understand current phase, verified tests, and known gaps.
2. Inspect relevant files before editing; never assume implementation details from memory.

During implementation:
3. Follow the phased plan in `IMPLEMENTATION_PLAN.md`.
4. Add unit/integration tests for every new capability (`pytest` and `vitest`).
5. Run automated tests and verify both backend and frontend actually start and pass checks.

At the end of every completed phase:
6. Update `DEVELOPMENT_STATUS.md` with completed tasks, incomplete tasks, exact observed test outputs, known issues, and next steps.
7. Update `THIRD_PARTY_NOTICES.md` if new libraries, models, or assets were added.
8. Commit verified changes with clear commit messages.

## 6. Acceptance Criteria Baseline (Must Always Hold)

- Backend starts cleanly with `uvicorn app.main:app` and serves `/api/v1/health`.
- Frontend builds and starts cleanly with Vite and can reach the backend health endpoint.
- All `pytest` and `vitest` test suites pass without skipped assertions.
- `.env.example` documents all config keys; zero credentials exist in tracked files.
- Every module remains clear enough for the solo developer to explain end-to-end in a hackathon technical review.
