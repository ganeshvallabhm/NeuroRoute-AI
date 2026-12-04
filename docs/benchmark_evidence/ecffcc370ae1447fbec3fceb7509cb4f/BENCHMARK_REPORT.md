# NeuroRoute AI — Phase 5B Smoke Benchmark Report

**Hackathon**: SpectoV National Hackathon 2026 (`SNH-AI-02`)  
**Session ID**: `ecffcc370ae1447fbec3fceb7509cb4f`  
**Suite / Version**: `neuroroute-smoke` (`smoke`, `v1.0.0`, 6 cases, 18 case/pipeline pairs)  
**Git Commit**: `558c522f32890b56dfc14a2bfd4d05da8270985a` (`feature/lovable-ui-integration`)  
**Recorded Timestamps (UTC)**: Created `2026-12-04T10:45:26.164888`, Started `2026-12-04T10:45:26.228624`, Completed `2026-12-04T10:46:56.312738`  
**Elapsed Session Duration**: `90,082.81 ms` (~`90.08 s`, sequential with `2.0 s` pacing)  
**Session Status**: `completed` (`18/18` pairs recorded; external Gemini provider calls failed due to host DNS resolution failure)

---

## 1. Execution Environment & Model Configurations

- **Host OS & Runtime**: Windows (PowerShell), Python 3.13, FastAPI (`127.0.0.1:8000`), SQLite WAL mode (`neuroroute_benchmarks.db`, isolated from application `neuroroute.db`).
- **Configured Model Slots** (no credentials included):
  - `lightweight`: `gemini` / `gemini-3.5-flash-lite` (`configured: true`)
  - `advanced`: `gemini` / `gemini-3-flash-preview` (`configured: true`)
  - `vision`: `gemini` / `gemini-3.5-flash-lite` (`configured: true`)
  - `verifier`: `gemini` / `gemini-3-flash-preview` (`configured: true`)
- **Resource Limits Applied**:
  - `max_model_calls`: `23` (dry-run estimate: `16`)
  - `max_execution_seconds`: `900`
  - `case_timeout_seconds`: `90`
  - `max_provider_attempts`: `2` per logical call
  - `pacing_seconds`: `2` between pairs
  - `optimization_preference`: `balanced`
- **Network Condition Observed**: Host DNS lookup for `generativelanguage.googleapis.com` failed (`DNS_RESOLUTION_FAILED`), causing `httpx.ConnectError` (`Network connection failed (ConnectError).`) on all external Gemini API attempts.

---

## 2. Evaluation Methodology

- **Pipelines Evaluated Sequentially** (`fixed_lightweight` -> `fixed_advanced` -> `adaptive` per case):
  1. `fixed_lightweight`: single direct call to `lightweight` slot with query + full synthetic document text for text cases; marks vision `unsupported`.
  2. `fixed_advanced`: single direct call to `advanced` slot with query + full synthetic document text for text cases; marks vision `unsupported`.
  3. `adaptive`: full `AdaptiveInferenceOrchestrator` (heuristic complexity estimator, dynamic DAG planner & validator, AST deterministic calculator `tool.calculator`, lexical TF-IDF retrieval `tool.tfidf_retriever` on isolated benchmark documents, bounded vision handler `tool.vision_handler`, `model.verifier`, and bounded escalation).
- **Offline Grading**: Deterministic checks without LLM judging (normalized numeric value for arithmetic; normalized phrase matching + corpus evidence check for factual/document/compound; strict JSON parse/equality for JSON; normalized phrase matching for vision; non-completed/empty responses always fail).
- **Isolation**: Zero routing feedback rows (`0` rows in `inference_feedback` and `routing_feedback_stats`) were created in application `neuroroute.db`.

---

## 3. Summary A — Matched Three-Pipeline Comparison (`N = 5` Common Text Cases)

*Matched cohort excludes `smoke-vision` because `fixed_lightweight` and `fixed_advanced` do not support image inputs (`unsupported`), ensuring identical workloads across all three pipelines.*

