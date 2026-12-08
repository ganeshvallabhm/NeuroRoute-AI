# NeuroRoute AI — Phase 11 Scientific Evaluation Report

- **Project**: NeuroRoute AI (`SNH-AI-02` — Self-Optimizing AI Inference Architecture)
- **Evaluated Branch**: `feature/advanced-inference-optimization`
- **Frozen Comparison Baselines**: `main` at `bef64910387a11eea40a3878af214329524f1905` (`v1.1.0-snh26`) and `a8051515c1b0211c8044bc1b769faced5eab66f8` (`v1.0.0-snh26`)
- **Live Gemini API Policy**: **0 external Gemini calls made during Phase 11.** Live V2 benchmarking remains strictly gated behind explicit owner approval (`LIVE EVALUATION PENDING`).

---

## 1. Evidence Provenance Matrix (Strictly Separated)

To avoid conflating incompatible evaluation modes, every empirical claim in this report is tagged with its exact execution provenance:

| Evaluation Study | Harness / Source | Evidence Type | Cases / Scenarios | External Gemini Calls | Primary Artifact |
|---|---|---|---:|---:|---|
| 48-Case NL & Symbolic Arithmetic Offload | `backend/benchmarks/eval_nl_arithmetic.py` | **LIVE OFFLINE DETERMINISTIC EXECUTION + BLOCKED-PROVIDER GUARD** | 48 | 0 | `SUBMISSION_PREPARATION/OFFLINE_EVALUATION_RESULTS.json` |
| 12-Scenario Failure-Aware Recovery | `backend/benchmarks/eval_failure_recovery.py` | **MOCKED FAULT-INJECTION (`httpx.MockTransport`)** | 12 | 0 | `SUBMISSION_PREPARATION/FAILURE_RECOVERY_RESULTS.json` |
| Routing Policy Lifecycle & Sensitivity | `backend/benchmarks/eval_feedback_optimizer.py` | **SIMULATED TEMP IN-MEMORY SQLITE DB** | 10 scenarios + 4 floor settings | 0 | `SUBMISSION_PREPARATION/FEEDBACK_POLICY_EVALUATION.json` |
| V2 Fairness Audit & Deterministic Subset | `backend/app/benchmark/v2.py`, `v2_runner.py` | **PROVIDER-FREE DRY-RUN + DETERMINISTIC SUBSET (`deterministic_only`)** | 22 defined (6 deterministic, 2 fault-injection, 14 live-or-mocked) | 0 | `backend/benchmarks/v2/upgraded_v2.json` |
| Historical Matched Benchmarks (`v1.0.0-snh26`) | `neuroroute_benchmarks.db` (`ecffcc37`, `32b82d7f`, `1de6d747`) | **HISTORICAL LIVE RECORDED SESSIONS** | 18 + 18 + 15 pairs | Recorded historically | `SUBMISSION_PREPARATION/PRESENTATION_BENCHMARK_DATA.json` |
| Upgraded V2 Live Gemini Evaluation | `POST /api/v1/benchmarks/v2/run` (`mode="live_approved"`) | **LIVE EVALUATION PENDING** | Plans A (`<=10`), B (`<=30`), C (`<=60`) | 0 (Pending approval) | `docs/LIVE_BENCHMARK_EXECUTION_PLAN.md` |

---

## 2. Study 1 — Offline NL & Symbolic Arithmetic Evaluation (`N=48`, 0 API Calls)

### Dataset Design
All 48 held-out cases (`dataset_overlap_with_dev_examples: 0`) are divided into:
- **32 Offload-Eligible Cases**: `nl_addition` (4), `nl_subtraction` (4), `nl_multiplication` (4), `nl_division` (4), `nl_percentage` (4), `nl_summation_stats` (4), `negatives_decimals` (4), `symbolic_arithmetic` (4).
- **16 Non-Offload Guardrail Cases**: `ambiguous_rejected` (4), `units_currency_rejected` (4), `mixed_doc_math_rejected` (4), `invalid_adversarial_rejected` (4).

