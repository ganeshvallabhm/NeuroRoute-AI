# Feedback-Driven Routing Optimization Evaluation

This report documents NeuroRoute AI's **Priority 3** self-optimization upgrade (`backend/app/engine/optimizer.py`), explaining its exact deterministic policy update logic, stability safeguards, isolated 6-step evaluation results, and honest methodological boundaries.

---

## 1. Policy Update Algorithm (Honest Scope)

NeuroRoute's `RoutingOptimizer` is **not reinforcement learning** or gradient weight training. It is a **deterministic, audit-logged multi-objective policy selector** operating over SQLite-aggregated per-`(capability_key, component_id)` execution telemetry and explicit human/evaluator labels (`InferenceFeedback`).

1. **Eligibility Gate (`min_sample_threshold = 5`)**:
   - Cold-start and unseen capability categories retain conservative defaults until an eligible component accumulates `>= 5` labeled feedback samples.
2. **Multi-Objective Utility Score (`RoutingOptimizer.score_stat`)**:
   - Evaluates empirical correctness (`verified_correct_count / n`), failure rate, escalation rate (`escalation_count / n`), normalized average latency, and normalized average tokens weighted by the active `optimization_preference` (`speed`, `cost_efficiency`, `reliability`, `balanced`).
3. **Correctness Floor (`correctness_floor = 0.55`) & Stability Hysteresis (`switch_margin = 0.08`)**:
   - A challenger only replaces `default_component` when its utility score beats `default_component` by at least `switch_margin` (`0.08`) **and** it satisfies the correctness floor (or outperforms a proven-degraded default).
   - Single noisy labels after adaptation do not flip settled routing, and tied/contradictory 50/50 feedback retains safe defaults without policy oscillation.
4. **Policy Change Audit History**:
   - Actual active-policy transitions are logged chronologically in `PolicyAuditEntryDTO` (previous vs selected component, score margin, empirical sample counts, reason).

---

## 2. Isolated 6-Step Lifecycle Evaluation (`SIMULATED TEMP DB — 0 API calls`)

> [!IMPORTANT]
> Production `neuroroute.db` currently has **0 submitted feedback rows**, so live production policy stats remain honestly empty until operators or judges label live runs. To demonstrate feedback learning without polluting `neuroroute.db` or calling live LLMs, `run_isolated_optimizer_evaluation()` executes inside an ephemeral **`sqlite:///:memory:`** engine (`POST /api/v1/routing/simulate-evaluation`).

| Step | Scenario Verified | Outcome |
| --- | --- | --- |
| **1. Initial Conservative Policy** | Cold-start `standard_reasoning` (`0` samples) | Selected `model.lightweight` (conservative default) |
| **2. Feedback Accumulation** | 6 failed `model.lightweight` runs (`0%` correct, 1 escalation each) + 6 verified `model.advanced` runs (`100%` correct) | Updated aggregated `RoutingFeedbackStat` in temp SQLite |
| **3. Policy Adaptation** | Threshold (`>= 5`) + utility separation (`> 0.08`) reached | Transitioned `model.lightweight -> model.advanced` and emitted audit entry |
| **4. Noise & Contradictory Stability** | 1 negative outlier on `model.advanced` (`85.7%`) + 50/50 split on `focused_single_tool` | Retained `model.advanced` on `standard_reasoning`; kept safe default `model.lightweight` on 50/50 split |
| **5. Unseen Category Fallback** | Query for `unseen_novel_category` | Safely fell back to `model.lightweight` |
| **6. Simulated Quality Delta** | Before (`model.lightweight`) vs after (`model.advanced`) | Simulated correctness improved from `0.0%` to `85.7%` (at +430 ms latency trade-off) |

---

## 3. Limitations

- Simulated lifecycle numbers come from controlled synthetic telemetry in temporary SQLite storage, not unlabelled live traffic.
- Feedback aggregation requires explicit correctness labeling via `POST /api/v1/feedback`.
- Under explicit `optimization_preference="reliability"`, DAG planning always selects `model.advanced` directly regardless of historical overrides.
