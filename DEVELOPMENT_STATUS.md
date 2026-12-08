# DEVELOPMENT_STATUS.md — Live Project Progress Log

**Last Updated**: 2026-12-08 (Phase 12 Final Live Validation, Release `v2.0.0-snh26`, and Hackathon Handover complete)
**Current Phase**: Phase 12 — Final Live Validation & Release `v2.0.0-snh26` (**Plan A `8/10` + `af7d62d5e302` `2/10` = `10/10` authorized external Gemini calls; `136/136` Pytest, `21/21` Vitest, `tsc -b` + `vite build`, `14/14` Chrome CDP viewport checks; preserved `v1.0.0-snh26` and `v1.1.0-snh26` intact**)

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
- Corrected during Phase 3: arithmetic verification now compares complete numeric values and accepts formatted `8,892` for `8892`.
- Superseded: Chrome DevTools remote debugging was unavailable during an earlier review. Phase 4C used the integrated browser for page and viewport checks.

## Readiness for Phase 3

**Phase 3 correction pass completed.**

## Phase 3 Observed Verification Results

- Backend Pytest: `61 passed, 1 warning in 3.77s`.
- Frontend Vitest: `1 test file passed, 3 tests passed`.
- Frontend production build: `tsc -b && vite build` passed; 31 modules transformed.
- Simple factual regression: mocked capital-of-France request used exactly one model call and zero escalation events, with `assurance_state="unverified"`.
- Arithmetic regressions: standalone `247*36`, `(2+3)*4`, `12*(3+4)`, `sqrt(16)+2`, and `1,000*3` passed; numeric verification accepted `8,892` for `8892` and rejected `18892` and `8892.5`.
- Duplicate feedback: concurrent duplicate submissions are protected by a unique SQLite index and return conflict.
- Existing database migration: startup deduplicates legacy feedback by `run_id`, then creates `uq_inference_feedback_run_id`.
- Raw vision image base64 is redacted in persisted and returned workflow metadata.
- Missing evidence now takes precedence over verifier-failure status and always returns abstention text.
- Server 500 and 503 model failures may escalate to the advanced slot once; HTTP 429/quota failures stop without repeated escalation.
- Vision calls use model-call accounting because `VisionHandlerComponent.uses_llm=True`.
- No real provider calls are made by automated tests; provider transport mocks and isolated in-memory SQLite databases are used.

## Phase 3 Findings Status

- Corrected: task-aware stopping, assurance states, DAG edge/reference validation, per-node/global deadline handling, stale verifier isolation, complete numeric verification, JSON-format-only syntax checks, explicit document intent, feedback deduplication and final-answer attribution.
- Remaining: no real benchmark has been executed, so no adaptive performance improvement is claimed. Provider-side free-tier billing and independent cross-model verifier independence remain explicitly disclosed limitations.

## Phase 4 Lovable UI Integration

- Integration branch: `feature/lovable-ui-integration`.
- Baseline: backend 61 Pytest tests, frontend 3 Vitest tests, and production build passed before integration.
- Lovable source audited at `C:\Users\GANESH VALLABH M\Downloads\neural-command-center-main\neural-command-center-main`.
- Lovable is TanStack Start/SSR-oriented; the original project is plain Vite React. The design was transferred into the existing Vite application instead of replacing the application.
- Added a cohesive premium shell, real inference playground, workflow graph, overview, model registry, execution history, benchmark empty state, and architecture page.
- React Flow and Lovable visual styles are integrated. Mock inference fixtures are not used in production execution.
- Final observed frontend: 4 Vitest tests passed.
- Final observed production build passed with lazy-loaded workflow graph chunks.
- Full backend suite remains at 61 passed.
- No benchmark measurements are claimed.

## Phase 4B Lovable Fidelity and Reliability Pass

- Restored Lovable-compatible native control styling for buttons, budget controls, file uploads, selects, and status surfaces.
- Restored the premium architecture diagram, three-column benchmark pipeline, expanded overview telemetry grid, and Lovable workflow node presentation.
- Fixed the Overview optional telemetry crash for missing or partial `cost_coverage` data.
- Added explicit timeout and parent-cancellation classification in the shared API client.
- Added fresh connectivity probe cancellation lifecycle and navigation cleanup.
- Added empty workflow-node handling so the graph displays a real empty state instead of an unlabeled canvas.
- Final observed frontend: `5 passed` Vitest tests.
- Final observed production build: `tsc -b && vite build` passed; 2237 modules transformed.

## Phase 4C Final Verification and Cleanup

- Verified all seven pages at viewport widths `1440`, `1280`, `768`, and `390` pixels: 28 page/viewport checks passed with no horizontal document overflow or uncaught page errors.
- Browser interactions verified: example preset fills the query, execution budget opens with four controls, theme toggles, styled upload controls and run button render, live Workflow Explorer shows a labeled calculator node, and React Flow attribution is visible.
- Error recovery verified in-browser using a QA-only intercepted HTTP 503 for component data: the failure remained visible and the Model Registry loaded after returning to the route. No production code uses the injected response.
- Deterministic inference regression: the existing mocked-provider backend test confirms `Calculate 247 * 36` returns `8892`, completes with `0` model calls, and creates a calculator-only workflow. No real Gemini request was made for this check.
- Final backend Pytest: `61 passed, 1 warning in 3.31s`; the warning is a Starlette `TestClient`/httpx deprecation notice.
- Final frontend Vitest: `1 test file passed, 5 tests passed`.
- Final frontend production build: `tsc -b && vite build` succeeded; 2237 modules transformed.
- Cleanup removed the unused legacy `frontend/src/components/InferencePlayground.tsx`, removed the duplicate Tailwind CSS entry import, and removed unreferenced legacy architecture/simulated-badge CSS selectors. See [docs/CLEANUP_REPORT.md](./docs/CLEANUP_REPORT.md).
- Databases, local credentials, review archives/packages, tests, lockfiles, backend code, and Git history were preserved. No new dependencies were introduced.
- Backend and Vite servers are running at the local URLs listed above. No benchmark was run; no benchmark metrics are claimed.
- Git integration remains blocked on explicit visual approval. The integration branch has not been merged or pushed to `main`.

## Phase 5A — Benchmark Dataset and Evaluation Engine

### Checkpoint 1: Dataset and Offline Evaluation Engine

- Added versioned `1.0.0` full evaluation dataset with 20 original cases: 5 arithmetic, 4 factual, 4 document-grounded, 3 compound reasoning, 2 JSON, and 2 vision.
- Added a separate six-case smoke dataset with one case per category. Both suites validate case identifiers, grading requirements, category counts, and local asset paths before use.
- Added four original synthetic text documents and two generated 48x48 PNG test images. The assets are small, local, and do not require provider access.
- Added offline objective grading for normalized numeric values, accepted factual answers, document evidence phrases, compound numeric/evidence checks, exact JSON structures, and labeled vision answers. Failed execution states and missing answers cannot score as correct.
- Added aggregate accuracy, completion rate, median and nearest-rank P95 latency, model-call and token totals, and model-call cost coverage. Missing telemetry remains `null` at aggregate level where a complete total cannot be supported; coverage counts are provided.
- Added backend tests for suite counts/assets, invalid case definitions, all grading categories, incorrect/missing evidence, malformed JSON, failed executions, percentile aggregation, and missing telemetry.
- Focused test result: `7 passed` (backend `.venv`; no skipped tests).
- Full backend regression: `68 passed, 1 warning in 3.50s`; warning is the existing Starlette `TestClient`/httpx deprecation notice. No tests were skipped.
- No real Gemini calls were made; benchmark cases were not executed and no performance results are claimed. Frontend suites/build were not rerun because no frontend code changed.
- No dependencies, production APIs, database tables, frontend files, or model configuration changed. `THIRD_PARTY_NOTICES.md` required no change.

### Checkpoint 1 Readiness (Historical)