| Metric | Fixed Lightweight (`gemini-3.5-flash-lite`) | Fixed Advanced (`gemini-3-flash-preview`) | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness (Accuracy)** | `0/5` (`0.0%`) | `0/5` (`0.0%`) | `1/5` (`20.0%`) |
| **Task Completion** | `0/5` (`0.0%`) | `0/5` (`0.0%`) | `1/5` (`20.0%`) |
| **Completed Median Latency** | `Unavailable` (`0/5` completed) | `Unavailable` (`0/5` completed) | `178.99 ms` (`1/5` completed) |
| **Completed P95 Latency** | `Unavailable` (`0/5` completed) | `Unavailable` (`0/5` completed) | `178.99 ms` (`1/5` completed) |
| **Attempted All-Pair Median / P95 Latency** | `1,966.48 ms` / `13,800.26 ms` | `1,962.48 ms` / `2,090.84 ms` | `3,878.16 ms` / `6,087.83 ms` |
| **Logical Model Calls** | `5` | `5` | `10` (`0` on arithmetic, `10` on failed LLM cases) |
| **Provider HTTP Attempts** | `10` (`2` attempts/call) | `10` (`2` attempts/call) | `20` (`2` attempts/call) |
| **Escalations** | `0` | `0` | `8` (bounded retries/slot fallbacks on LLM failures) |
| **Provider-Reported Tokens** | `Unavailable` (`0/5` reported) | `Unavailable` (`0/5` reported) | `Unavailable` (`0/5` reported) |
| **Cost Status** | `unknown` (`5/5` failed) | `unknown` (`5/5` failed) | `not_applicable` (`1`), `unknown` (`4`) |

---

## 4. Summary B — Overall Capability Coverage (`N = 6` Full Smoke Suite)

*Includes `smoke-vision` to measure modality support alongside execution results.*

| Metric | Fixed Lightweight | Fixed Advanced | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness (Accuracy)** | `0/6` (`0.0%`) | `0/6` (`0.0%`) | `1/6` (`16.7%`) |
| **Task Completion** | `0/6` (`0.0%`) | `0/6` (`0.0%`) | `1/6` (`16.7%`) |
| **Failed Cases** | `5/6` | `5/6` | `5/6` |
| **Unsupported Cases** | `1/6` (`smoke-vision`) | `1/6` (`smoke-vision`) | `0/6` (vision slot configured; attempted) |
| **Completed Median / P95 Latency** | `Unavailable` (`0/6` completed) | `Unavailable` (`0/6` completed) | `178.99 ms` / `178.99 ms` (`1/6` completed) |
| **Logical Model Calls / HTTP Attempts** | `5` / `10` | `5` / `10` | `11` / `22` |
| **Escalations** | `0` | `0` | `9` |
| **Provider-Reported Tokens** | `Unavailable` | `Unavailable` | `Unavailable` |

---

## 5. Individual Case Outcomes (All 18 Persisted Pairs)

