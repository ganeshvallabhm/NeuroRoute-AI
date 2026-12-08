# NeuroRoute AI — Baseline (`v1.0.0`/`v1.1.0-snh26`) vs Upgraded (`feature/advanced-inference-optimization`) Comparison

Every metric below preserves strict separation by evaluation mode (`LIVE OFFLINE`, `MOCKED FAULT-INJECTION`, `SIMULATED TEMP DB`, `HISTORICAL LIVE`, and `LIVE EVALUATION PENDING`). Zero unmeasured values are extrapolated across modes.

---

## 1. Architectural & Capability Evolution

| Capability Axis | Frozen Baseline (`v1.1.0-snh26` / `bef6491`) | Upgraded Phase 11 (`feature/advanced-inference-optimization`) |
|---|---|---|
| Local Arithmetic Offload | Symbolic expressions only (`5/32` on held-out `N=48`) | Symbolic + natural-language arithmetic + comma-grouped math (`32/32` on `N=48`, `0/16` false positives on ID/code/ambiguous prompts) |
| Truncation (`MAX_TOKENS`) Recovery | Fixed token allocation across retries (`[512, 512, 512]`, failed `fr-01`) | Budget expansion + reasoning effort reduction (`[896, 1792, 96]`, `low -> minimal`), unique strategy fingerprinting |
| Failure-Aware Escalation | Wasted 2 escalations (`3` calls) on `SAFETY` filter (`fr-12`); blocked on `advanced` verifier fail (`fr-05`) | 10-category `FAILURE_RECOVERY_MATRIX`; 0-escalation immediate halt on terminal errors; `verifier_refined` critique injection on `fr-05`; `unsupported_modality` classification in `vision.py` |
| Upstream Tool Reuse | Escalations rebuilt without explicitly surfacing reused node IDs | `reused_node_ids` (`["retrieve_1", "calc_1"]`) preserved cleanly across recovery passes |
| Evaluation Suite Fairness | 20-case `v1` + unpartitioned 22-case `v2` dry-run | Explicit `evaluation_mode` cohorts (`deterministic_offline=6`, `mocked_fault_injection=2`, `live_or_mocked=14`), bounded V2 runner, HTTP `429` auto-stop, approval gates |
| Routing Policy Simulation & UI | Live-DB dependent feedback panel (`0` rows) | Isolated in-memory 6-step evaluation endpoint (`SIMULATED TEMP DB`), Phase 11 comparative bar charts, `LIVE OFFLINE` / `MOCKED` / `HISTORICAL` provenance tags |

---

## 2. Quantitative Side-by-Side Results

### A. Offline 48-Case Arithmetic Offload (`LIVE OFFLINE · 0 API Calls`)
Source: `SUBMISSION_PREPARATION/OFFLINE_EVALUATION_RESULTS.json` (`eval_nl_arithmetic.py`).

| Metric | `v1.1.0-snh26` | Phase 11 Upgraded | Delta |
|---|---:|---:|---:|
| Supported offload & exact accuracy (`N=32`) | 15.62% (5/32) | **100.00% (32/32)** | **+84.38 pp** |
| False-positive offload on guardrails (`N=16`) | 0.00% (0/16) | **0.00% (0/16)** | 0.00 pp |
| Overall routing classification (`N=48`) | 43.75% (21/48) | **100.00% (48/48)** | **+56.25 pp** |
| Median executed local latency | 2.05 ms | **1.355 ms** | -0.695 ms |
| External calls avoided lower bound | — | **27 additional offloads** | **+27 calls saved** |

### B. Controlled 12-Scenario Fault Injection (`MOCKED FAULT-INJECTION · 0 Live Calls`)
Source: `SUBMISSION_PREPARATION/FAILURE_RECOVERY_RESULTS.json` (`eval_failure_recovery.py`).

| Metric | `v1.1.0-snh26` | Phase 11 Upgraded | Key Behavioral Difference |
|---|---:|---:|---|
| Recoverable scenarios succeeded (`N=5`) | 80.0% (4/5) | **100.0% (5/5)** | `fr-01` (`MAX_TOKENS`) now adapts tokens & effort instead of repeating `[512,512,512]` |
| Terminal zero-escalation halts (`N=6`) | 83.33% (5/6) | **100.0% (6/6)** | `fr-12` (`SAFETY`) now halts at `0` escalations; `fr-06` GIF classified `unsupported_modality` |
| `fr-04` missing doc evidence reuse | `[]` | `["retrieve_1", "calc_1"]` | Calculator and retriever node outputs reused without redundant re-execution |
| `fr-05` `model.advanced` low-confidence | Repeated strategy `medium/768` | Injected `verifier_refined` critique | Prevents duplicate strategy fingerprint lock on advanced slot |

### C. Historical Live Reference Baselines (`v1.0.0-snh26` / `HISTORICAL LIVE`)
Preserved untouched in `neuroroute_benchmarks.db` and `SUBMISSION_PREPARATION/PRESENTATION_BENCHMARK_DATA.json`:
1. **`32b82d7fabd04adbbc803002f2e019f2`** (`neuroroute-smoke`, `N=5` matched text cases, pre-Phase-6A):
   - Accuracy: `fixed_lightweight` **80%** (4/5), `fixed_advanced` **100%** (5/5), `adaptive` **100%** (5/5).
   - Honest trade-off: pre-optimization `adaptive` used `10` logical calls / `2,464` tokens / `19,270.16 ms` median vs `fixed_advanced` (`5` calls / `1,357` tokens / `9,856.45 ms`) due to unconditional verifier passes now gated by task-aware stopping.
2. **`1de6d747bddd4482a362acfa71afa0dd`** (`Cohort B: arith-001..005`, `N=5` matched arithmetic):
   - Accuracy: **100%** (`5/5`) across all three pipelines.
   - Median latency: `adaptive` **3,310.51 ms** vs `fixed_lightweight` **4,496.36 ms** (**-26.4%**) and `fixed_advanced` **10,154.88 ms** (**-67.4%**).
   - Model calls: `adaptive` **3** vs `5` each (**-40.0%**).
   - Provider tokens: `adaptive` **80** vs `fixed_lightweight` **337** (**-76.3%**) and `fixed_advanced` **1,053** (**-92.4%**).
3. **`ecffcc370ae1447fbec3fceb7509cb4f`** (DNS host outage condition, `N=5` text):
   - Fixed baselines scored **0% (0/5)**; adaptive completed **20% (1/5)** locally on `arith-001` (`178.99 ms`, `0` model tokens) despite full network DNS failure.

### D. Pending Comparison (Honest Boundary)
Live end-to-end execution of `neuroroute-upgraded-v2` across `Plan A` (`<=10` attempts), `Plan B` (`<=30` attempts), or `Plan C` (`<=60` attempts) remains **pending explicit owner authorization** so no free-tier Gemini quota was consumed prior to submission review.