Checkpoint 1 was ready for execution integration. The following Checkpoint 2 section supersedes its statement that execution integration remained unimplemented.

### Checkpoint 2: Execution Engine, Persistence, and API Integration

- Implemented fixed-lightweight and fixed-advanced adapter pipelines and integrated the actual adaptive inference orchestrator. Fixed pipelines receive the full synthetic source text; adaptive receives the isolated indexed document collection. Text-only fixed pipelines and an unconfigured adaptive vision slot report unsupported explicitly.
- Added deterministic sequential execution across case/pipeline pairs, unique session IDs, dataset/config/model slot recording, monotonic pair latency, objective grading, actual logical calls and HTTP attempts, provider token/cost metadata, and per-pipeline aggregates. Missing values remain unknown rather than being fabricated.
- Added a benchmark-specific SQLite database, idempotent schema updates, immediate per-pair result persistence, unique result constraints, JSON/CSV exports, cumulative resume, and process-interruption recovery that records an active pair as unknown instead of reissuing it.
- Added application-enforced limits for total logical model calls, session duration, per-pair timeout, configured provider attempt count, pacing, single active session, and cooperative cancellation. HTTP 429 stops without retry and cannot be resumed. Provider-side quota, billing, and work after client timeout remain best-effort.
- Added endpoints under `/api/v1/benchmarks`: `GET /datasets`, `POST /dry-run`, `POST /sessions`, `GET /sessions`, `GET /sessions/{session_id}` (progress), `GET /sessions/{session_id}/results`, `POST /sessions/{session_id}/cancel`, `POST /sessions/{session_id}/resume`, `GET /sessions/{session_id}/export.json`, and `GET /sessions/{session_id}/export.csv`. Payload examples and lifecycle guidance are in [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md); evaluation rules are in [docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md).
- Smoke dry-run automated check: 6 cases × 3 pipelines = 18 pairs; with all required test slots configured, estimated logical calls = 16 and maximum permitted calls = 23. Dry-run asserted zero provider requests. These are configuration-dependent planning/test values, not benchmark measurements.
- Focused benchmark suite: `17 passed, 1 warning in 9.17s` (the existing Starlette `TestClient`/httpx deprecation warning).
- Full backend Pytest: `78 passed, 1 warning in 10.38s`; the warning is the existing Starlette `TestClient`/httpx deprecation notice. No tests were skipped.
- No live Gemini requests, live benchmark sessions, frontend changes, new dependencies, or third-party assets were used. Mock-provider test results are not exposed as actual benchmark results. Multi-worker session coordination is not supported or verified.

### Checkpoint 2 Readiness (Historical)

Checkpoint 2 was ready for frontend integration. This historical status is superseded by the completed Checkpoint 3 below. Live comparative benchmarking remained separately gated.

### Checkpoint 3: Benchmark Lab Frontend Integration and Verification

- Replaced the Benchmark Lab placeholder with the existing `/api/v1/benchmarks` client integration: suite discovery, smoke/full dataset selection, category counts, validated resource controls, provider-free dry run, previous sessions, live start confirmation, progress polling, cancellation, resume, result inspection, and JSON/CSV downloads.
- Session polling is abortable on navigation, stops on terminal status, backs off after failures, pauses after five consecutive failures, and exposes a manual retry. Duplicate start requests are locked; a benchmark cannot start without an up-to-date dry run and explicit user confirmation.
- Added same-case three-pipeline comparison and responsive CSS/SVG-style bar charts for accuracy, latency, model calls, and provider token totals, plus category and outcome breakdowns. Incomplete telemetry and costs remain unavailable; unmatched cases are excluded; charts stay empty until measured results exist.
- Added searchable case results and a detail drawer. The UI explicitly notes that expected answer keys and workflow-trace links are not exposed by the current results API.
- Added focused UI tests for dry-run estimates, no automatic start, deliberate start confirmation, real persisted-result rendering, unknown metrics, and export links. Test providers and response fixtures are used only in automated tests.
- Browser verification at 1440, 1280, 768, and 390 CSS pixels found no horizontal overflow. The smoke dry run returned 18 case/pipeline pairs, 16 estimated logical model calls, and a maximum permitted cap of 23 for the observed local model configuration. The browser request log showed only `POST /api/v1/benchmarks/dry-run`; no session start or model inference was issued. The page showed empty result charts and no existing sessions.
- Final focused benchmark API verification: `10 passed, 1 warning in 12.89s`. Final full backend Pytest: `78 passed, 1 warning in 14.06s`. The warning remains the Starlette `TestClient`/httpx deprecation notice.
- Final frontend Vitest: `8 passed` in one test file. TypeScript check and Vite production build passed (`2237 modules transformed`). No dependencies were added and no provider requests or benchmark sessions were created.
- Browser verification used isolated in-memory application and benchmark databases. Temporary development servers were stopped after verification.

### Checkpoint 3 Readiness

**Phase 5A Checkpoints 1–3 are implemented and verified.** Ready for Phase 5B only after approval to perform a live smoke benchmark. No live benchmark has been run; dry-run estimates are not measured results.

### Checkpoint 3 Recovery and Final Verification (2026-12-03)

- Recovered on `feature/lovable-ui-integration` at base commit `9faccd99a5c900ed1d5e9eced1b3a74b4d651060`. The interrupted worktree already contained the Checkpoint 3 UI, typed benchmark API client, progress/token telemetry schema and persistence changes, tests, and docs; no phase restart was needed.
- Confirmed all required Benchmark Lab behavior is implemented: smoke/full dataset selection, bounded resource controls, provider-free estimates, explicit live-start acknowledgement, bounded/pauseable progress refresh, cancellation and eligible resume, matched three-pipeline comparisons, accuracy/latency/calls/tokens/cost coverage, per-case records, and JSON/CSV exports. Unknown metrics remain unavailable.
- Focused backend benchmark API checks: `2 passed, 8 deselected, 1 warning in 4.33s`. Focused Benchmark Lab UI checks: `2 passed, 6 skipped by the name filter` (the skip count is selection, not skipped assertions).
- Full backend Pytest: `78 passed, 1 warning in 21.52s`. The warning is the existing Starlette `TestClient`/httpx deprecation notice. No tests were skipped.
- Full frontend Vitest: `1 test file passed, 8 tests passed` in `12.31s`. Production build and TypeScript check (`tsc -b && vite build`) passed; 2237 modules transformed and build completed in `14.92s`.
- Mocked six-case dry-run assertion: `18` case/pipeline pairs, `16` estimated logical model calls, maximum permitted calls `23`, and `no_provider_requests_made=true`. This was a test-only provider configuration; it is a planning estimate, not a measured benchmark. No live benchmark, Gemini request, or provider inference was started.
- Cleanup review found no additional demonstrably unnecessary files. The existing removed-component/style cleanup remains documented in [docs/CLEANUP_REPORT.md](./docs/CLEANUP_REPORT.md); this recovery removed no source files. Tracked-file review found no databases, local credentials, build output, or dependency folders. The local `.env`, databases, and WAL/SHM files were preserved and ignored.
- No new browser verification was performed during recovery. The earlier Checkpoint 3 record above documents the prior viewport checks; no new browser claim is made here. No NeuroRoute process/listener was running on ports 8000/5173 after validation. An unrelated Node process for another project was left untouched.
- Remaining limitations: no live comparative measurements; provider quota, billing, and work after client timeout are provider-controlled; quota-exhausted sessions cannot resume; benchmark execution is single-process and multiple API workers are unsupported/unverified; benchmark answer keys and workflow-trace links are not exposed by the API.
- Recovery source commit: `9faccd99a5c900ed1d5e9eced1b3a74b4d651060`.
- Verified Checkpoint 3 implementation commit: `77020ce` (`feat(benchmark): integrate Benchmark Lab UI`).

#### If interrupted again

