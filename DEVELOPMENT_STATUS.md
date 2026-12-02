# DEVELOPMENT_STATUS.md — Live Project Progress Log

**Last Updated**: 2026-12-02 (Phase 2 completed)
**Current Phase**: Phase 2 — Dynamic DAG Planning, Verification, Escalation, Optimizer & Playground (**Complete — Ready for Phase 3**)

---

## Phase 2 Checklist

### Completed
- [x] **Baseline & Security**: Verified clean Git state at `740ca24`, `.env` ignored, `.env.example` placeholder-only, and baseline `39` Pytest tests passing.
- [x] **Phase 2 Schemas & DB**: Added `app/schemas/infer.py`, `WorkflowRunDetail`, `RoutingFeedbackStat`, and `InferenceFeedback` tables in SQLite.
- [x] **Compositional DAG Planner & Validator**: Implemented `WorkflowPlanner` and `validate_workflow_graph` (Kahn's topological cycle detection, allowlist, output bindings, node caps) in `app/engine/dag.py`.
- [x] **Async DAG Executor & Budget Controller**: Implemented `AsyncDAGExecutor` (`app/engine/executor.py`) with parallel independent branches, skipped-dependency propagation, and atomic `BudgetController` reservations (`app/engine/budget.py`).
- [x] **Task-Specific Verification, Confidence & Bounded Escalation**: Implemented `verification.py`, `confidence.py` (explicitly heuristic), and `orchestrator.py` bounded escalation loop.
- [x] **Historical Routing Optimizer**: Implemented `RoutingOptimizer` (`app/engine/optimizer.py`) adjusting eligible model choices after `>= 5` labeled samples without bypassing required tools/verification.
- [x] **Phase 2 APIs & Minimal Playground**: Added `POST /api/v1/infer`, `GET /api/v1/infer/{run_id}/workflow`, `POST /api/v1/feedback`, `GET /api/v1/routing/policy`, and `InferencePlayground.tsx` in the React frontend.
- [x] **Automated Tests & Live Scenarios**: `46 passed` (Pytest), `3 passed` (Vitest), Vite/TS build passed, and live Scenarios A–G verified.

---

## Observed Automated Test Results (Phase 2)

- **Backend Pytest** (`backend\.venv\Scripts\python.exe -m pytest -v`):
  - **Result**: `46 passed, 1 warning in 3.10s` (0 failed, 0 skipped).
- **Frontend Vitest & Build** (`npm --prefix frontend test; npm --prefix frontend run build`):
  - **Vitest**: `1 passed (1)`, `3 passed (3)` in `4.08s`.
  - **Vite/TS Build**: `tsc -b && vite build` succeeded (`31 modules transformed`, `1.16s`).

## Observed Live Demonstration Results (Scenarios A–G)

- **Scenario A (`Calculate 247 * 36`)**: `"8892"`, `0` model calls, `["tool.calculator"]`, `confidence: "high"`.
- **Scenario B (`What is the capital of France?`)**: `"The capital of France is **Paris**."`, `362` tokens, `4823.64 ms`.
- **Scenario C (Document-grounded)**: `"According to the provided document, the maximum escalation attempts is 2."`, `1` citation, `citation_lexical_grounding` verified.
- **Scenario D (Compound Doc + Math)**: `"Based on the NeuroRoute Phase 2 Policy, the standard workstation batch license fee is 36 USD per seat. For 247 seats, the total cost is **8,892 USD**."` (composed `tool.tfidf_retriever`, `tool.calculator`, `model.advanced`, `model.verifier`).
- **Scenario F (Insufficient Budget `max_model_calls=0`)**: `status: "budget_exhausted"`, `"Terminated cleanly due to computational budget limit."`.
- **Scenario G (Vision 4x4 green PNG)**: `"Green"`, `["tool.vision_handler"]`, `status: "completed"`.

## Live URLs & Demo Guide

- **Frontend Playground**: `http://127.0.0.1:5173/`
- **Backend Health**: `http://127.0.0.1:8000/api/v1/health`
- **Backend OpenAPI Docs**: `http://127.0.0.1:8000/docs`
- **Manual Demo Guide**: [docs/PHASE2_DEMO_GUIDE.md](./docs/PHASE2_DEMO_GUIDE.md)

## Known Limitations

- `verifier` and `advanced` slots share `gemini-3-flash-preview` on Free Tier; model agreement is heuristic, not independent cross-model proof.
- Exact-string arithmetic check (`"8892" in answer`) does not strip thousands-separator commas (`"8,892"`), which can trigger an extra escalation pass.
- Chrome DevTools remote debugging was unavailable on the host; browser UI was verified via Vitest + live HTTP checks.

## Readiness for Phase 3

**Ready for Phase 3 (Enterprise Observability UI & Benchmark Preparation).**
