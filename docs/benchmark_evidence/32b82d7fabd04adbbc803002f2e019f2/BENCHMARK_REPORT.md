# NeuroRoute AI — Phase 5C Live Smoke Benchmark Report

**Hackathon**: SpectoV National Hackathon 2026 (`SNH-AI-02`)  
**Session ID**: `32b82d7fabd04adbbc803002f2e019f2`  
**Suite / Version**: `neuroroute-smoke` (`smoke`, `v1.0.0`, 6 cases, 18 case/pipeline pairs)  
**Benchmark Execution Git Commit**: `669b63e8140226c94e3c5ac310766d67c37ea9b0` (`feature/lovable-ui-integration`)  
**Recorded Timestamps (UTC)**: Created `2026-12-04T11:42:54.276321`, Started `2026-12-04T11:42:54.315310`, Completed `2026-12-04T11:46:10.033660`  
**Elapsed Session Duration**: `195,715.95 ms` (~`195.72 s`, sequential with `2.0 s` pacing)  
**Session Status**: `completed` (`18/18` pairs persisted cleanly)

> **Historical Outage Session Preserved**: Prior Phase 5B smoke session [`ecffcc370ae1447fbec3fceb7509cb4f`](../ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md) (`18/18` pairs recorded during host DNS outage `ConnectError` where adaptive arithmetic still completed deterministically in `178.99 ms`) remains preserved untouched as a provider-outage resilience record.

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
- **Preflight Connectivity Verification**: Host DNS resolution for `generativelanguage.googleapis.com` succeeded and minimal single-probe checks verified both distinct configured models (`gemini-3.5-flash-lite` in `1385.86 ms`; `gemini-3-flash-preview` in `7123.48 ms`).

---

## 2. Evaluation Methodology & Data Integrity

- **Pipelines Evaluated Sequentially** (`fixed_lightweight` -> `fixed_advanced` -> `adaptive` per case):
  1. `fixed_lightweight`: single direct call to `lightweight` slot with query + synthetic document context for text cases; marks image cases `unsupported`.
  2. `fixed_advanced`: single direct call to `advanced` slot with query + synthetic document context for text cases; marks image cases `unsupported`.
  3. `adaptive`: full `AdaptiveInferenceOrchestrator` (heuristic complexity estimator, dynamic DAG planner & cycle/allowlist validator, AST deterministic calculator `tool.calculator`, lexical TF-IDF retrieval `tool.tfidf_retriever` on isolated benchmark documents, `tool.vision_handler`, `model.verifier`, and provider-aware bounded escalation).
- **Offline Grading**: Deterministic objective checks without LLM judging (`numeric_answer_matches` for arithmetic/compound, normalized `accepted_answer_matches` + `document_evidence_present` for factual/document, `valid_json` + `json_matches_expected` for strict JSON, `accepted_answer_matches` for vision).
- **Zero Feedback Contamination**: Verified `0` rows in `inference_feedback` and `0` rows in `routing_feedback_stats` across both `neuroroute.db` and `backend/neuroroute.db`.
- **CSV & Cost Audit**: Verified all `18/18` rows in CSV export populate `session_id`, `dataset_id`, `dataset_version`, `suite`, and `passed` matching JSON `grade.passed`, with `0` credential leaks. Under `NEUROROUTE_BILLING_MODE=free_tier` with empty USD rate card, live model calls carry `cost_status="unknown"`, giving `cost_coverage: 0.0` and `priced_model_calls: 0` (dollar cost savings are not claimed).

---

## 3. Summary A — Matched Three-Pipeline Comparison (`N = 5` Common Supported Text Cases)

*Excludes `smoke-vision` because `fixed_lightweight` and `fixed_advanced` do not support image inputs (`unsupported`), ensuring identical workloads across all three pipelines (`smoke-arithmetic`, `smoke-factual`, `smoke-document`, `smoke-compound`, `smoke-json`).*

| Metric | Fixed Lightweight (`gemini-3.5-flash-lite`) | Fixed Advanced (`gemini-3-flash-preview`) | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness (Accuracy)** | `4/5` (`80.0%`) | `5/5` (`100.0%`) | **`5/5` (`100.0%`)** |
| **Task Completion** | `5/5` (`100.0%`) | `5/5` (`100.0%`) | `5/5` (`100.0%`) |
| **Completed Median Latency** | `2,723.54 ms` | `9,856.45 ms` | `19,270.16 ms` |
| **Completed P95 Latency** | `5,475.49 ms` | `10,875.62 ms` | `52,561.16 ms` |
| **Completed Mean Latency** | `2,997.76 ms` | `9,533.76 ms` | `18,862.56 ms` |
| **Logical Model Calls** | `5` | `5` | `10` (`0` arithmetic, `10` across 4 cases) |
| **Provider HTTP Attempts** | `5` | `5` | `11` (`1` transient retry on `smoke-document`) |
| **Escalations** | `0` | `0` | `4` (`smoke-document`: 2, `smoke-compound`: 1, `smoke-json`: 1) |
| **Reported Input Tokens** | `337` (`5/5` cases) | `337` (`5/5` cases) | `1,000` (`4/5` LLM cases) |
| **Reported Output Tokens** | `110` (`5/5` cases) | `80` (`5/5` cases) | `207` (`4/5` LLM cases) |
| **Reported Thinking Tokens** | `0` (`none`) | `940` (`5/5` cases) | `1,257` (`3/5` advanced-model cases) |
| **Total Tokens (Reported Sum)** | `447` (`5/5` cases) | `1,357` (`5/5` cases) | `2,464` (`4/5` cases; aggregate `total_tokens: null` due to `0`-call arithmetic) |
| **Cost Coverage (`cost_coverage`)** | `0.0` (`0` priced / `5` unknown) | `0.0` (`0` priced / `5` unknown) | `0.0` (`0` priced / `10` unknown; `1` `not_applicable`) |