1. Run `git status --short --branch` and `git --no-pager log -5 --oneline --decorate`; preserve any existing modifications.
2. Read this section and [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md). Do not restart prior phases or run a benchmark automatically.
3. If code changed after this verification, run focused benchmark checks followed by the backend, frontend, and build commands from `README.md`. These suites were already run once for the current recovered code.
4. Confirm no NeuroRoute servers were left running on ports 8000 and 5173 before starting replacements. Do not stop unrelated project processes.
5. Continue only with explicitly approved Phase 5B live benchmarking; no provider request is needed to resume the implementation work.

### Antigravity Handover, Connectivity Repair, and Verification (2026-12-04)

- **Handover Recovery**: Resumed on `feature/lovable-ui-integration` from commit `da8b3dab297c5e8a18faa97f29a3b3fd20cea254` and preserved the interrupted Copilot workspace additions/modifications (`.gitignore` `.neuroroute-dev/`, `README.md` launcher docs, `backend/app/core/config.py` `Phase 5A: Benchmark Lab and Adaptive Inference`, `backend/app/main.py` `/` and `/favicon.ico`, `backend/tests/test_health.py`, `frontend/index.html`, `frontend/public/favicon.svg`, `scripts/start-dev.ps1`, and `scripts/stop-dev.ps1`). Removed stale exited `.neuroroute-dev/launcher.json` state via `scripts/stop-dev.ps1`.
- **Connectivity & Status Root Causes Fixed**:
  - Sidebar footer in `frontend/src/App.tsx` previously hardcoded `"Live backend connected"` and a green status dot without calling `/api/v1/health`; added real periodic/on-mount `/api/v1/health` probing and honest `checking` / `connected` / `degraded` / `unreachable` states (`status-indicator--muted`, `--preview`, `--error`), plus synced live status badge in `InferencePage`.
  - `OverviewPage` previously left the `Backend` tile stuck on `"Checking"` (with green accent) when `/api/v1/health` failed, conflated failed requests with `"No execution activity"`, lacked a manual retry control, and did not guard aborted effects before setting partial results. Added per-source failure tracking, `Offline` / `DEGRADED` tile states, `"Execution activity unavailable"` vs `"No execution activity"` separation, abort guards, and a `Refresh` button.
  - `frontend/src/lib/api.ts` now handles cross-realm `AbortError` objects and optional `database_ready`/`registered_components` health fields; `frontend/vite.config.ts` sets `envDir: ".."` so Vite loads `VITE_*` variables from root `.env`; `backend/app/schemas/phase1.py` exposes `cost_coverage` and `usage_missing_count` already produced by `TelemetryService.get_summary()`.
  - `scripts/start-dev.ps1` now starts `uvicorn` from `$RepoRoot` with `--app-dir backend` (matching `README.md` and `docs/BENCHMARK_RUN_GUIDE.md` so relative `./neuroroute.db` and `./neuroroute_benchmarks.db` stay consistent), verifies `$health.status -eq "ok"`, and preserves existing live tracked services in `.neuroroute-dev/launcher.json`; `scripts/stop-dev.ps1` checks `Get-Process` before `Get-CimInstance` so exited PIDs clean up without WMI calls.
- **Automated Regression Results**:
  - Backend Pytest (`cd backend; .\.venv\Scripts\python.exe -m pytest -v`): `78 passed, 1 warning in 17.13s` (mocked transports and isolated test databases; existing Starlette `TestClient`/httpx deprecation warning).
  - Frontend TypeScript (`npm --prefix frontend run typecheck`): passed (`tsc -b`).
  - Frontend Vitest (`npm --prefix frontend test`): `1 test file passed, 10 passed` in `10.51s`.
  - Frontend Production Build (`npm --prefix frontend run build`): passed (`2237 modules transformed`, built in `8.61s`).
- **Live Local API, Calculator & Benchmark Dry-Run Checks**:
  - Verified live responses (`200`) and `http://127.0.0.1:5173` CORS headers on `/`, `/api/v1/health` (`status: "ok"`, `configured_slots: 4/4`, `database_ready: true`, `registered_components: 9`), `/api/v1/telemetry/summary`, `/api/v1/models/status`, `/api/v1/routing/policy`, `/api/v1/telemetry/runs`, `/api/v1/components`, `/api/v1/benchmarks/datasets`, `/docs`, and frontend `/` + `/favicon.svg`.
  - Executed deterministic calculator (`POST /api/v1/infer` with `"Calculate 247 * 36."`): returned `final_answer: "8892"`, `model_calls: 0`, `execution_status: "completed"`, `answer_assurance: "verified"`, workflow node `["tool.calculator"]`.
  - Verified provider-free smoke dry-run (`POST /api/v1/benchmarks/dry-run`, `suite: "smoke"`, `max_model_calls: 23`): `6` cases, `18` execution pairs, `16` estimated logical calls (`fixed_lightweight`: 5 with `smoke-vision` unsupported; `fixed_advanced`: 5 with `smoke-vision` unsupported; `adaptive`: 6 with 0 unsupported), `no_provider_requests_made: true`. No live Gemini benchmarks or external LLM probes were executed.
- **Browser Visual Verification Status**: Blocked/unavailable in this session because Chrome remote debugging (`DevToolsActivePort` at `C:\Users\GANESH VALLABH M\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`) was not active. HTTP `200` checks and Vitest `jsdom` tests are not reported as live visual browser verification.

---

## Phase 5B — Controlled Live Smoke Benchmark Execution (2026-12-04)

- **Session ID**: `ecffcc370ae1447fbec3fceb7509cb4f`
- **Dataset & Limits**: `neuroroute-smoke` (`v1.0.0`, 6 cases, 18 sequential case/pipeline pairs), `max_model_calls=23`, `max_execution_seconds=900`, `case_timeout_seconds=90`, `max_provider_attempts=2`, `pacing_seconds=2`, `optimization_preference=balanced`.
- **Execution Outcome**: Session status `completed` (`18/18` pairs recorded in `90,082.81 ms`). Configured Gemini slots (`gemini-3.5-flash-lite` on `lightweight`/`vision`; `gemini-3-flash-preview` on `advanced`/`verifier`) encountered host DNS resolution failure for `generativelanguage.googleapis.com` (`ConnectError: Network connection failed`), causing all 15 LLM-requiring pairs across the three pipelines to fail cleanly within bounded retries.
- **Matched 5-Case Comparison (`smoke-arithmetic`, `smoke-factual`, `smoke-document`, `smoke-compound`, `smoke-json`)**:
  - `fixed_lightweight`: `0/5` (`0.0%`) accuracy, `0/5` completion, `5` failed (`unreachable`), `5` logical calls, `10` HTTP attempts, completed median/P95 latency `Unavailable`, `unknown` cost.
  - `fixed_advanced`: `0/5` (`0.0%`) accuracy, `0/5` completion, `5` failed (`unreachable`), `5` logical calls, `10` HTTP attempts, completed median/P95 latency `Unavailable`, `unknown` cost.
  - `adaptive`: `1/5` (`20.0%`) accuracy, `1/5` completion (`smoke-arithmetic` returned `"8892"` via deterministic `tool.calculator` in `178.99 ms` with `0` model calls, `0` HTTP attempts, `not_applicable` cost), `4` failed, `10` logical calls, `20` HTTP attempts, `8` escalations.
- **Overall 6-Case Coverage (including `smoke-vision`)**:
  - `fixed_lightweight`: `0/6` accuracy, `5` failed, `1` `unsupported` (`smoke-vision` fixed text-only pipeline), `5` calls / `10` HTTP attempts.
  - `fixed_advanced`: `0/6` accuracy, `5` failed, `1` `unsupported` (`smoke-vision` fixed text-only pipeline), `5` calls / `10` HTTP attempts.
  - `adaptive`: `1/6` (`16.7%`) accuracy, `1` completed (`smoke-arithmetic`, `178.99 ms`), `5` failed, `0` unsupported (`vision` slot configured and attempted `1` call / `2` attempts / `1` escalation before failing on `ConnectError`), `11` total calls / `22` HTTP attempts / `9` escalations.