| Case ID | Category | Pipeline | Status | Passed | Calls / HTTP | Latency (ms) | Escalations | Cost Status | Error / Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `smoke-arithmetic` | arithmetic | `fixed_lightweight` | `failed` | `false` | `1` / `2` | `13,800.26` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-arithmetic` | arithmetic | `fixed_advanced` | `failed` | `false` | `1` / `2` | `1,962.48` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-arithmetic` | arithmetic | `adaptive` | `completed` | `true` | `0` / `0` | `178.99` | `0` | `not_applicable` | Answer `8892` via `tool.calculator` (`numeric_answer_matches=true`) |
| `smoke-factual` | factual | `fixed_lightweight` | `failed` | `false` | `1` / `2` | `2,280.30` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-factual` | factual | `fixed_advanced` | `failed` | `false` | `1` / `2` | `1,972.16` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-factual` | factual | `adaptive` | `failed` | `false` | `3` / `6` | `6,087.83` | `2` | `unknown` | Provider calls unreachable; exhausted bounded escalations |
| `smoke-document` | document | `fixed_lightweight` | `failed` | `false` | `1` / `2` | `1,924.15` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-document` | document | `fixed_advanced` | `failed` | `false` | `1` / `2` | `1,885.85` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-document` | document | `adaptive` | `failed` | `false` | `2` / `4` | `3,812.65` | `2` | `unknown` | Provider calls unreachable; exhausted bounded escalations |
| `smoke-compound` | compound | `fixed_lightweight` | `failed` | `false` | `1` / `2` | `1,918.63` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-compound` | compound | `fixed_advanced` | `failed` | `false` | `1` / `2` | `1,928.83` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-compound` | compound | `adaptive` | `failed` | `false` | `2` / `4` | `3,878.16` | `2` | `unknown` | Provider calls unreachable; exhausted bounded escalations |
| `smoke-json` | json | `fixed_lightweight` | `failed` | `false` | `1` / `2` | `1,966.48` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-json` | json | `fixed_advanced` | `failed` | `false` | `1` / `2` | `2,090.84` | `0` | `unknown` | `unreachable`: `Network connection failed (ConnectError).` |
| `smoke-json` | json | `adaptive` | `failed` | `false` | `3` / `6` | `5,948.75` | `2` | `unknown` | Provider calls unreachable; exhausted bounded escalations |
| `smoke-vision` | vision | `fixed_lightweight` | `unsupported` | `false` | `0` / `0` | `0.00` | `0` | `not_applicable` | `unsupported_modality`: Fixed text-only pipeline |
| `smoke-vision` | vision | `fixed_advanced` | `unsupported` | `false` | `0` / `0` | `0.01` | `0` | `not_applicable` | `unsupported_modality`: Fixed text-only pipeline |
| `smoke-vision` | vision | `adaptive` | `failed` | `false` | `1` / `2` | `1,928.34` | `1` | `unknown` | `vision` slot configured; provider call unreachable |

---

## 6. Measured Efficiency Improvements, Trade-offs & Limitations

- **Verified Deterministic-Offload Advantage (`smoke-arithmetic`)**:
  - `adaptive` completed `smoke-arithmetic` in `178.99 ms` with `0` model calls, `0` HTTP attempts, `0` escalations, and `100%` (`1/1`) accuracy (`8892`) without network access, while both `fixed_lightweight` and `fixed_advanced` depended on external Gemini API calls and failed under `ConnectError` (`13,800.26 ms` and `1,962.48 ms` spent across 2 HTTP attempts each).
- **Escalation Cost Overhead Under Provider Unreachability**:
  - Because `adaptive` permits bounded escalation on server/transport failures, the 5 LLM-requiring adaptive cases incurred `11` logical calls (`22` HTTP attempts) and `9` escalations (`1–2` per case) before failing, compared to `5` logical calls (`10` HTTP attempts) on each fixed pipeline. Total session calls (`21`) remained below `max_model_calls = 23`.
- **No Claimed LLM-vs-LLM Improvements**:
  - Because `generativelanguage.googleapis.com` failed DNS resolution during the session, no live LLM responses, token counts, latency comparisons across completed LLM tasks, or equivalent commercial cost savings were obtained for `smoke-factual`, `smoke-document`, `smoke-compound`, `smoke-json`, or `smoke-vision`.
- **Telemetry & Export Caveats**:
  - In `aggregates.adaptive`, `cost_coverage` reads `1.0` (`priced_model_calls: 11`) because `actual_billed_cost_usd` defaults to `0.0` under `NEUROROUTE_BILLING_MODE=free_tier`, even though per-row `cost_status` is `"unknown"` and pricing JSON is unconfigured (`{}`). Commercial equivalent cost remains unknown.
  - Adaptive rows persist `error_category: null` / `error_message: null` in `BenchmarkResultResponse` when the orchestrator catches component errors internally and returns `execution_status: "failed"`, whereas fixed-pipeline rows directly propagate `"unreachable"` / `"Network connection failed (ConnectError)."`.
  - In `benchmark-ecffcc370ae1447fbec3fceb7509cb4f.csv`, the first four metadata columns (`session_id`, `dataset_id`, `dataset_version`, `suite`) are blank in exported rows due to dict-spread ordering in `BenchmarkRunner.export_csv`; the complete session metadata is present in `benchmark-ecffcc370ae1447fbec3fceb7509cb4f.json`.
  - Smoke sample size is `N = 6` (`N = 5` matched) — a smoke validation cohort, not a statistically generalizable benchmark.
