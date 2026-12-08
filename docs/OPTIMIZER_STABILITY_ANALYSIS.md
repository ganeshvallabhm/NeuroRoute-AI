# NeuroRoute AI — Routing Optimizer Stability & Threshold Analysis

- **Evidence Provenance**: **SIMULATED IN-MEMORY SQLITE (`0` external API calls, `0` writes to `neuroroute.db`)**
- **Harness**: `backend/benchmarks/eval_feedback_optimizer.py`
- **Artifact**: `SUBMISSION_PREPARATION/FEEDBACK_POLICY_EVALUATION.json`
- **Current Production Thresholds (`backend/app/engine/optimizer.py`)**:
  - `min_sample_threshold = 5`
  - `switch_margin = 0.08`
  - `correctness_floor = 0.55`

---

## 1. Production Database Non-Mutation Check

Before and after running `eval_feedback_optimizer.py`, the live `neuroroute.db` tables were verified unchanged:
- `inference_feedback`: `0 -> 0`
- `routing_feedback_stats`: `0 -> 0`
- `production_db_unchanged`: `true`

---

## 2. Lifecycle & Stability Scenario Verification (10/10 Passed)

| Scenario | Observed Selected Component | Expected | Result | Key Behavioral Verification |
|---|---|---|---|---|
| `cold_start` | `model.lightweight` | `model.lightweight` | PASS | Zero samples safely defaults to lightweight |
| `below_threshold_4_samples` | `model.lightweight` | `model.lightweight` | PASS | 4/5 samples below eligibility threshold (`eligible_for_routing=false`), even at `0%` vs `100%` |
| `threshold_crossing_at_5` | `model.advanced` | `model.advanced` | PASS | At `sample_count=5`, `margin=0.7114 > 0.08`, promotes `model.advanced` cleanly |
| `noisy_single_outlier` | `model.advanced` | `model.advanced` | PASS | Single failure dropping rate `1.0 -> 0.833` still maintains `margin=0.591`, avoiding flapping |
| `consistently_successful_lightweight` | `model.lightweight` | `model.lightweight` | PASS | `1.0` lightweight correctness retains low-cost slot on `trivial_lookup` |
| `contradictory_feedback_50_50` | `model.lightweight` | `model.lightweight` | PASS | `0.5` tied split stays conservative (`model.lightweight`) on `focused_single_tool` |
| `latency_vs_correctness_tradeoff_speed` | `model.lightweight` | `model.lightweight` | PASS | Under `speed`, `0.875` / `350ms` beats `1.0` / `5200ms` |
| `token_vs_correctness_tradeoff_cost_efficiency` | `model.lightweight` | `model.lightweight` | PASS | Under `cost_efficiency`, `0.875` / `180 tok` beats `1.0` / `3800 tok` |
| `correctness_priority_reliability` | `model.advanced` | `model.advanced` | PASS | Under `reliability`, `1.0` correctness promotes `model.advanced` (`margin=0.119`) |
| `duplicate_feedback_rejected` | `IntegrityError` | Rejected | PASS | Duplicate feedback row for same `run_id` blocked at DB unique constraint |
| `unseen_task_category_fallback` | `model.lightweight` | `model.lightweight` | PASS | Unseen complexity band (`brand_new_unseen_band`) stays safe on lightweight |
| `alternating_noise_stability` | `model.lightweight` (x10) | 0 flips | PASS | `policy_flips = 0` over 10 alternating PASS/FAIL labels |

---

## 3. `correctness_floor` Threshold Sensitivity Finding

We evaluated `correctness_floor` values `{0.55, 0.70, 0.75, 0.80}` in `eval_feedback_optimizer.py` (without mutating production defaults during frozen evaluation):

| `correctness_floor` | 60% Challenger vs Unmeasured Default | 60% Challenger vs Proven-Degraded 20% Default | 80% Challenger vs 20% Default |
|---:|---|---|---|
| **0.55** (current) | Promotes `model.advanced` (`margin=0.412`, `prevented_weak_promotion=false`) | Promotes `model.advanced` (`margin=0.283`, recovers) | Promotes `model.advanced` (`margin=0.427`) |
| **0.70** | Retains `model.lightweight` (`0.600 < 0.70`, `prevented_weak_promotion=true`) | **Still recovers** to `model.advanced` (`default 0.20 < challenger 0.60`) | Promotes `model.advanced` (`margin=0.427`) |
| **0.75** | Retains `model.lightweight` (`0.600 < 0.75`, `prevented_weak_promotion=true`) | **Still recovers** to `model.advanced` (`default 0.20 < challenger 0.60`) | Promotes `model.advanced` (`margin=0.427`) |
| **0.80** | Retains `model.lightweight` (`0.600 < 0.80`, `prevented_weak_promotion=true`) | **Still recovers** to `model.advanced` (`default 0.20 < challenger 0.60`) | Promotes `model.advanced` (`margin=0.427`) |

### Engineering Recommendation
- **Why `0.70–0.75` is strictly superior once live telemetry accrues**: in `optimizer.py`, the floor only blocks promotion when a challenger beats an *unmeasured* default OR fails relative advantage (`default_rate >= best_rate`). Raising `correctness_floor` from `0.55` to `0.70–0.75` once live labeled telemetry reaches `>= 20` runs per band prevents mediocre 60% candidates from displacing an unmeasured lightweight default while preserving full recovery whenever the measured default degrades (e.g. `20%`).