- **Evaluation Integrity & Limitations**: Zero routing feedback rows (`0` rows in `inference_feedback` and `routing_feedback_stats`) were written to application `neuroroute.db`; routing logic and grading rules remain unmodified; no token counts or LLM-vs-LLM efficiency/cost savings were obtained because external Gemini endpoints were unreachable via DNS.
- **Sanitized Evidence Artifacts**:
  - [BENCHMARK_REPORT.md](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md)
  - [benchmark-ecffcc370ae1447fbec3fceb7509cb4f.json](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/benchmark-ecffcc370ae1447fbec3fceb7509cb4f.json)
  - [benchmark-ecffcc370ae1447fbec3fceb7509cb4f.csv](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/benchmark-ecffcc370ae1447fbec3fceb7509cb4f.csv)

---

## Phase 5C — Provider Resilience, Integrity Fixes & Live Smoke Re-Evaluation (2026-12-04)

### 1. Code Fixes Committed (`669b63e8140226c94e3c5ac310766d67c37ea9b0`)

- **Provider-Aware Escalation (`app/components/base.py`, `model_components.py`, `tools/vision.py`, `engine/executor.py`, `engine/orchestrator.py`)**: Tracked endpoint outages keyed by `(provider, base_url)` in `DAGExecutionState.failed_provider_endpoints` and `error_details`; prevented pointless same-provider retries/escalations or verifier calls against unreachable/auth-failed/rate-limited endpoints while permitting independent healthy provider fallback and preserving single-model transient retries and offline deterministic tool execution (`tool.calculator`, `tool.tfidf_retriever`).
- **CSV Metadata Parity (`app/benchmark/service.py`)**: Fixed `BenchmarkRunner.export_csv` dict ordering so `session_id`, `dataset_id`, `dataset_version`, `suite`, and `passed` overwrite `None` placeholders from model dumps across all exported rows.
- **Cost Coverage Integrity (`app/services/telemetry.py`, `app/engine/orchestrator.py`, `app/benchmark/evaluator.py`, `app/benchmark/service.py`, `frontend/src/App.tsx`)**: Excluded failed calls and unpriced `"unknown"` calls (including unpriced `free_tier` calls) from `priced_model_calls` and `cost_coverage`; labeled `"not_applicable"` cleanly on zero-call deterministic completions.
- **Adaptive Error Attribution (`app/schemas/infer.py`, `app/engine/orchestrator.py`, `app/benchmark/service.py`)**: Propagated prioritized `error_category`, `error_message`, and attempted/failed `model_provider`/`model_id` (including `tool.vision_handler` -> `vision` slot) into `InferResponse` and `BenchmarkResultRecord`.
- **Benchmark Lab UI Separation & Docs (`frontend/src/App.tsx`, `docs/BENCHMARK_METHODOLOGY.md`)**: Separated matched 3-pipeline cohorts from adaptive-only modality cases (`Adaptive-only modality coverage`), flagged completed sessions containing failed pairs, clarified completed-only latency percentiles, and documented the failure-handling decision policy.

### 2. Failure-Handling Decision Policy

| Failure Category / Signal | Scope | HTTP Retry (`ModelCallGuard`) | Same-Provider Escalation / Verifier | Cross-Provider Healthy Fallback | Deterministic Tools (`tool.calculator` / `tool.tfidf_retriever`) | Final Execution Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| DNS / `unreachable` (`ConnectError`) | Provider `(provider, base_url)` outage | Bounded within initial call (`max_attempts`); endpoint recorded failed | Blocked if target shares failed `(provider, base_url)` | Permitted if independent healthy configured slot satisfies policy & budget | Preserved & completes normally (`0` model calls for pure math) | Explicit failed `error_category="unreachable"` (or verified offline tool answer) |
| `auth_error` (`401`/`403`) | Provider `(provider, base_url)` outage | Blocked (`non-retryable`) | Blocked if target shares failed `(provider, base_url)` | Permitted if independent healthy configured slot exists | Preserved offline | Explicit failed `error_category="auth_error"` |
| `rate_limited` (`429`) | Provider `(provider, base_url)` outage | Blocked (`non-retryable`) | Blocked if target shares failed `(provider, base_url)` | Permitted if independent healthy configured slot exists | Preserved offline | Explicit failed `error_category="rate_limited"` |
| Transient `500`/`502`/`503`/`504`, `timeout`, `model_unavailable` | Model-specific / transient | Preserved up to configured attempt cap | Preserved within bounded escalation & token/call budgets | Permitted per slot configuration | Preserved offline | Retries/escalates or fails explicitly with attributed category |
| Verification / structured output failure | Task quality signal | N/A | Preserved (e.g., `smoke-json` escalated lightweight -> advanced) | Allowed via advanced slot | Preserved offline | Escalates within `max_escalations` or returns grounded/abstained state |

### 3. Live Controlled Smoke Benchmark Results (`32b82d7fabd04adbbc803002f2e019f2`)

- **Historical Record Preserved**: Outage session [`ecffcc370ae1447fbec3fceb7509cb4f`](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md) remains unmodified in `neuroroute_benchmarks.db` and `docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/`.
- **Preflight**: DNS resolved `generativelanguage.googleapis.com`; single authenticated probes connected for `gemini-3.5-flash-lite` (`1,385.86 ms`) and `gemini-3-flash-preview` (`7,123.48 ms`).
- **Execution Summary**: `neuroroute-smoke` (`v1.0.0`, `6` cases, `18` sequential pairs, `max_model_calls=23`, `pacing_seconds=2`) completed `18/18` pairs in `195,715.95 ms`. Zero rows created in `inference_feedback` or `routing_feedback_stats`.
- **Matched 5 Common Supported Text Cases (`smoke-arithmetic`, `smoke-factual`, `smoke-document`, `smoke-compound`, `smoke-json`)**:
  - `fixed_lightweight`: `4/5` (`80.0%`) accuracy (`smoke-json` failed strict JSON due to Markdown fences), `5/5` completion, median `2,723.54 ms`, P95 `5,475.49 ms`, `5` logical calls (`5` HTTP attempts), `447` tokens, `0` escalations, `cost_coverage: 0.0`.
  - `fixed_advanced`: `5/5` (`100.0%`) accuracy, `5/5` completion, median `9,856.45 ms`, P95 `10,875.62 ms`, `5` logical calls (`5` HTTP attempts), `1,357` tokens (`940` thinking), `0` escalations, `cost_coverage: 0.0`.
  - `adaptive`: `5/5` (`100.0%`) accuracy (`+20.0` pp vs lightweight via `smoke-json` escalation), `5/5` completion, median `19,270.16 ms`, P95 `52,561.16 ms`, `10` logical calls (`11` HTTP attempts), `2,464` reported tokens across the `4` LLM-using cases (`0` on `smoke-arithmetic`, `27.72 ms` via AST `tool.calculator`), `4` escalations, `cost_coverage: 0.0` (`1` `not_applicable`).
- **Overall 6-Case Suite (including `smoke-vision`)**:
  - `fixed_lightweight`: `4/6` (`66.7%`) accuracy, `5/6` (`83.3%`) completion (`1` `unsupported_modality` on `smoke-vision`).
  - `fixed_advanced`: `5/6` (`83.3%`) accuracy, `5/6` (`83.3%`) completion (`1` `unsupported_modality` on `smoke-vision`).
  - `adaptive`: `6/6` (`100.0%`) accuracy, `6/6` (`100.0%`) completion (`0` unsupported; `smoke-vision` passed on `gemini-3.5-flash-lite` in `2,354.03 ms`, `1` call, `1,105` tokens), completed median `10,812.10 ms` (`10,812.095 ms`), P95 `52,561.16 ms`, `11` logical calls (`12` HTTP attempts), `3,569` reported tokens (`5/6` cases), `cost_coverage: 0.0`.
