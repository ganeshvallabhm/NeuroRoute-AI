# Phase 10 Plan — Advanced Intelligence and Self-Optimization Upgrade

**Project**: NeuroRoute AI (`SNH-AI-02 — Self-Optimizing AI Inference Architecture`)  
**Workspace**: `C:\Users\GANESH VALLABH M\Desktop\NeuroRoute-AI`  
**Base Release Preserved**: `main` @ `bef64910387a11eea40a3878af214329524f1905` (`v1.1.0-snh26`)  
**Development Branch**: `feature/advanced-inference-optimization`  
**Verification Constraint**: **Zero live Gemini API calls.** All new behaviors, escalations, optimizer updates, and `v2` evaluation tests run deterministically offline via `httpx.MockTransport` and isolated temporary/in-memory SQLite databases. Production `neuroroute.db` and `neuroroute_benchmarks.db` are never mutated with test or simulated runs.

---

## 1. Root-Cause Diagnosis of Baseline Gaps (`bef6491`)

1. **Thinking-Token Budget Starvation & Blind Escalation Retry (`dag.py`, `orchestrator.py`, `gemini.py`)**:
   - `GeminiAdapter._build_payload` maps `request.max_tokens` to `maxOutputTokens` and injects `generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}` for non-lite `gemini-3*` models.
   - Because Gemini 3 thinking tokens consume `maxOutputTokens`, initial `standard_reasoning` (`max_tokens=512`, `thinkingLevel="medium"`) could exhaust ~465–488 tokens on reasoning before emitting the visible answer, returning `finishReason="MAX_TOKENS"` (`error_category="truncated_response"`).
   - Previously, escalation in `orchestrator.py` called `allocate_output_budget` and `select_reasoning_effort` with the exact same static inputs, re-emitting `max_tokens=512` and `"medium"` into `model.advanced` and hitting `MAX_TOKENS` repeatedly.
2. **Ad-Hoc Failure Escalation Without Strategy Matrix (`orchestrator.py`, `stopping.py`)**:
   - Failure handling branched heuristically on `missing_evidence` vs `last_synth` without a canonical policy table mapping all failure classes (`truncated_response`, `invalid_json`, `missing_document_evidence`, `low_confidence`, `unsupported_modality`, `timeout`, `auth_error`, `rate_limited`, `invalid_input`, `budget_exhausted`).
   - Duplicate identical strategies were not systematically tracked/blocked across attempts.
3. **Opaque Optimizer & Zero Stability Hysteresis (`optimizer.py`, `ModelsPage.tsx`)**:
   - `RoutingOptimizer` switches solely on a simple minimum sample count (`DEFAULT_MIN_SAMPLES = 5`) and correctness difference without checking minimum performance separation, tie/volatility resistance, or keeping a policy-change audit history.
   - `neuroroute.db` currently has zero submitted feedback rows (`inference_feedback` empty), making self-optimization invisible during offline demonstrations.
4. **Under-Utilized Deterministic Calculator for Plain-English Arithmetic (`estimator.py`)**:
   - `_safe_extract_math_expression` handles symbolic forms (`125 * 48`, `sqrt(144)`), whereas unambiguous English arithmetic (`Divide 144 by 12`, `Subtract 75 from 6000`, `What is 15 percent of 2400?`) unnecessarily invoked LLM calls.
5. **Limited Execution Decision Traceability (`schemas/infer.py`, `PlaygroundPage.tsx`, `WorkflowPage.tsx`)**:
   - Existing `workflow_graph.rationale` and `escalation_events` lack a single structured system-level breakdown of routing rationale, budget allocation, avoided model calls, verification outcome, strategy changes, and stopping decision.
6. **Limited `v1` Benchmark Scope & Judge Walkthrough (`benchmarks/v1/`, `QuickStartModal.tsx`)**:
   - `v1` (`smoke` / `full`) focuses on clean happy paths and lacks test suites for truncation recovery, NL arithmetic offload, malformed JSON recovery, insufficient evidence abstention, and budget exhaustion.

---

## 2. Incremental Implementation Architecture (Priorities 1–7)