---

## 4. Summary B — Overall Capability Coverage (`N = 6` Full Smoke Suite, Including Vision)

*Includes `smoke-vision` to measure multimodal coverage alongside text-case outcomes.*

| Metric | Fixed Lightweight | Fixed Advanced | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness (Accuracy)** | `4/6` (`66.7%`) | `5/6` (`83.3%`) | **`6/6` (`100.0%`)** |
| **Task Completion** | `5/6` (`83.3%`) | `5/6` (`83.3%`) | **`6/6` (`100.0%`)** |
| **Unsupported Modality Cases** | `1/6` (`smoke-vision`) | `1/6` (`smoke-vision`) | **`0/6`** |
| **Failed Execution Cases** | `0/6` | `0/6` | `0/6` |
| **Completed Median Latency** | `2,723.54 ms` (`5` completed) | `9,856.45 ms` (`5` completed) | `10,812.10 ms` (`10,812.095 ms`, `6` completed) |
| **Completed P95 Latency** | `5,475.49 ms` (`5` completed) | `10,875.62 ms` (`5` completed) | `52,561.16 ms` (`6` completed) |
| **Completed Mean Latency** | `2,997.76 ms` (`5` completed) | `9,533.76 ms` (`5` completed) | `16,111.14 ms` (`6` completed) |
| **Logical Calls / HTTP Attempts** | `5` / `5` | `5` / `5` | `11` / `12` |
| **Escalations** | `0` | `0` | `4` |
| **Reported Tokens (`In / Out / Think / Total`)** | `337 / 110 / 0 / 447` (`5/6` cases) | `337 / 80 / 940 / 1,357` (`5/6` cases) | `2,098 / 214 / 1,257 / 3,569` (`5/6` cases; aggregate `null` due to arithmetic) |
| **Cost Coverage (`cost_coverage`)** | `0.0` (`0` priced / `5` unknown; `1` `not_applicable`) | `0.0` (`0` priced / `5` unknown; `1` `not_applicable`) | `0.0` (`0` priced / `11` unknown; `1` `not_applicable`) |

---

## 5. Individual Case Outcomes (All 18 Persisted Pairs)