- **Sanitized Phase 5C Evidence Artifacts**:
  - [BENCHMARK_REPORT.md](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/BENCHMARK_REPORT.md)
  - [benchmark-32b82d7fabd04adbbc803002f2e019f2.json](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/benchmark-32b82d7fabd04adbbc803002f2e019f2.json)
  - [benchmark-32b82d7fabd04adbbc803002f2e019f2.csv](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/benchmark-32b82d7fabd04adbbc803002f2e019f2.csv)

### 4. Post-Change Automated Verification (Observed)

- **Backend Pytest** (`.\backend\.venv\Scripts\python.exe -m pytest -v`): `81 passed, 1 warning in 13.43s` (isolated DBs / mocked transports; Starlette `TestClient`/httpx deprecation warning).
- **Frontend TypeScript Check** (`npm --prefix frontend run typecheck`): `tsc -b` passed (`0` errors).
- **Frontend Vitest** (`npm --prefix frontend test`): `1 test file passed (1)`, `11 passed (11)` in `7.32s`.
- **Frontend Production Build** (`npm --prefix frontend run build`): `tsc -b && vite build` transformed `2237` modules and built cleanly in `7.05s`.
- **Artifact & Isolation Audit**: CSV export passed parity against JSON (`18/18` rows populated with `session_id`, `dataset_id`, `dataset_version`, `suite`, `passed`), secret scan found `0` credential leaks, and `neuroroute.db` `inference_feedback` and `routing_feedback_stats` remain at `0` rows.
- **Browser Visual QA Status**: Still pending live browser/DevTools check (`DevToolsActivePort` not active during CLI automation); HTTP `200` and Vitest `jsdom` checks verified cleanly. Full `20`-case `neuroroute-full` benchmark awaits explicit authorization.

---

## Phase 6A — Inference Efficiency Optimization & Release Preparation (2026-12-04)

### 1. Root-Cause Findings from Phase 5C Persisted Traces (`32b82d7fabd04adbbc803002f2e019f2`)

Inspection of `neuroroute_benchmarks.db` (`inference_runs`, `component_executions`, `workflow_run_details`, `verification_escalation_events`) established why adaptive latency and call counts exceeded fixed pipelines on three cases:
1. **`smoke-document` (`52,550.11 ms` orchestrator, `4` calls / `5` HTTP attempts / `2` escalations)**:
   - `AsyncDAGExecutor.execute_graph` evaluated `missing_retrieval` BEFORE checking `node_map[dep_id].status == "completed"`, preemptively skipping `synth_1` (`model.lightweight`, `0` calls) while `retrieve_1` was still `pending`.
   - `should_correct` required `heuristic_model` verification whenever `analysis.verification_required` was true, triggering escalation to `model.advanced` + `model.verifier`.
   - When `verify_esc_1` (`gemini-3-flash-preview`) hit a transient HTTP `503` (`12,148.14 ms`), `Attempt 2` regenerated `synth_esc_2` (`19,854.34 ms`, `368` tokens) instead of reusing the already-valid grounded `synth_esc_1` (`9,108.68 ms`).
   - `gemini-3-flash-preview` consumed `521` thinking tokens across those 3 completed advanced/verifier calls.
2. **`smoke-compound` (`19,257.00 ms` orchestrator, `2` calls / `1` escalation)**:
   - Same premature `AsyncDAGExecutor` skip bug skipped `synth_1` (`model.lightweight`) before `retrieve_1` ran, forcing escalation to `model.advanced` (`11,061.18 ms`, `339` thinking tokens) + `model.verifier` (`8,189.21 ms`, `246` thinking tokens).
3. **`smoke-json` (`20,971.78 ms` orchestrator, `3` calls / `1` escalation)**:
   - `synth_1` (`gemini-3.5-flash-lite`) completed in `1,176.64 ms` (`29` tokens) and passed `structured_json_syntax`, yet `should_correct` forced `required_verifier_not_run` (`heuristic_model`) and escalated to `model.advanced` (`9,903.30 ms`) + `model.verifier` (`9,887.88 ms`).
4. **Aggregate Token `null` Defect**: `summarize_observations` required every observation to have non-null `total_tokens`, turning adaptive's suite total `total_tokens` into `null` whenever `smoke-arithmetic` ran with `0` provider calls.

### 2. General-Purpose Optimizations Implemented *(Mock-Verified; Not Yet Live-Benchmarked)*

- **Executor Retrieval Timing & Chunk Deduplication (`app/engine/executor.py`)**: Checked `node_map[dep_id].status == "completed"` before evaluating `missing_retrieval`; deduplicated retrieved chunks by `chunk_id` across both synthesis prompts and `model.verifier` evidence (preventing duplicate passages on relaxed-retrieval retries).
- **Task-Aware Stopping & Verifier Alignment (`app/engine/stopping.py`, `estimator.py`, `dag.py`, `orchestrator.py`)**: Shared `requires_model_verifier(...)` between planner and stopping policy. Deterministic arithmetic (`deterministic_arithmetic` even with words like `"exact"`/`"value"`), deterministic `structured_json_syntax` (now checking strict raw JSON without masking markdown fences, paired with concise JSON `system_prompt`), and single-hop retrieval lookups passing `citation_lexical_grounding` stop without calling `model.verifier`; `"reliability"` mode and high-risk compound reasoning/verification cases retain independent verification.
- **Synthesis Reuse & Non-Redundant Recovery (`app/engine/orchestrator.py`)**: Added `can_reuse_existing_synthesis(...)` so transient verifier failures retry ONLY `model.verifier` against the completed synthesis output instead of regenerating synthesis; non-verifier error escalations skip adding a redundant verifier when deterministic checks already validate the recovered output.
- **Task-Sized Output & Adapter-Scoped Thinking Config (`app/adapters/base.py`, `gemini.py`, `dag.py`, `model_components.py`, `tools/vision.py`)**: Added `allocate_output_budget(...)` and `select_reasoning_effort(...)` differentiating `"speed"`, `"cost_efficiency"`, `"balanced"`, and `"reliability"` modes (`top_k` `2/3/4/5`, concise verifier `max_tokens=64–128`). `GeminiAdapter` attaches `thinkingConfig.thinkingLevel` ONLY for `gemini-3*` non-lite models (omitted on `gemini-2.5` and `gemini-3.5-flash-lite` to avoid unsupported parameters).
- **Token Accounting & Benchmark Lab Clarity (`app/benchmark/evaluator.py`, `service.py`, `frontend/src/App.tsx`)**: Distinguished `zero_call_token_cases` (`0` tokens on completed `0`-call deterministic executions), `not_applicable_token_cases` (`unsupported` modality), and `unknown_token_cases` (missing telemetry on provider-using calls preserves `None`). Benchmark Lab now displays overall suite accuracy/completion alongside matched comparisons, honest zero-call vs unsupported labels, small-sample caveats, and dynamic observed latency/token trade-offs.

### 3. Dataset Overlap & Held-Out Audit (`neuroroute-smoke` vs `neuroroute-evaluation` v1.0.0)

- **Exact Overlap (`5` smoke cases matching `6` full cases)**: `arith-001` (`smoke-arithmetic`), `fact-001` (`smoke-factual`), `doc-001` (`smoke-document`), `comp-001` (`smoke-compound`), and `vision-001`/`vision-002` query (`smoke-vision`; `vision-001` shares `red_triangle.png`, whereas `vision-002` uses unseen `blue_circle.png`). `json-001` also shares `smoke-json`'s payload with slightly varied phrasing.
- **Unseen Held-Out Cohort**: `13` completely unseen cases (`arith-002..005`, `fact-002..004`, `doc-002..004`, `comp-002..003`, `json-002`) plus `vision-002`'s unseen image (`blue_circle.png`). Future evaluations should report both the full `20`-case suite and the held-out unseen subset.

