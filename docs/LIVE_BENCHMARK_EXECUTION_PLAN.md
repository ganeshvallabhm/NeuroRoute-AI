# NeuroRoute AI — Quota-Conscious Live V2 Benchmark Execution Plan

- **Status**: **LIVE EVALUATION PENDING — ZERO LIVE CALLS EXECUTED IN PHASE 11**
- **Approval Gate Enforced in Code**: `POST /api/v1/benchmarks/v2/run` with `mode="live_approved"` rejects execution with `HTTP 400` unless `owner_approved=true` and `hard_max_external_calls` is within the plan ceiling.
- **API Inspection Endpoint (0 external calls)**: `GET /api/v1/benchmarks/v2/live-plans`

---

## 1. Suite Partitioning & Safety Controls (`neuroroute-upgraded-v2` v2.0.0)

| Evaluation Mode Cohort | Count | Categories | Live Execution Policy |
|---|---:|---|---|
| `deterministic_offline` | **6** | `deterministic_symbolic_math` (2), `deterministic_nl_arithmetic` (2), `error_budget_exhaustion` (2) | Included in all plans at **0 external API calls**; runnable anytime via `mode="deterministic_only"` |
| `mocked_fault_injection` | **2** | `truncation_recovery_budget` (`v2-trunc-001`, `v2-trunc-002`) | **Excluded from live plans** — deterministic `MAX_TOKENS` recovery requires fault injection rather than unseeded live requests |
| `live_or_mocked` | **14** | `simple_factual_qa`, `document_grounded_qa`, `missing_evidence_abstention`, `compound_multitool_reasoning`, `strict_json_output`, `vision_image_analysis`, `ambiguous_prompt_rejection` | Eligible ONLY under explicit owner-approved bounded plans |

### Built-In Runtime Protections (`backend/app/benchmark/v2_runner.py`)
1. **Ephemeral `:memory:` SQLite execution**: V2 runner creates a short-lived `:memory:` SQLAlchemy session and `AdaptiveInferenceOrchestrator` — zero writes to `neuroroute.db` (`inference_feedback`, `routing_feedback_stats`) and zero mutations to the 3 historical sessions in `neuroroute_benchmarks.db`.
2. **Pre-dispatch `hard_max_external_calls` enforcement**: Checked before every live case; halts cleanly (`status="partial_budget_stopped"`) without exceeding cap.
3. **Immediate `HTTP 429` Quota Circuit Breaker (`stop_on_429=true`)**: Aborts remaining execution on the first rate-limit signal (`status="halted_429_rate_limited"`).
4. **Pacing Guard (`cooldown_seconds=1.5`)**: Sleeps cleanly between provider HTTP attempts.

---

## 2. Three Approval-Gated Live Execution Options

| Option | Target Pipelines | Offline + Live Cases | Estimated Attempts | Hard Max Cap | Purpose |
|---|---|---:|---:|---:|---|
| **Plan A (RECOMMENDED)** `plan_a_minimal_smoke` | `adaptive` | 6 offline + **7** live (`v2-fact-001`, `v2-doc-001`, `v2-miss-001`, `v2-comp-001`, `v2-json-001`, `v2-vis-001`, `v2-ambig-001`) | **8** | **10** | Fastest low-quota proof across all 7 live capability types under `balanced` preference |
| **Plan B** `plan_b_matched_comparison` | `fixed_advanced`, `adaptive` | 6 offline + **7** live per pipeline | **18** (`adaptive=8`, `fixed_advanced=10`, vision unsupported on fixed) | **30** | Matched side-by-side live offload call savings & latency vs `fixed_advanced` |
| **Plan C** `plan_c_extended_sweep` | `fixed_lightweight`, `fixed_advanced`, `adaptive` | 6 offline + **14** live per pipeline (full 20 non-fault cases) | **48** (`16` per pipeline; vision unsupported on both fixed slots) | **60** | Complete 3-pipeline held-out V2 non-fault comparison |

---

## 3. Exact Commands Ready Upon Owner Authorization

Only run ONE command below **after** explicitly confirming sufficient free-tier quota:

```powershell
# Plan A (RECOMMENDED <= 10 external attempts)
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/benchmarks/v2/run" `
  -ContentType "application/json" `
  -Body '{"mode":"live_approved","owner_approved":true,"plan_id":"plan_a_minimal_smoke","pipelines":["adaptive"],"optimization_preference":"balanced","hard_max_external_calls":10,"cooldown_seconds":1.5,"stop_on_429":true,"persist_results":true}'
```