| Case ID | Category | Pipeline | Status | Passed | Model Used | Calls / HTTP | Latency (ms) | Tokens (`In/Out/Think/Tot`) | Escalations | Cost Status | Grade / Failure Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `smoke-arithmetic` | arithmetic | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `2,723.54` | `33 / 14 / - / 47` | `0` | `unknown` | `"247 * 36 = 8,892"` |
| `smoke-arithmetic` | arithmetic | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `10,875.62` | `33 / 4 / 375 / 412` | `0` | `unknown` | `"8892"` |
| `smoke-arithmetic` | arithmetic | `adaptive` | `completed` | `true` | `none` (`tool.calculator`) | **`0` / `0`** | **`27.72`** | `- / - / - / -` | `0` | `not_applicable` | Deterministic AST `"8892"` |
| `smoke-factual` | factual | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `1,685.14` | `30 / 2 / - / 32` | `0` | `unknown` | `"Lisbon"` |
| `smoke-factual` | factual | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `8,503.87` | `30 / 2 / 72 / 104` | `0` | `unknown` | `"Lisbon"` |
| `smoke-factual` | factual | `adaptive` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | **`1,470.76`** | `8 / 9 / - / 17` | `0` | `unknown` | `"The capital of Portugal is **Lisbon**."` |
| `smoke-document` | document | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `1,268.08` | `109 / 20 / - / 129` | `0` | `unknown` | `"90 days"` grounded |
| `smoke-document` | document | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `9,856.45` | `109 / 20 / 149 / 278` | `0` | `unknown` | `"90 days"` grounded |
| `smoke-document` | document | `adaptive` | `completed` | `true` | `gemini-3-flash-preview` | `4` / `5` | `52,561.16` | `470 / 55 / 521 / 1,046` | `2` | `unknown` | Passed after 2 escalations & 1 HTTP retry |
| `smoke-compound` | compound | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `5,475.49` | `125 / 58 / - / 183` | `0` | `unknown` | `"24"` kits grounded |
| `smoke-compound` | compound | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `10,345.51` | `125 / 43 / 205 / 373` | `0` | `unknown` | `"24"` kits grounded |
| `smoke-compound` | compound | `adaptive` | `completed` | `true` | `gemini-3-flash-preview` | `2` / `2` | `19,270.16` | `410 / 106 / 585 / 1,101` | `1` | `unknown` | `"24"` kits + chunk citation (`1` escalation) |
| `smoke-json` | json | `fixed_lightweight` | `completed` | **`false`** | `gemini-3.5-flash-lite` | `1` / `1` | `3,836.57` | `40 / 16 / - / 56` | `0` | `unknown` | Wrapped JSON in ```` ```json ```` fence (`valid_json=false`) |
| `smoke-json` | json | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `8,087.37` | `40 / 11 / 139 / 190` | `0` | `unknown` | Strict raw JSON matched |
| `smoke-json` | json | `adaptive` | `completed` | **`true`** | `gemini-3-flash-preview` | `3` / `3` | `20,983.00` | `112 / 37 / 151 / 300` | `1` | `unknown` | Bounded escalation recovered strict JSON |
| `smoke-vision` | vision | `fixed_lightweight` | `unsupported` | `false` | `none` | `0` / `0` | `0.01` | `- / - / - / -` | `0` | `not_applicable` | `unsupported_modality`: fixed text-only pipeline |
| `smoke-vision` | vision | `fixed_advanced` | `unsupported` | `false` | `none` | `0` / `0` | `0.01` | `- / - / - / -` | `0` | `not_applicable` | `unsupported_modality`: fixed text-only pipeline |
| `smoke-vision` | vision | `adaptive` | `completed` | **`true`** | `gemini-3.5-flash-lite` | `1` / `1` | **`2,354.03`** | `1,098 / 7 / - / 1,105` | `0` | `unknown` | `"The image shows a red triangle."` |

---

## 6. Measured Gains, Trade-offs & Honest Limitations

1. **Deterministic Arithmetic Offload (`smoke-arithmetic`)**:
   - Adaptive solved `247 * 36 = 8892` locally via AST `tool.calculator` in `27.72 ms` with `0` model calls and `0` HTTP attempts — **98.98% lower latency than `fixed_lightweight`** (`2,723.54 ms`) and **99.75% lower latency than `fixed_advanced`** (`10,875.62 ms`), with `100%` model-call reduction.
2. **Simple Query Routing Efficiency (`smoke-factual`)**:
   - Adaptive stayed on `gemini-3.5-flash-lite` (`0` escalations, `1,470.76 ms`, `17` total tokens) — **82.70% faster** (`1,470.76 ms` vs `8,503.87 ms`) and **83.65% fewer total tokens** (`17` vs `104`) than `fixed_advanced`.
3. **Reliability Recovery via Verification & Escalation (`smoke-json`)**:
   - `fixed_lightweight` failed `smoke-json` (`4/5` matched accuracy) because it emitted Markdown code fences around JSON (`valid_json=false`), whereas `adaptive` escalated (`escalations=1`) to `gemini-3-flash-preview` and achieved **100.0% matched accuracy (`5/5`)** — matching `fixed_advanced` (`+20.0` percentage points over `fixed_lightweight`).
4. **Multimodal Coverage Advantage (`smoke-vision`)**:
   - Only `adaptive` supported the vision task (`100.0%` overall accuracy `6/6` and `100.0%` completion `6/6`), whereas both fixed pipelines rejected `smoke-vision` as `unsupported_modality` (`66.7%` lightweight and `83.3%` advanced overall accuracy).
5. **Measured Latency & Call Overhead Trade-off**:
   - Adaptive's multi-node verification and escalation policies introduced higher latency and token volume on `smoke-document` (`52,561.16 ms`, `4` calls / `5` HTTP attempts / `2` escalations), `smoke-compound` (`19,270.16 ms`, `2` calls / `1` escalation), and `smoke-json` (`20,983.00 ms`, `3` calls / `1` escalation). As a result, matched-5 median latency (`19,270.16 ms`) and P95 latency (`52,561.16 ms`) were higher than `fixed_advanced` (`9,856.45 ms` / `10,875.62 ms`) and `fixed_lightweight` (`2,723.54 ms` / `5,475.49 ms`).
6. **Cost Attribution & Sample Size Caveats**:
   - Under `NEUROROUTE_BILLING_MODE=free_tier` with empty pricing JSON, `cost_coverage` is `0.0` (`priced_model_calls: 0`), so no dollar cost savings are claimed.
   - `N = 6` (`N = 5` matched) is a controlled smoke benchmark validating end-to-end orchestration and trade-offs; statistically robust evaluation requires running the full `20`-case `neuroroute-full` dataset.

---

## 7. Sanitized Evidence Files

- [benchmark-32b82d7fabd04adbbc803002f2e019f2.json](./benchmark-32b82d7fabd04adbbc803002f2e019f2.json)
- [benchmark-32b82d7fabd04adbbc803002f2e019f2.csv](./benchmark-32b82d7fabd04adbbc803002f2e019f2.csv)