| Phase Step | Priority | Exact Engineering Scope | Target Files |
| --- | --- | --- | --- |
| **Step 1** | **P1 & P2** | Provider-aware `allocate_output_budget` + `adapt_budget_for_truncation`; `FAILURE_RECOVERY_MATRIX` covering all 10 categories; `StrategyTransitionDTO` + `attempted_strategies` loop prevention; reuse valid upstream tool outputs (`calc`/`retrieve`/`vision`); distinguish recoverable `MAX_TOKENS`/`LENGTH` from terminal `CONTENT_FILTER`/`SAFETY`; force unverified/incomplete on truncated outputs | `dag.py`, `stopping.py`, `orchestrator.py`, `schemas/infer.py`, `docs/FAILURE_AWARE_ESCALATION.md`, `backend/tests/test_truncation_and_escalation.py` |
| **Step 2** | **P3** | Multi-objective correctness-gated scoring + minimum margin/stability hysteresis + policy change audit ledger + unseen-category safe fallback in `RoutingOptimizer`; isolated in-memory simulation endpoint (`POST /api/v1/routing/simulate-evaluation`, zero writes to `neuroroute.db`, labeled `is_simulated=True`); compact **Routing Intelligence** panel in `ModelsPage.tsx` | `optimizer.py`, `schemas/infer.py`, `api/infer.py`, `frontend/src/pages/ModelsPage.tsx`, `frontend/src/lib/api.ts`, `docs/FEEDBACK_OPTIMIZATION_EVALUATION.md`, `backend/tests/test_optimizer_lifecycle.py` |
| **Step 3** | **P4** | Conservative NL arithmetic parser compiled into canonical expressions validated via existing AST `evaluate_expression()` (`0` `eval()`), rejecting ambiguous/document-grounded/currency-rate/malicious strings | `estimator.py`, `backend/tests/test_nl_arithmetic.py` |
| **Step 4** | **P5** | Structured `RoutingDecisionSummaryDTO` attached to `InferResponse` and persisted cleanly (`"Unknown"` fallback for legacy DB rows); compact inspection card in `PlaygroundPage.tsx` and `WorkflowPage.tsx` | `schemas/infer.py`, `orchestrator.py`, `api/infer.py`, `frontend/src/lib/api.ts`, `PlaygroundPage.tsx`, `WorkflowPage.tsx`, `backend/tests/test_explainability_trace.py` |
| **Step 5** | **P6 & P7** | Versioned **`neuroroute-upgraded-v2`** dataset (`suite="upgraded_v2"`) + dry-run call budget proposal (`0` live calls) while keeping `v1` (`smoke`/`full`) & `docs/benchmark_evidence/` untouched; `docs/UPGRADED_BENCHMARK_METHODOLOGY.md`; 7-scenario Guided Judge Walkthrough in `QuickStartModal.tsx` with explicit `LIVE OFFLINE (0 calls)` / `HISTORICAL` / `SIMULATED TEMP DB (0 calls)` badges | `benchmarks/v2/upgraded_v2.json`, `benchmark/evaluator.py`, `benchmark/schemas.py`, `benchmark/service.py`, `docs/UPGRADED_BENCHMARK_METHODOLOGY.md`, `frontend/src/components/QuickStartModal.tsx`, `backend/tests/test_benchmark_v2.py` |
| **Step 6** | **QA & Handover** | Full offline Pytest + Vitest + TypeScript + Vite build; isolated runtime smoke probes (`0` Gemini calls); Chrome `--headless=new` CDP inspection across all 7 routes and 4 viewports; final `ADVANCED_UPGRADE_REPORT.md` & `ADVANCED_TEST_RESULTS.json` | `SUBMISSION_PREPARATION/ADVANCED_UPGRADE_REPORT.md`, `SUBMISSION_PREPARATION/ADVANCED_TEST_RESULTS.json` |

---

## 3. Non-Negotiable Safeguards

- `main` (`bef6491`), `v1.0.0-snh26`, and `v1.1.0-snh26` remain untouched.
- Zero external API calls (`POST /api/v1/models/test-connectivity` and live benchmarks must not be triggered).
- `neuroroute.db` and `neuroroute_benchmarks.db` keep existing rows intact (`0` polluted feedback or benchmark rows).
- Existing `87` backend tests and `18` frontend tests continue passing with zero skipped or weakened assertions.