### 4. Phase 6A Regression, Build & Dry-Run Verification (Observed, Provider-Free / Mocked)

- **Backend Pytest** (`.\backend\.venv\Scripts\python.exe -m pytest -v`): `86 passed, 1 warning in 14.20s` (added 5 unit/integration tests across `test_adapters.py`, `test_benchmark_evaluator.py`, `test_phase2_infer_escalation_optimizer.py`, `test_benchmark_api.py`).
- **Frontend TypeScript Check** (`npm --prefix frontend run typecheck`): `tsc -b` passed (`0` errors).
- **Frontend Vitest** (`npm --prefix frontend test`): `1 test file passed (1)`, `12 passed (12)` in `8.55s`.
- **Frontend Production Build** (`npm --prefix frontend run build`): `tsc -b && vite build` transformed `2237` modules and built cleanly in `6.94s`.
- **Live Local Calculator & Provider-Free Dry-Run Matrix** (updated backend `127.0.0.1:8000`, frontend `127.0.0.1:5173`):
  - `"Calculate 247 * 36."` -> `8892`, `model_calls=0`, `assurance=verified`; `"Calculate the exact value of 19 * 43."` -> `817`, `model_calls=0`, `assurance=verified`.
  - Dry runs (`no_provider_requests_made=true`): `smoke` -> `16` (`balanced`), `15` (`speed`), `15` (`cost_efficiency`), `19` (`reliability`); `full` -> `54` (`balanced`), `51` (`speed`), `51` (`cost_efficiency`), `64` (`reliability`).
- **Pending Release Validation**: Addressed in Phase 6B below (partial full evaluation terminated cleanly at `17/60` on Gemini HTTP `429`; manual Chrome visual QA remains pending).

---

## Phase 6B — Final Live Evaluation, Release QA & Submission Evidence (2026-12-04)

**Feature Freeze**: Zero application source code files were modified after commit `831b5b6429a84ee2fc51127edbc5f007757871ae`. Only benchmark evidence reports/exports, `README.md`, and `DEVELOPMENT_STATUS.md` were added or updated.

### 1. Preflight & Frozen Protocol Verification

- **Git & Server State**: Verified branch `feature/lovable-ui-integration` at `831b5b6429a84ee2fc51127edbc5f007757871ae` (`origin = https://github.com/ganeshvallabhm/NeuroRoute-AI.git`); backend `http://127.0.0.1:8000/api/v1/health` returned `200` (`status: "ok"`, `version: "0.3.0"`, `database_ready: true`, `configured_slots: 4/4`, `registered_components: 9`); frontend `http://127.0.0.1:5173/` returned `200`.
- **Connectivity & Single-Probe Checks** (distinct underlying Gemini models only, no duplicate probes, no credential exposure):
  - DNS resolved `generativelanguage.googleapis.com` (`16` addresses, first `172.217.112.4`); bounded HTTPS HEAD returned `404`.
  - `lightweight` (`gemini/gemini-3.5-flash-lite`, also backing `vision`): `status=connected`, `latency=1,309.81 ms`, `preview='OK'`, `6` total tokens (`5` in / `1` out).
  - `advanced` (`gemini/gemini-3-flash-preview`, also backing `verifier`): `status=connected`, `latency=10,785.43 ms`, `preview='OK.'`, `36` total tokens (`5` in / `2` out / `29` thinking).
- **Dataset & Routing Isolation Integrity**:
  - `neuroroute-evaluation` (`full`, `v1.0.0`, `20` cases) SHA-256: `0b3ae9b8af89bcf2c18618366fee283ce5bf93b4f42d942ff0c6e4d953fcd6ea`.
  - `neuroroute-smoke` (`smoke`, `v1.0.0`, `6` cases) SHA-256: `e303fc6c1fc28949caa1cc79e56e931e964610913e2cd92786eb2871081c319b`.
  - Routing feedback tables confirmed empty (`inference_feedback=0`, `routing_feedback_stats=0` in both `neuroroute.db` and `backend/neuroroute.db`).
  - Deterministic arithmetic preflight check (`"Calculate 247 * 36."`): `8892`, `model_calls=0`, `assurance=verified`.

### 2. Controlled Live Full Benchmark Session (`1de6d747bddd4482a362acfa71afa0dd`)

- **Zero-Call Dry Run (`full`, `v1.0.0`, `balanced`)**: `estimated_model_calls=54` (`fixed_lightweight=18`, `fixed_advanced=18`, `adaptive=18`; `unsupported_cases=["vision-001","vision-002"]` on fixed baselines), `execution_pairs=60`, `no_provider_requests_made=true`.
- **Live Run Summary**:
  - **Session ID**: `1de6d747bddd4482a362acfa71afa0dd` (`max_model_calls=72`, `max_execution_seconds=1800`, `case_timeout_seconds=90`, `max_provider_attempts=2`, `pacing_seconds=2`).
  - **Timestamps (UTC)**: Started `2026-12-04T12:25:25.617131`, Terminated `2026-12-04T12:27:30.704379` (`125,085.38 ms`).
  - **Outcome**: Persisted **`17/60` pairs** (`arith-001..005` across all `3` pipelines, plus `fact-001` `fixed_lightweight` pass and `fact-001` `fixed_advanced` HTTP `429`), then stopped safely with status **`quota_exhausted`** (`rate_limited`, `http_attempts: 1`, `latency_ms: 516.19 ms`, zero retries). Not restarted.
  - **Cohort A (`17/60` Partial)**:
    - `fixed_lightweight` (`N=6`): `6/6` (`100.0%`), median `4,367.73 ms` (`4,367.725 ms`), P95 `7,183.06 ms`, `6` calls, `369` tokens (`202` in / `167` out).
    - `fixed_advanced` (`N=6`): `5/6` (`83.3%`), completed median `10,154.88 ms`, P95 `19,917.14 ms` (`5/6` completed; `fact-001` failed `429` in `516.19 ms`), `6` calls, `total_tokens: null` (`5/6` reported: `172` in / `16` out / `865` thinking, `unknown_token_cases=1`).
    - `adaptive` (`N=5`): `5/5` (`100.0%`), median `3,310.51 ms`, P95 `6,812.49 ms`, `3` calls, `80` total tokens (`37` in / `43` out, `zero_call_token_cases=2`, `unknown_token_cases=0`), `0` escalations.
  - **Cohort B Matched Common Workload (`N=5`: `arith-001..005`, `15` pairs)**:
    - Accuracy: `5/5` (`100.0%`) across all three pipelines.
    - `fixed_lightweight`: `4,496.36 ms` median, `7,183.06 ms` P95, `5` calls, `337` tokens (`172` in / `165` out).
    - `fixed_advanced`: `10,154.88 ms` median, `19,917.14 ms` P95, `5` calls, `1,053` tokens (`172` in / `16` out / `865` thinking).
    - `adaptive`: **`3,310.51 ms`** median (`-26.4%` vs lightweight, `-67.4%` vs advanced), `6,812.49 ms` P95, **`3` calls** (`-40.0%`), **`80` tokens** (`-76.3%` vs lightweight, `-92.4%` vs advanced; `arith-001` in `25.87 ms`/`0` calls, `arith-002` in `11.11 ms`/`0` calls, `arith-003..005` worded phrases routed to `model.lightweight`), `0` escalations.
  - **Cohort C Untested Subset Reached (`N=4`: `arith-002..005`, `12` pairs; remaining `9` unseen text cases & Cohort D `vision-002` not reached)**:
    - All `4/4` (`100.0%`); `adaptive` `3` calls, `80` tokens (`-64.1%` vs `223` lightweight, `-87.5%` vs `641` advanced), `3,812.54 ms` median vs `3,693.72 ms` lightweight and `10,795.76 ms` advanced.
  - **Strict Paired Before/After (`arith-001` vs Phase 5C `smoke-arithmetic` `"Calculate 247 * 36."`)**:
    - `adaptive`: `1/1` (`8892`) both runs (`27.72 ms`, `0` calls before vs `25.87 ms`, `0` calls, explicit `0` tokens after).
    - `fixed_lightweight`: `1/1` both (`2,723.54 ms`, `47` tokens before vs `4,496.36 ms`, `114` tokens after).
    - `fixed_advanced`: `1/1` both (`10,875.62 ms`, `412` tokens before vs `7,086.79 ms`, `412` tokens after).
  - **Cost Coverage**: `0.0` (`cost_status=unknown`/`not_applicable`) across all pipelines under `NEUROROUTE_BILLING_MODE=free_tier` with empty pricing config.
