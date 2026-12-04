# NeuroRoute AI — Phase 6B Final Evaluation Report

**Hackathon**: SpectoV National Hackathon 2026 (`SNH-AI-02`)  
**Session ID**: `1de6d747bddd4482a362acfa71afa0dd`  
**Suite / Version**: `neuroroute-evaluation` (`full`, `v1.0.0`, `20` planned cases / `60` planned pairs)  
**Dataset Content SHA-256**: `0b3ae9b8af89bcf2c18618366fee283ce5bf93b4f42d942ff0c6e4d953fcd6ea`  
**Frozen Source Commit**: `831b5b6429a84ee2fc51127edbc5f007757871ae` (`feature/lovable-ui-integration`)  
**Recorded Timestamps (UTC)**: Created `2026-12-04T12:25:25.587785`, Started `2026-12-04T12:25:25.617131`, Terminated `2026-12-04T12:27:30.704379`  
**Elapsed Session Duration**: `125,085.38 ms` (~`125.09 s`, sequential with `2.0 s` pacing)  
**Session Status**: `quota_exhausted` (`17/60` pairs persisted cleanly; stopped safely without retry upon HTTP `429` on `fact-001` `fixed_advanced`)

> **Preserved Historical Evidence**: Prior Phase 5B outage experiment [`ecffcc370ae1447fbec3fceb7509cb4f`](../ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md) (`18/18` pairs during host DNS failure) and Phase 5C completed smoke baseline [`32b82d7fabd04adbbc803002f2e019f2`](../32b82d7fabd04adbbc803002f2e019f2/BENCHMARK_REPORT.md) (`18/18` pairs, `100%` adaptive accuracy) remain preserved separately without modification.

---

## 1. Frozen Evaluation Protocol & Model Configuration

- **Host Environment**: Windows (PowerShell), Python `3.13.12`, FastAPI (`127.0.0.1:8000`), SQLite WAL mode (`neuroroute_benchmarks.db`, isolated from application `neuroroute.db`).
- **Configured Model Slots** (no credentials exposed):
  - `lightweight`: `gemini` / `gemini-3.5-flash-lite` (`configured: true`)
  - `advanced`: `gemini` / `gemini-3-flash-preview` (`configured: true`)
  - `vision`: `gemini` / `gemini-3.5-flash-lite` (`configured: true`)
  - `verifier`: `gemini` / `gemini-3-flash-preview` (`configured: true`)
- **Resource & Execution Configuration**:
  - `optimization_preference`: `balanced`, `max_model_calls`: `72` (dry-run estimate: `54`), `max_execution_seconds`: `1800`, `case_timeout_seconds`: `90`, `max_provider_attempts`: `2`, `pacing_seconds`: `2`, sequential execution.
  - Phase 6A generation parameters: task-sized `max_tokens` (`96–512` synth, `64–96` verifier, `256` vision) and `GeminiAdapter` `thinkingConfig.thinkingLevel` on `gemini-3*` non-lite slots (`minimal` for speed/verifiers, `low` for balanced single-tool/lookup, `medium` for reasoning).
- **Routing & Grading Integrity**: Routing feedback stats remained frozen at `0` rows (`inference_feedback=0`, `routing_feedback_stats=0` in both `neuroroute.db` and `backend/neuroroute.db`); dataset answer keys and offline graders were unchanged; `export.json` and `export.csv` passed `17/17` metadata parity and `0`-leak secret scanning.
- **Preflight Connectivity**: DNS resolved `generativelanguage.googleapis.com`; single-probe checks connected for `gemini-3.5-flash-lite` (`1,309.81 ms`, `6` tokens) and `gemini-3-flash-preview` (`10,785.43 ms`, `36` tokens).

---

## 2. Planned Evaluation Cohorts vs Actual Coverage Reached