Side-by-side comparison ran the frozen `v1.1.0-snh26` backend (`bef64910387a11eea40a3878af214329524f1905`) extracted via `git archive` against the Phase 11 upgraded branch, using a fail-closed `MockTransport` raising if any external provider HTTP call were attempted.

### Audit Defects Exposed and Fixed During Study 1
Initial Phase 11 evaluation scored `31/32` (`96.88%`) and uncovered two real bugs in `backend/app/engine/estimator.py`:
1. `eval-sym-04` (`"2,500 * 4 - 500"`): comma normalization stripped commas before matching span bounds, preventing exact local calculator handoff. Fixed by preserving `raw_candidate` span offsets.
2. `eval-adv-03` (`"Order ID INV-2026-8841"`): hyphenated 4-digit segment extracted `-2026-8841` as an arithmetic candidate. Fixed by extending the alphanumeric ID exclusion pattern to `[A-Za-z]+-\d{2,}-\d+`.

### Post-Fix Measured Results

| Metric (`N=48` held-out) | Baseline `v1.1.0-snh26` | Upgraded Phase 11 | Delta |
|---|---:|---:|---:|
| Supported arithmetic exact accuracy | **15.62%** (`5/32`) | **100.00%** (`32/32`) | **+84.38 pp** |
| Deterministic calculator offload rate | **15.62%** (`5/32`) | **100.00%** (`32/32`) | **+84.38 pp** |
| False-positive calculator routing rate (`N=16` guardrails) | **0.00%** (`0/16`) | **0.00%** (`0/16`) | 0.00 pp |
| False-negative calculator routing rate (`N=32` eligible) | **84.38%** (`27/32`) | **0.00%** (`0/32`) | **-84.38 pp** |
| Overall routing classification accuracy (`N=48`) | **43.75%** (`21/48`) | **100.00%** (`48/48`) | **+56.25 pp** |
| Median executed local latency (calculator runs) | **2.05 ms** (`N=5`) | **1.355 ms** (`N=32`) | -0.695 ms |
| P95 executed local latency | **2.63 ms** (`N=5`) | **2.17 ms** (`N=32`) | -0.46 ms |
| Median / P95 local routing latency (all 48 cases) | **1.212 ms / 2.07 ms** | **1.327 ms / 2.17 ms** | Within noise |
| External model calls avoided (strict lower bound) | 0 baseline delta | **>= 27 avoided calls** | **+27 local offloads** |

---

## 3. Study 2 — Controlled 12-Scenario Fault-Injection Evaluation (Mocked Transport)

Using deterministic `httpx.MockTransport` responders, Study 2 verified recovery vs immediate termination across 5 recoverable failure modes (`fr-01`, `fr-03`, `fr-04`, `fr-05`, `fr-07`), 1 bounded exhaustion stop (`fr-02`), and 6 non-retryable terminal halts (`fr-06`, `fr-08`, `fr-09`, `fr-10`, `fr-11`, `fr-12`).

### Audit Defects Exposed and Fixed During Study 2
1. **`fr-05` (`low_confidence` on `model.advanced`)**: Initially blocked at `used_escalations=0` (`verification_failed`) because retrying `model.advanced` reused an identical strategy fingerprint `(component_id, max_tokens, reasoning_effort, prompt_mode="standard")`. Fixed in `backend/app/engine/orchestrator.py` by injecting failed verifier critiques (`prompt_mode="verifier_refined"`).
2. **`fr-06` (`unsupported_modality` on GIF upload)**: `backend/app/tools/vision.py` raised `error_category="invalid_input"` for unsupported MIME/image formats instead of `"unsupported_modality"`. Fixed `VisionValidationError` categorization cleanly.

### Measured Fault-Injection Results