- **Sanitized Evidence & Documentation**:
  - Created [`docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/BENCHMARK_REPORT.md`](./docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/BENCHMARK_REPORT.md), [`benchmark-1de6d747bddd4482a362acfa71afa0dd.json`](./docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/benchmark-1de6d747bddd4482a362acfa71afa0dd.json) (`21,365` bytes), and [`benchmark-1de6d747bddd4482a362acfa71afa0dd.csv`](./docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/benchmark-1de6d747bddd4482a362acfa71afa0dd.csv) (`3,780` bytes) with `17/17` CSV/JSON parity and `0` credential leaks.
  - Preserved [`ecffcc370ae1447fbec3fceb7509cb4f`](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md) and [`32b82d7fabd04adbbc803002f2e019f2`](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/BENCHMARK_REPORT.md) untouched.
  - Updated `README.md` and `DEVELOPMENT_STATUS.md`.

### 3. Application API QA & Known Remaining Verification

- **HTTP / API Verification (`200` OK across all checked endpoints)**:
  - Frontend shell `GET /`, `/favicon.svg`; Backend `GET /api/v1/health`, `/telemetry/summary`, `/telemetry/runs`, `/models/status`, `/components`, `/documents`, `/routing/policy`, `/benchmarks/datasets`, `/benchmarks/sessions` (`3` sessions), `/benchmarks/sessions/1de6d747bddd4482a362acfa71afa0dd/results`, `/export.json`, `/export.csv`; `POST /api/v1/infer` (`"Calculate 247 * 36."` -> `8892`, `model_calls=0`, `assurance=verified`) and `GET /infer/.../workflow` (`["tool.calculator"]`).
- **Browser Visual QA Block**:
  - Headless Chrome DevTools verification could not execute because Chrome `DevToolsActivePort` (`...\Google\Chrome\User Data\DevToolsActivePort`) was unavailable (`ENOENT`). Manual browser walkthrough across all `7` routes (`/`, `/playground`, `/workflow`, `/models`, `/benchmarks`, `/history`, `/architecture`) and responsive desktop/mobile widths should be completed manually before merging `feature/lovable-ui-integration` into `main`.
- **Remaining Next Steps**:
  - After Gemini free-tier quota resets (or with billing/separate keys), optionally re-run `neuroroute-evaluation` (`full`) to obtain live post-optimization metrics on the `43` unreached pairs (`fact-001` adaptive + `14` unreached cases: `fact-002..004`, `doc-001..004`, `comp-001..003`, `json-001..002`, `vision-001..002`).

---

## Phase 10 — Advanced Intelligence and Self-Optimization Upgrade (`feature/advanced-inference-optimization`)

### Completed Tasks (Priorities 1–7)
- [x] **Priority 1 — Provider-Aware Thinking Budgets & Bounded `MAX_TOKENS` Recovery**: Upgraded `dag.py` (`is_thinking_capable_model`, thinking overhead headroom in `allocate_output_budget`, `adapt_budget_for_truncation`), `executor.py`, `model_components.py`, `vision.py`, and `stopping.py` (`determine_assurance_state(..., has_active_truncation=True)`).
- [x] **Priority 2 — Failure-Aware Escalation Matrix & Tool Output Reuse**: Implemented 10-category `FAILURE_RECOVERY_MATRIX` (`stopping.py`), strategy fingerprint deduplication (`attempted_strategies`), completed intermediate node reuse (`reused_node_ids`), explicit abstention alignment (`verification.py`), and `StrategyTransitionDTO` recording (`orchestrator.py`).
- [x] **Priority 3 — Correctness-Gated Optimizer, Stability Hysteresis & Isolated Simulation**: Enhanced `RoutingOptimizer` (`switch_margin = 0.08`, `correctness_floor = 0.55`, `PolicyAuditEntryDTO`), added `POST /api/v1/routing/simulate-evaluation` (ephemeral in-memory SQLite, `0` prod DB mutations, `0` LLM calls), and surfaced **Routing Intelligence** panel in `ModelsPage.tsx`.
- [x] **Priority 4 — Conservative Natural-Language Arithmetic Offload**: Added AST-validated NL arithmetic parser (`estimator.py`, `calculator.py`) handling unambiguous forms (`Divide 144 by 12`, `What is 15 percent of 2400?`, etc.) with `0` model calls while rejecting ambiguous/currency/prose/malicious inputs.
- [x] **Priority 5 — Explainable Routing & Execution Trace**: Added `RoutingDecisionSummaryDTO` across `InferResponse` and `GET /api/v1/infer/{run_id}/workflow` (`is_legacy_partial=true` / `"Unknown"` fallback on pre-Phase-10 runs) surfaced in `PlaygroundPage.tsx` and `WorkflowPage.tsx`.
- [x] **Priority 6 — Upgraded 11-Category Evaluation Suite (`neuroroute-upgraded-v2`)**: Added 22-case `backend/benchmarks/v2/upgraded_v2.json`, `v2.py` metrics + dry-run (`GET /api/v1/benchmarks/v2/dataset`, `POST /api/v1/benchmarks/v2/dry-run`), preserving `v1` `smoke`/`full` and historical reports unchanged.
- [x] **Priority 7 — Guided Judge Demonstration**: Added interactive 7-scenario Judge Walkthrough in `QuickStartModal.tsx` with explicit `LIVE OFFLINE (0 API calls)`, `HISTORICAL`, and `SIMULATED TEMP DB (0 API calls)` badges.

### Observed Phase 10 Verification Results (`0` external Gemini calls)
- **Backend Pytest** (`.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v`): **`129 passed, 0 failed, 0 skipped`** in `15.15s` (`87` baseline + `42` Phase 10 tests).
- **Frontend TypeScript / Vitest / Build**: `tsc -b` (`0` errors), **`20 passed, 0 failed`** (`17.03s`), `vite build` (`2246` modules, `8.99s`).
- **Live Offline API & Chrome CDP QA**: `7/7` desktop (`1440x900`) & `2/2` mobile (`390x844`) views checked with `0` console/page/HTTP/overflow errors; `neuroroute.db` `inference_feedback == 0`, `neuroroute_benchmarks.db` `benchmark_sessions == 3`.
- **Supporting Docs**: [ADVANCED_UPGRADE_REPORT.md](./SUBMISSION_PREPARATION/ADVANCED_UPGRADE_REPORT.md), [ADVANCED_TEST_RESULTS.json](./SUBMISSION_PREPARATION/ADVANCED_TEST_RESULTS.json), [REQUIREMENT_TRACEABILITY_MATRIX.md](./docs/REQUIREMENT_TRACEABILITY_MATRIX.md), [ADVANCED_OPTIMIZATION_PLAN.md](./docs/ADVANCED_OPTIMIZATION_PLAN.md), [FAILURE_AWARE_ESCALATION.md](./docs/FAILURE_AWARE_ESCALATION.md), [FEEDBACK_OPTIMIZATION_EVALUATION.md](./docs/FEEDBACK_OPTIMIZATION_EVALUATION.md), [UPGRADED_BENCHMARK_METHODOLOGY.md](./docs/UPGRADED_BENCHMARK_METHODOLOGY.md).