| Cohort | Planned Definition | Actual Coverage in Session `1de6d747bddd4482a362acfa71afa0dd` |
| --- | --- | --- |
| **A. Full Dataset** | All `20` cases (`60` pairs) in `neuroroute-evaluation` v1.0.0 | **Partial (`17/60` pairs persisted)**: `5` full cases (`arith-001..005`), `fact-001` `fixed_lightweight` completed, `fact-001` `fixed_advanced` hit HTTP `429` (`rate_limited`); remaining `43` pairs not executed. |
| **B. Matched Supported Workload** | All common non-vision text cases supported across all 3 pipelines (`18` cases planned) | **`N = 5` completed matched cases (`15` pairs)**: `arith-001` through `arith-005` (`fact-001` excluded from Cohort B because `adaptive` did not run after HTTP `429`). |
| **C. Previously Untested Subset** | `13` unseen cases: `arith-002..005`, `fact-002..004`, `doc-002..004`, `comp-002..003`, `json-002` | **`N = 4` completed cases (`12` pairs)**: `arith-002..005` (`fact-002..004`, `doc-002..004`, `comp-002..003`, `json-002` not reached due to HTTP `429`). |
| **D. Unseen-Image Case** | `vision-002` (`blue_circle.png`, prompt shared with `vision-001` / `smoke-vision`) | **Not reached (`0/3` pairs)** due to early `quota_exhausted` stop at pair `17/60`. |

---

## 3. Cohort A — Full Dataset Partial Results (`17/60` Recorded Pairs)

*Because HTTP `429` stopped execution after `fact-001` `fixed_advanced`, denominator counts differ across pipelines (`6` recorded for fixed pipelines vs `5` for adaptive) and failed latencies are excluded from completed-case percentiles.*

| Metric | Fixed Lightweight (`N=6` pairs) | Fixed Advanced (`N=6` pairs) | NeuroRoute Adaptive (`N=5` pairs) |
| --- | --- | --- | --- |
| **Correctness (Accuracy)** | `6/6` (`100.0%`) | `5/6` (`83.3%`) | `5/5` (`100.0%`) |
| **Task Completion** | `6/6` (`100.0%`) | `5/6` (`83.3%`) | `5/5` (`100.0%`) |
| **Completed-Case Median Latency** | `4,367.73 ms` (`4,367.725 ms`, `6/6`) | `10,154.88 ms` (`5/6` completed) | `3,310.51 ms` (`5/5`) |
| **Completed-Case P95 Latency** | `7,183.06 ms` (`6/6`) | `19,917.14 ms` (`5/6` completed) | `6,812.49 ms` (`5/5`) |
| **Failed Attempt Latency** | None (`0` failed) | `516.19 ms` (`1` failed: `fact-001` HTTP `429`) | None (`0` failed) |
| **Logical Model Calls / HTTP Attempts** | `6` / `6` | `6` / `6` | `3` / `3` (`0` on `arith-001`, `arith-002`) |
| **Tokens (`In / Out / Think / Total`)** | `202 / 167 / 0 / 369` (`6/6` reported) | `172 / 16 / 865 / null` (`5/6` reported; `1` `unknown` due to `429`) | `37 / 43 / 0 / 80` (`5/5` accounted: `3` measured + `2` `zero_call_token_cases`) |
| **Escalations** | `0` | `0` | `0` |
| **Unsupported Modalities Observed** | `0` (vision not reached) | `0` (vision not reached) | `0` (vision not reached) |
| **Cost Coverage (`cost_coverage`)** | `0.0` (`0` priced / `6` unknown) | `0.0` (`0` priced / `6` unknown) | `0.0` (`0` priced / `3` unknown; `2` `not_applicable`) |

---

## 4. Cohort B — Matched Common Workload (`N = 5` Cases: `arith-001`–`arith-005`, `15` Pairs)

| Metric | Fixed Lightweight | Fixed Advanced | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness & Completion** | `5/5` (`100.0%`) | `5/5` (`100.0%`) | `5/5` (`100.0%`) |
| **Completed Median Latency** | `4,496.36 ms` | `10,154.88 ms` | **`3,310.51 ms`** (`-26.4%` vs lightweight, `-67.4%` vs advanced) |
| **Completed P95 Latency** | `7,183.06 ms` | `19,917.14 ms` | **`6,812.49 ms`** |
| **Logical Calls / HTTP Attempts** | `5` / `5` | `5` / `5` | **`3` / `3`** (`-40.0%` model calls; `2` AST calculator offloads) |
| **Tokens (`In / Out / Think / Total`)** | `172 / 165 / 0 / 337` | `172 / 16 / 865 / 1,053` | **`37 / 43 / 0 / 80`** (`-76.3%` vs lightweight, `-92.4%` vs advanced; `2` known-zero cases) |
| **Escalations** | `0` | `0` | `0` |
| **Cost Coverage** | `0.0` (`5` unknown) | `0.0` (`5` unknown) | `0.0` (`3` unknown, `2` `not_applicable`) |