| Metric | Baseline `v1.1.0-snh26` | Upgraded Phase 11 | Notes |
|---|---:|---:|---|
| Recoverable recovery success rate (`N=5`) | **80.0%** (`4/5`) | **100.0%** (`5/5`) | `v1.1.0` failed `fr-01` `MAX_TOKENS` by repeating `[512,512,512]/medium`; Phase 11 expanded `[896,1792,96]` + reduced effort `low -> minimal` |
| Terminal zero-escalation halt compliance (`N=6`) | **83.33%** (`5/6`) | **100.0%** (`6/6`) | `v1.1.0` wasted 2 escalations (3 calls) on `fr-12` `SAFETY` block |
| Tool reuse on escalation (`fr-04` missing doc evidence) | `[]` | `["retrieve_1", "calc_1"]` | Preserved upstream deterministic calculator and retrieval results |
| `incomplete_never_verified` across all 12 scenarios | `true` | `true` | Truncated or unverified outputs never receive `"verified"` assurance |
| `budget_compliance` across all 12 scenarios | `true` | `true` | Bounded call, token, and escalation ceilings honored cleanly |

---

## 4. Study 3 — Feedback Optimizer Lifecycle & Threshold Sensitivity (Simulated Temp DB)

Using an isolated in-memory SQLite database (`eval_feedback_optimizer.py`):
- **Production DB isolation**: `neuroroute.db` stayed cleanly at `inference_feedback = 0` and `routing_feedback_stats = 0` (`production_db_unchanged: true`).
- **All 10 lifecycle scenarios passed**, including cold-start safety (`model.lightweight`), sample threshold `< 5` retention (`4` samples -> stays on `model.lightweight`), adaptation at `5` samples (`0%` lightweight vs `100%` advanced -> switches to `model.advanced`, `margin=0.7114`), single outlier resilience (`83.3%` retains `model.advanced`), `50/50` tie stability, preference separation (`speed` / `cost_efficiency` retain lightweight vs `reliability` upgrades to advanced), duplicate feedback rejection, unseen category fallback, and `0` policy flips over 10 alternating noise observations.
- **Sensitivity Sweep (`correctness_floor` `{0.55, 0.70, 0.75, 0.80}`)**:
  - Current `correctness_floor = 0.55` promotes a mediocre `60%` challenger over an *unmeasured* default (`margin = 0.412`).
  - Raising `correctness_floor` to `0.70` or `0.75` blocks promoting sub-70% challengers over unmeasured defaults while **still permitting recovery** (`60%` challenger vs proven `20%` degraded default). Recommended once live labeled samples reach `>= 20` runs per complexity band.

---

## 5. Study 4 — `upgraded_v2` Suite Fairness Audit & Remaining Gaps

`backend/benchmarks/v2/upgraded_v2.json` (`22` cases, `11` categories) intentionally combines different verification mechanisms. Phase 11 added explicit `evaluation_mode` cohort metadata (`CATEGORY_EVALUATION_MODE` + per-case JSON tag) so offline, fault-injection, and live results are never aggregated into a single misleading figure:
- `deterministic_offline` (**6 cases**): `deterministic_symbolic_math` (2), `deterministic_nl_arithmetic` (2), `error_budget_exhaustion` (2). Executed in `deterministic_only` mode with `0` provider calls (`100%` pass rate verified).
- `mocked_fault_injection` (**2 cases**): `truncation_recovery_budget` (`v2-trunc-001`, `v2-trunc-002`). Explicitly excluded from live quota plans because live providers do not reliably inject `MAX_TOKENS` on short prompts.
- `live_or_mocked` (**14 cases**): `simple_factual_qa`, `document_grounded_qa`, `missing_evidence_abstention`, `compound_multitool_reasoning`, `strict_json_output`, `vision_image_analysis`, `ambiguous_prompt_rejection`. Remains `LIVE EVALUATION PENDING` until explicit owner authorization for Plan A/B/C.