---

## Phase 11 — Scientific Evaluation, Optimization Validation & Competitive Benchmarking (`feature/advanced-inference-optimization`)

### Completed Tasks & Audit Fixes
- [x] **Isolated Side-by-Side 48-Case NL & Symbolic Evaluation (`eval_nl_arithmetic.py`)**: Evaluated held-out `48` queries (`32` eligible + `16` non-offload guardrails, `0` dev overlap) against extracted `v1.1.0-snh26` (`bef6491`) at `0` external calls: offload improved `15.62% -> 100.0%` (`5/32 -> 32/32`, `>=27` calls avoided, `1.355 ms` local median), `0/16` false positives (`43.75% -> 100%` overall routing). Fixed `raw_candidate` comma span (`2,500 * 4 - 500`) and `[A-Za-z]+-\d{2,}-\d+` (`Order ID INV-2026-8841`) in `estimator.py`.
- [x] **Controlled 12-Scenario Fault-Injection Evaluation (`eval_failure_recovery.py`)**: Verified recovery `80.0% -> 100.0%` (`4/5 -> 5/5`) and terminal zero-escalation halt `83.33% -> 100.0%` (`5/6 -> 6/6`). Fixed `vision.py` MIME/PIL rejection to emit `unsupported_modality` (`fr-06`) and `orchestrator.py` verifier critique injection (`prompt_mode="verifier_refined"`, `fr-05`).
- [x] **Optimizer Lifecycle & Threshold Sensitivity (`eval_feedback_optimizer.py`)**: Verified `10/10` policy lifecycle checks + `0` noise flips in isolated SQLite (`neuroroute.db` `inference_feedback=0`, `routing_feedback_stats=0`), documenting `correctness_floor` sensitivity (`0.55` vs recommended `0.70–0.75` at `>=20` live samples/band).
- [x] **V2 Fairness Audit & Bounded V2 Runner (`v2.py`, `v2_runner.py`, `api/benchmarks.py`)**: Tagged all `22` V2 cases with `evaluation_mode` (`deterministic_offline=6`, `mocked_fault_injection=2`, `live_or_mocked=14`), added `GET /api/v1/benchmarks/v2/live-plans` (`Plan A <=10`, `Plan B <=30`, `Plan C <=60`), approval-gated `POST /api/v1/benchmarks/v2/run` (`429` stop + `:memory:` isolation), and `GET /api/v1/benchmarks/phase11-evidence`.
- [x] **Evaluation UI & Visualizations (`BenchmarksPage.tsx`, `Phase11EvidencePanel.tsx`)**: Added V2 suite dry-run selector, `0`-call deterministic V2 execution button, Plan A/B/C quota view, and provenance-separated Phase 11 comparison charts; fixed `userSelectedSuiteRef` race on initial load.

### Observed Phase 11 Verification Results (`0` live Gemini API calls spent)
- **Backend Pytest** (`.\backend\.venv\Scripts\python.exe -m pytest backend/tests -v`): **`136 passed, 0 failed, 0 skipped`** in `16.33s` (`+7` Phase 11 tests).
- **Frontend TypeScript / Vitest / Build**: `tsc -b` (`0` errors), **`21 passed, 0 failed`** (`5.36s`), `vite build` clean.
- **Headless Chrome CDP QA & Screenshots**: `14/14` desktop (`1440x900`) and mobile (`390x844`) route checks passed with `0` overflow, `0` console errors, `0` page errors, `0` HTTP `>=400` errors, and `6` Phase 11 PNGs captured (`SUBMISSION_PREPARATION/SCREENSHOTS/15_*.png`..`20_*.png`, preserving `01`..`14`).
- **Database Integrity**: `neuroroute.db` `inference_feedback == 0`, `routing_feedback_stats == 0`; `neuroroute_benchmarks.db` preserves all `3` historical sessions (`ecffcc37`, `32b82d7f`, `1de6d747`).
- **Phase 11 Reports**: [SCIENTIFIC_EVALUATION_REPORT.md](./docs/SCIENTIFIC_EVALUATION_REPORT.md), [BASELINE_VS_UPGRADED_COMPARISON.md](./docs/BASELINE_VS_UPGRADED_COMPARISON.md), [OPTIMIZER_STABILITY_ANALYSIS.md](./docs/OPTIMIZER_STABILITY_ANALYSIS.md), [LIVE_BENCHMARK_EXECUTION_PLAN.md](./docs/LIVE_BENCHMARK_EXECUTION_PLAN.md), [PHASE_11_EVALUATION_REPORT.md](./SUBMISSION_PREPARATION/PHASE_11_EVALUATION_REPORT.md), [LIVE_BENCHMARK_APPROVAL_PLAN.md](./SUBMISSION_PREPARATION/LIVE_BENCHMARK_APPROVAL_PLAN.md).

### Remaining Next Step (Approval-Gated)
- Live Gemini execution on `neuroroute-upgraded-v2` (**Plan A `<=10` attempts RECOMMENDED**) awaits explicit owner authorization.

---

## Phase 12 — Final Live Validation (`Plan A`), Budget Calibration & `v2.0.0-snh26` Release

### Completed Tasks (`10 / 10` Global External Attempts)
- [x] **Managed Services & WinNAT Port Resilience**: Verified backend (`127.0.0.1:8000`) and frontend (`127.0.0.1:5173`, with automatic `start-dev.ps1` + CORS fallback to `127.0.0.1:5240` when Windows WinNAT reserves `5135–5234`) alongside all 4 configured Gemini slots (`0` unnecessary connectivity probes).
- [x] **Hardened V2 Budget Accounting ([v2_runner.py](./backend/app/benchmark/v2_runner.py))**: Tightened global cap accounting against `max(used_external_calls, used_http_attempts)` (`min(3, remaining_calls)`) and added immediate halt on `auth_error` and `provider_unavailable` alongside `HTTP 429`.
- [x] **Approved Plan A Live Validation (`v2run-a787c5cb4126`, `8 / 10` external attempts)**: Executed all `13/13` cases cleanly (`cooldown_seconds=1.5`, `persist_results=true`): `deterministic_offline` (`6/6` = **`100.0%`**, `0` calls, `4.0 ms` median) and `live_or_mocked` (`5/7` = **`71.43%`** strict exact-phrase pass rate, `8` attempts; honest disclosure of `"triangle, red"` & `"does not contain information..."` strict substring misses).
- [x] **Empirical `af7d62d5e302` `MAX_TOKENS` Calibration & Validation (`2 / 10` external attempts)**: Reproduced live `MAX_TOKENS` at `896` tokens (`603` thinking + `289` completion tokens on Attempt #9), calibrated role-scoped `synth` thinking headroom in [`dag.py`](./backend/app/engine/dag.py) (`low=768` -> `1408` tokens), and verified Attempt #10 (`max_model_calls=1`, `max_escalations=0`) completed on `gemini-3-flash-preview` with **`finishReason: STOP`**, **`867` visible completion tokens** (`3,722` chars), and **`443` thinking tokens** (`1,323` total).
- [x] **Live Plan A UI Surface & Final Release Verification**: Updated [`Phase11EvidencePanel.tsx`](./frontend/src/components/Phase11EvidencePanel.tsx) to display persisted `v2run-a787c5cb4126` results cleanly, updated `test_benchmark_v2.py` to support both pre-run and persisted live evidence hermetically, captured `21_live_plan_a_evidence.png`, re-verified **`136 / 136` Pytest**, **`21 / 21` Vitest**, `tsc -b`, `vite build`, `14 / 14` Chrome CDP route checks, Git history secret scan (`0` matches), `neuroroute.db` (`inference_feedback=0`, `routing_feedback_stats=0`), and `neuroroute_benchmarks.db` (`3` historical sessions untouched).