---

## 5. Cohort C — Previously Untested Subset Reached (`N = 4` Cases: `arith-002`–`arith-005`, `12` Pairs)

*Note: Remaining `9` unseen text cases and unseen-image `vision-002` were not reached before `quota_exhausted`.*

| Metric | Fixed Lightweight | Fixed Advanced | NeuroRoute Adaptive |
| --- | --- | --- | --- |
| **Correctness & Completion** | `4/4` (`100.0%`) | `4/4` (`100.0%`) | `4/4` (`100.0%`) |
| **Completed Median Latency** | `3,693.72 ms` | `10,795.76 ms` | `3,812.54 ms` |
| **Completed P95 Latency** | `7,183.06 ms` | `19,917.14 ms` | `6,812.49 ms` |
| **Logical Calls / HTTP Attempts** | `4` / `4` | `4` / `4` | `3` / `3` (`arith-002` offloaded in `11.11 ms` / `0` calls) |
| **Tokens (`In / Out / Think / Total`)** | `139 / 84 / 0 / 223` | `139 / 12 / 490 / 641` | **`37 / 43 / 0 / 80`** (`-64.1%` vs lightweight, `-87.5%` vs advanced) |

---

## 6. Per-Pair Execution Records (All 17 Persisted Pairs)

| Pair # | Case ID | Pipeline | Status | Passed | Model | Calls / HTTP | Latency (ms) | Tokens (`In/Out/Think/Tot`) | Cost Status | Error / Execution Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `arith-001` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `4,496.36` | `33 / 81 / - / 114` | `unknown` | Step-by-step response -> `8,892` |
| 2 | `arith-001` | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `7,086.79` | `33 / 4 / 375 / 412` | `unknown` | `8892` |
| 3 | `arith-001` | `adaptive` | `completed` | `true` | `none` (`tool.calculator`) | **`0` / `0`** | **`25.87`** | `0 / 0 / 0 / 0` | `not_applicable` | Deterministic AST `8892` (`zero_call_token_cases`) |
| 4 | `arith-002` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `6,014.28` | `36 / 58 / - / 94` | `unknown` | Step-by-step -> `100` |
| 5 | `arith-002` | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `4,617.42` | `36 / 3 / 144 / 183` | `unknown` | `100` |
| 6 | `arith-002` | `adaptive` | `completed` | `true` | `none` (`tool.calculator`) | **`0` / `0`** | **`11.11`** | `0 / 0 / 0 / 0` | `not_applicable` | Deterministic AST `100` |
| 7 | `arith-003` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `7,183.06` | `33 / 2 / - / 35` | `unknown` | `12` |
| 8 | `arith-003` | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `19,917.14` | `33 / 2 / 108 / 143` | `unknown` | `12` |
| 9 | `arith-003` | `adaptive` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `6,812.49` | `11 / 13 / - / 24` | `unknown` | Worded `"Divide 144 by 12."` routed cleanly to lightweight (`12`) |
| 10 | `arith-004` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `1,221.32` | `36 / 5 / - / 41` | `unknown` | `1,625` |
| 11 | `arith-004` | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `11,436.64` | `36 / 5 / 88 / 129` | `unknown` | `1,625` |
| 12 | `arith-004` | `adaptive` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `3,310.51` | `14 / 18 / - / 32` | `unknown` | Worded `"Add 1,250 and 375."` routed cleanly to lightweight (`1,625`) |
| 13 | `arith-005` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `1,373.16` | `34 / 19 / - / 53` | `unknown` | `20` |
| 14 | `arith-005` | `fixed_advanced` | `completed` | `true` | `gemini-3-flash-preview` | `1` / `1` | `10,154.88` | `34 / 2 / 150 / 186` | `unknown` | `20` |
| 15 | `arith-005` | `adaptive` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `4,314.57` | `12 / 12 / - / 24` | `unknown` | Worded `"2.5 multiplied by 8"` routed cleanly to lightweight (`20`) |
| 16 | `fact-001` | `fixed_lightweight` | `completed` | `true` | `gemini-3.5-flash-lite` | `1` / `1` | `4,239.09` | `30 / 2 / - / 32` | `unknown` | `Lisbon` |
| 17 | `fact-001` | `fixed_advanced` | **`failed`** | `false` | `gemini-3-flash-preview` | `1` / `1` | `516.19` | `- / - / - / -` | `unknown` | `rate_limited`: Gemini API HTTP `429` quota exceeded (`0` retries) |

