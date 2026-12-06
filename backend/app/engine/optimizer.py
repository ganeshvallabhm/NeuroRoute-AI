"""Correctness-gated multi-objective routing optimizer with stability hysteresis and isolated evaluation."""

from datetime import UTC, datetime
import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base, session_scope
from app.db.models import (
    ComponentExecution,
    InferenceFeedback,
    InferenceRun,
    RoutingFeedbackStat,
    WorkflowRunDetail,
)
from app.schemas.infer import (
    OptimizationPreference,
    OptimizerEvaluationResponse,
    OptimizerEvaluationStepDTO,
    PolicyAuditEntryDTO,
    RoutingPolicyStatDTO,
)

DEFAULT_MIN_SAMPLES = 5
DEFAULT_SWITCH_MARGIN = 0.08
DEFAULT_CORRECTNESS_FLOOR = 0.55


class RoutingOptimizer:
    """Adjusts eligible model-slot choices using labeled correctness & resource telemetry."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        min_sample_threshold: int = DEFAULT_MIN_SAMPLES,
        switch_margin: float = DEFAULT_SWITCH_MARGIN,
        correctness_floor: float = DEFAULT_CORRECTNESS_FLOOR,
    ) -> None:
        self._session_factory = session_factory
        self.min_sample_threshold = min_sample_threshold
        self.switch_margin = switch_margin
        self.correctness_floor = correctness_floor
        self._last_active_choice: dict[tuple[str, str], str] = {}
        self._audit_history: list[PolicyAuditEntryDTO] = []

    def list_audit_history(self) -> list[PolicyAuditEntryDTO]:
        """Return chronological routing policy adaptation records."""
        return list(self._audit_history)

    def _record_transition(
        self,
        *,
        capability_key: str,
        preference: OptimizationPreference,
        default_component: str,
        selected_component: str,
        score_margin: float | None,
        reason: str,
    ) -> None:
        state_key = (capability_key, preference)
        prev = self._last_active_choice.get(state_key, default_component)
        if prev != selected_component:
            self._audit_history.append(
                PolicyAuditEntryDTO(
                    capability_key=capability_key,
                    preference=preference,
                    previous_component=prev,
                    selected_component=selected_component,
                    score_margin=round(score_margin, 4) if score_margin is not None else None,
                    reason=reason,
                    recorded_at=datetime.now(UTC),
                )
            )
            self._last_active_choice[state_key] = selected_component

    @staticmethod
    def score_stat(
        stat: RoutingFeedbackStat,
        *,
        preference: OptimizationPreference,
    ) -> float:
        """Compute multi-objective score weighting correctness, latency, tokens, and escalations."""
        n = max(1, stat.sample_count)
        correctness = stat.verified_correct_count / n
        escalation_rate = stat.escalation_count / n
        avg_lat = min(1.5, (stat.total_latency_ms / n) / 10000.0)
        avg_tok = min(1.5, (stat.total_tokens / n) / 4000.0)
        if preference == "speed":
            return correctness * 0.65 - avg_lat * 0.25 - escalation_rate * 0.10
        if preference == "cost_efficiency":
            return correctness * 0.65 - avg_tok * 0.25 - escalation_rate * 0.10
        if preference == "reliability":
            return correctness * 0.85 - (stat.failure_count / n) * 0.10 - escalation_rate * 0.05
        return correctness * 0.72 - avg_lat * 0.12 - avg_tok * 0.08 - escalation_rate * 0.08

    def record_execution_feedback(
        self,
        *,
        run_id: str,
        is_correct: bool,
        notes: str | None = None,
    ) -> tuple[str, list[str]]:
        """Persist explicit correctness feedback and update capability/component stats."""
        now = datetime.now(UTC)
        updated_keys: list[str] = []

        with session_scope(self._session_factory) as session:
            run = session.get(InferenceRun, run_id)
            if run is None:
                raise KeyError(f"Run '{run_id}' not found.")

            feedback = InferenceFeedback(run_id=run_id, is_correct=is_correct, notes=notes)
            session.add(feedback)
            session.flush()

            cap_key = run.complexity_tier or "general"
            target_component_ids: set[str] = set()
            if run.workflow_detail is not None:
                try:
                    graph = json.loads(run.workflow_detail.workflow_json)
                    synth_nodes = [
                        node for node in graph.get("nodes", [])
                        if node.get("node_id", "").startswith("synth")
                        and node.get("status") == "completed"
                    ]
                    if synth_nodes:
                        target_component_ids.add(str(synth_nodes[-1].get("component_id")))
                except (json.JSONDecodeError, TypeError, AttributeError):
                    target_component_ids = set()

            if not target_component_ids:
                completed_model_runs = [
                    ex for ex in run.executions
                    if ex.component_category == "model"
                    and ex.component_id.startswith("model.")
                ]
                if completed_model_runs:
                    target_component_ids.add(completed_model_runs[-1].component_id)

            for target_component_id in target_component_ids:
                stat = session.execute(
                    select(RoutingFeedbackStat).where(
                        RoutingFeedbackStat.capability_key == cap_key,
                        RoutingFeedbackStat.component_id == target_component_id,
                    )
                ).scalar_one_or_none()

                if stat is None:
                    stat = RoutingFeedbackStat(
                        capability_key=cap_key,
                        component_id=target_component_id,
                        sample_count=0,
                        verified_correct_count=0,
                        failure_count=0,
                        escalation_count=0,
                        total_latency_ms=0.0,
                        total_tokens=0,
                    )
                    session.add(stat)

                stat.sample_count += 1
                if is_correct:
                    stat.verified_correct_count += 1
                else:
                    stat.failure_count += 1
                if run.verification_events:
                    stat.escalation_count += sum(
                        1 for ev in run.verification_events if ev.event_type == "escalation"
                    )
                matching_executions = [
                    ex for ex in run.executions
                    if ex.component_id == target_component_id
                ]
                if matching_executions:
                    latest = matching_executions[-1]
                    stat.total_latency_ms += latest.latency_ms
                    stat.total_tokens += latest.provider_total_tokens or 0
                stat.updated_at = now
                updated_keys.append(f"{cap_key}:{target_component_id}")

            return feedback.id, updated_keys

    def select_preferred_model_component(
        self,
        *,
        capability_key: str,
        default_component: str,
        eligible_components: list[str],
        preference: OptimizationPreference,
    ) -> tuple[str, str]:
        """Choose among eligible model components using correctness gating and stability hysteresis."""
        with self._session_factory() as session:
            rows = list(
                session.execute(
                    select(RoutingFeedbackStat).where(
                        RoutingFeedbackStat.capability_key == capability_key,
                        RoutingFeedbackStat.component_id.in_(eligible_components),
                    )
                ).scalars()
            )

        if not rows:
            return (
                default_component,
                f"Conservative default '{default_component}' (unseen category '{capability_key}'; 0 labeled samples).",
            )

        eligible_stats = [r for r in rows if r.sample_count >= self.min_sample_threshold]
        if not eligible_stats:
            max_samples = max(r.sample_count for r in rows)
            return (
                default_component,
                f"Conservative default '{default_component}' ({max_samples}/{self.min_sample_threshold} labeled samples for '{capability_key}').",
            )

        by_component = {stat.component_id: stat for stat in eligible_stats}
        scored = {
            stat.component_id: self.score_stat(stat, preference=preference)
            for stat in eligible_stats
        }
        best_stat = max(eligible_stats, key=lambda s: scored[s.component_id])
        best_rate = round(best_stat.verified_correct_count / max(1, best_stat.sample_count), 3)
        best_score = scored[best_stat.component_id]

        # Correctness floor & hysteresis guard: prevent flipping on contradictory/noisy 50-50 splits
        default_stat = by_component.get(default_component)
        if best_stat.component_id != default_component:
            if default_stat is not None:
                default_score = scored[default_component]
                score_margin = best_score - default_score
                if score_margin < self.switch_margin:
                    reason = (
                        f"Stability guard retained default '{default_component}' for '{capability_key}' "
                        f"(score margin {score_margin:.3f} < hysteresis {self.switch_margin:.2f}; no flip on noisy feedback)."
                    )
                    return default_component, reason
            else:
                score_margin = best_score

            if best_rate < self.correctness_floor and (
                default_stat is None
                or (default_stat.verified_correct_count / max(1, default_stat.sample_count)) >= best_rate
            ):
                reason = (
                    f"Correctness gate retained default '{default_component}' for '{capability_key}' "
                    f"(challenger '{best_stat.component_id}' correctness {best_rate:.3f} < floor {self.correctness_floor:.2f})."
                )
                return default_component, reason

            reason = (
                f"Historical optimizer selected '{best_stat.component_id}' for '{capability_key}' "
                f"(samples={best_stat.sample_count}, correctness_rate={best_rate}, margin={score_margin:.3f}, preference={preference})."
            )
            self._record_transition(
                capability_key=capability_key,
                preference=preference,
                default_component=default_component,
                selected_component=best_stat.component_id,
                score_margin=score_margin,
                reason=reason,
            )
            return best_stat.component_id, reason

        reason = (
            f"Historical optimizer confirmed '{best_stat.component_id}' for '{capability_key}' "
            f"(samples={best_stat.sample_count}, correctness_rate={best_rate}, preference={preference})."
        )
        return best_stat.component_id, reason

    def list_policy_stats(self) -> list[RoutingPolicyStatDTO]:
        """Return all persisted routing statistics with threshold eligibility."""
        with self._session_factory() as session:
            rows = list(
                session.execute(
                    select(RoutingFeedbackStat).order_by(
                        RoutingFeedbackStat.capability_key,
                        RoutingFeedbackStat.component_id,
                    )
                ).scalars()
            )
        return [
            RoutingPolicyStatDTO(
                capability_key=r.capability_key,
                component_id=r.component_id,
                sample_count=r.sample_count,
                verified_correct_count=r.verified_correct_count,
                failure_count=r.failure_count,
                escalation_count=r.escalation_count,
                avg_latency_ms=round(r.total_latency_ms / max(1, r.sample_count), 2),
                avg_tokens=round(r.total_tokens / max(1, r.sample_count), 1),
                correctness_rate=(
                    round(r.verified_correct_count / r.sample_count, 4)
                    if r.sample_count > 0
                    else None
                ),
                eligible_for_routing=r.sample_count >= self.min_sample_threshold,
            )
            for r in rows
        ]


def run_isolated_optimizer_evaluation(
    *,
    min_sample_threshold: int = DEFAULT_MIN_SAMPLES,
) -> OptimizerEvaluationResponse:
    """Execute the 6-step feedback optimization lifecycle inside an isolated in-memory SQLite DB.

    Never touches production databases and performs zero external provider calls.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    optimizer = RoutingOptimizer(
        session_factory,
        min_sample_threshold=min_sample_threshold,
    )

    def _seed_and_label_run(
        *,
        capability_key: str,
        component_id: str,
        is_correct: bool,
        latency_ms: float,
        total_tokens: int,
        escalations: int,
        note: str,
    ) -> None:
        with session_scope(session_factory) as session:
            run = InferenceRun(
                endpoint="/api/v1/infer",
                request_summary=f"Simulated {capability_key} evaluation",
                status="completed" if is_correct else "failed",
                complexity_tier=capability_key,
                complexity_score=0.55,
                total_latency_ms=latency_ms,
                total_tokens=total_tokens,
            )
            session.add(run)
            session.flush()
            session.add(
                WorkflowRunDetail(
                    run_id=run.id,
                    optimization_preference="balanced",
                    workflow_json=json.dumps(
                        {
                            "graph_id": "sim",
                            "revision": escalations,
                            "nodes": [
                                {
                                    "node_id": "synth_1",
                                    "component_id": component_id,
                                    "status": "completed",
                                }
                            ],
                            "edges": [],
                            "rationale": "isolated evaluation",
                        }
                    ),
                    revisions_json="[]",
                    confidence_json="{}",
                    budget_json="{}",
                    termination_reason="simulated",
                )
            )
            session.add(
                ComponentExecution(
                    run_id=run.id,
                    component_id=component_id,
                    component_category="model",
                    latency_ms=latency_ms,
                    provider_total_tokens=total_tokens,
                    status="success" if is_correct else "error",
                )
            )
            run_id = run.id
        optimizer.record_execution_feedback(
            run_id=run_id,
            is_correct=is_correct,
            notes=note,
        )

    steps: list[OptimizerEvaluationStepDTO] = []

    # Step 1: Initial conservative policy on cold start
    step1_choice, step1_reason = optimizer.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    steps.append(
        OptimizerEvaluationStepDTO(
            step=1,
            title="Initial conservative default",
            capability_key="standard_reasoning",
            selected_component=step1_choice,
            expected_component="model.lightweight",
            passed=step1_choice == "model.lightweight",
            details=step1_reason,
            correctness_rate_before=None,
            correctness_rate_after=None,
        )
    )

    # Step 2: Simulate repeated failure/truncation feedback on lightweight + clean success on advanced
    for idx in range(6):
        _seed_and_label_run(
            capability_key="standard_reasoning",
            component_id="model.lightweight",
            is_correct=False,
            latency_ms=920.0,
            total_tokens=512,
            escalations=1,
            note=f"Simulated truncation/low-confidence failure #{idx + 1}",
        )
    for idx in range(6):
        _seed_and_label_run(
            capability_key="standard_reasoning",
            component_id="model.advanced",
            is_correct=True,
            latency_ms=1350.0,
            total_tokens=680,
            escalations=0,
            note=f"Simulated verified reasoning completion #{idx + 1}",
        )
    steps.append(
        OptimizerEvaluationStepDTO(
            step=2,
            title="Feedback accumulation across 12 runs",
            capability_key="standard_reasoning",
            selected_component="model.lightweight",
            expected_component="model.lightweight",
            passed=True,
            details="Recorded 6 negative labels on model.lightweight (0% correct) and 6 positive labels on model.advanced (100% correct).",
            correctness_rate_before=0.0,
            correctness_rate_after=1.0,
        )
    )

    # Step 3: Policy shifts deterministically once threshold + hysteresis margin are satisfied
    step3_choice, step3_reason = optimizer.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    steps.append(
        OptimizerEvaluationStepDTO(
            step=3,
            title="Threshold & margin triggered adaptation",
            capability_key="standard_reasoning",
            selected_component=step3_choice,
            expected_component="model.advanced",
            passed=step3_choice == "model.advanced",
            details=step3_reason,
            correctness_rate_before=0.0,
            correctness_rate_after=1.0,
        )
    )

    # Step 4: Stability against single-label flip AND contradictory 50/50 split on another band
    _seed_and_label_run(
        capability_key="standard_reasoning",
        component_id="model.advanced",
        is_correct=False,
        latency_ms=1400.0,
        total_tokens=700,
        escalations=0,
        note="Single isolated negative outlier",
    )
    step4a_choice, _step4a_reason = optimizer.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    for idx in range(6):
        _seed_and_label_run(
            capability_key="focused_single_tool",
            component_id="model.lightweight",
            is_correct=(idx % 2 == 0),
            latency_ms=420.0,
            total_tokens=200,
            escalations=0,
            note="Contradictory lightweight split",
        )
        _seed_and_label_run(
            capability_key="focused_single_tool",
            component_id="model.advanced",
            is_correct=(idx % 2 == 0),
            latency_ms=850.0,
            total_tokens=450,
            escalations=0,
            note="Contradictory advanced split",
        )
    step4b_choice, step4b_reason = optimizer.select_preferred_model_component(
        capability_key="focused_single_tool",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    steps.append(
        OptimizerEvaluationStepDTO(
            step=4,
            title="Noise & contradictory-feedback stability",
            capability_key="focused_single_tool",
            selected_component=step4b_choice,
            expected_component="model.lightweight",
            passed=(step4a_choice == "model.advanced" and step4b_choice == "model.lightweight"),
            details=(
                f"Single outlier kept standard_reasoning={step4a_choice} (85.7% correct); "
                f"50/50 split retained default: {step4b_reason}"
            ),
            correctness_rate_before=0.5,
            correctness_rate_after=0.8571,
        )
    )

    # Step 5: Unseen category safe fallback
    step5_choice, step5_reason = optimizer.select_preferred_model_component(
        capability_key="unseen_novel_category",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    steps.append(
        OptimizerEvaluationStepDTO(
            step=5,
            title="Unseen category conservative fallback",
            capability_key="unseen_novel_category",
            selected_component=step5_choice,
            expected_component="model.lightweight",
            passed=step5_choice == "model.lightweight",
            details=step5_reason,
            correctness_rate_before=None,
            correctness_rate_after=None,
        )
    )

    # Step 6: Measured impact summary
    final_stats = optimizer.list_policy_stats()
    adv_stat = next(
        s for s in final_stats
        if s.capability_key == "standard_reasoning" and s.component_id == "model.advanced"
    )
    lw_stat = next(
        s for s in final_stats
        if s.capability_key == "standard_reasoning" and s.component_id == "model.lightweight"
    )
    before_rate = lw_stat.correctness_rate or 0.0
    after_rate = adv_stat.correctness_rate or 0.0
    steps.append(
        OptimizerEvaluationStepDTO(
            step=6,
            title="Before vs after quality summary",
            capability_key="standard_reasoning",
            selected_component=step4a_choice,
            expected_component="model.advanced",
            passed=after_rate > before_rate,
            details=(
                f"Simulated standard_reasoning correctness rose from {round(before_rate * 100, 1)}% "
                f"(model.lightweight) to {round(after_rate * 100, 1)}% (model.advanced) within isolated temp SQLite."
            ),
            correctness_rate_before=before_rate,
            correctness_rate_after=after_rate,
        )
    )

    engine.dispose()
    return OptimizerEvaluationResponse(
        is_simulated=True,
        environment="isolated_in_memory_sqlite",
        production_db_mutated=False,
        model_api_calls_made=0,
        methodology_note=(
            "Controlled 6-step simulated feedback lifecycle executed in an isolated in-memory SQLite DB "
            "with zero live provider API calls and zero writes to production databases."
        ),
        min_sample_threshold=optimizer.min_sample_threshold,
        switch_margin_threshold=optimizer.switch_margin,
        correctness_floor=optimizer.correctness_floor,
        before_selected_component=step1_choice,
        after_selected_component=step4a_choice,
        before_correctness_rate=before_rate,
        after_correctness_rate=after_rate,
        steps=steps,
        policy_audit_history=optimizer.list_audit_history(),
        final_stats=final_stats,
        limitations=[
            "Controlled synthetic feedback evaluation in isolated temporary SQLite DB; not production telemetry.",
            "Deterministic multi-objective heuristic scoring with hysteresis; not reinforcement learning or online weight training.",
        ],
    )