---

## 7. Valid Before/After Comparison (Strict Paired Cases Only)

- **Strictly Paired Case (`arith-001` vs Phase 5C `smoke-arithmetic`, identical prompt `"Calculate 247 * 36."`)**:
  - `adaptive`: `1/1` pass (`8892`) in both sessions (`27.72 ms` before vs `25.87 ms` after; `0` model calls, `0` HTTP attempts, `0` escalations; Phase 6A fixed `total_tokens` telemetry from `null` to explicit `0`).
  - `fixed_lightweight`: `1/1` pass both runs (`2,723.54 ms`, `47` tokens before vs `4,496.36 ms`, `114` tokens after — demonstrating natural provider latency and response-length variance).
  - `fixed_advanced`: `1/1` pass both runs (`10,875.62 ms`, `412` tokens including `375` thinking before vs `7,086.79 ms`, `412` tokens including `375` thinking after).
- **No Unpaired Aggregate Comparison**: The partial `N=5`–`6` arithmetic-heavy slice from `1de6d747bddd4482a362acfa71afa0dd` is **not** comparable to the `N=5`/`N=6` mixed-category Phase 5C smoke benchmark. Live post-optimization measurements for `doc-001`, `comp-001`, `vision-001`, `vision-002`, and `fact-001` (`adaptive`) could not be collected because Gemini free-tier quota (`HTTP 429`) halted the session at pair `17/60`.

---

## 8. Key Trade-offs, Failures & Honest Limitations

1. **Verified Token & Call Savings on Matched Arithmetic (`N=5`)**:
   - Adaptive matched `100%` accuracy (`5/5`) while cutting calls (`3` vs `5`), cutting tokens by `76.3%` vs `fixed_lightweight` (`80` vs `337`) and `92.4%` vs `fixed_advanced` (`80` vs `1,053`), and achieving `-26.4%` faster median latency than lightweight (`3,310.51 ms` vs `4,496.36 ms`). `arith-001` and `arith-002` finished in `25.87 ms` and `11.11 ms` with `0` provider tokens.
2. **Worded Arithmetic Coverage Limitation (`arith-003`..`arith-005`)**:
   - Consistent with the complexity estimator's documented rule heuristic, worded phrases lacking symbolic operators (`"Divide 144 by 12."`, `"Add 1,250 and 375."`, `"What is 2.5 multiplied by 8?"`) produced `extracted_math_expression=null` and fell back cleanly to `model.lightweight` (`1` call each, `0` escalations, `24–32` tokens, `100%` pass) rather than `tool.calculator`. Because no model call hit a slow verifier on `arith-003..005`, Cohort C adaptive median (`3,812.54 ms`) was marginally slower (`+118.82 ms`) than `fixed_lightweight` (`3,693.72 ms`) despite saving `64.1%` of tokens (`80` vs `223`).
3. **Free-Tier Quota Exhaustion (`HTTP 429`)**:
   - After preflight probes + earlier smoke runs, Gemini free-tier quota (`HTTP 429`) triggered on pair `17/60` (`fact-001` `fixed_advanced`). NeuroRoute enforced `0` retries (`http_attempts: 1`), transitioned cleanly to `quota_exhausted`, preserved all `17` records, and left `0` rows in routing feedback tables.
4. **Cost & Aggregate Telemetry Integrity**:
   - Under `NEUROROUTE_BILLING_MODE=free_tier` with empty pricing JSON, `cost_coverage` is `0.0` (`priced_model_calls: 0`) for all pipelines; zero dollar savings are claimed.
   - Phase 6A token accounting accurately reported `total_tokens: 80` (`zero_call_token_cases: 2`, `unknown_token_cases: 0`) for adaptive Cohort A/B while preserving `total_tokens: null` (`unknown_token_cases: 1`) for `fixed_advanced` Cohort A due to the HTTP `429` failure.

---

## 9. Sanitized Evidence Artifacts

- [benchmark-1de6d747bddd4482a362acfa71afa0dd.json](./benchmark-1de6d747bddd4482a362acfa71afa0dd.json)
- [benchmark-1de6d747bddd4482a362acfa71afa0dd.csv](./benchmark-1de6d747bddd4482a362acfa71afa0dd.csv)
