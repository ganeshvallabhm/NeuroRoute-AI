"""Lightweight historical feedback-based routing optimizer."""

from datetime import UTC, datetime
import json

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import session_scope
from app.db.models import InferenceFeedback, InferenceRun, RoutingFeedbackStat
from app.schemas.infer import OptimizationPreference, RoutingPolicyStatDTO

DEFAULT_MIN_SAMPLES = 5


class RoutingOptimizer:
    """Adjusts eligible model-slot choices using labeled correctness & resource telemetry."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        min_sample_threshold: int = DEFAULT_MIN_SAMPLES,
    ) -> None:
        self._session_factory = session_factory
        self.min_sample_threshold = min_sample_threshold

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
        """Choose among eligible model components when sufficient labeled feedback exists."""
        with self._session_factory() as session:
            rows = list(
                session.execute(
                    select(RoutingFeedbackStat).where(
                        RoutingFeedbackStat.capability_key == capability_key,
                        RoutingFeedbackStat.component_id.in_(eligible_components),
                    )
                ).scalars()
            )

        eligible_stats = [r for r in rows if r.sample_count >= self.min_sample_threshold]
        if not eligible_stats:
            return (
                default_component,
                f"Conservative default '{default_component}' (fewer than {self.min_sample_threshold} labeled samples for '{capability_key}').",
            )

        def _score(stat: RoutingFeedbackStat) -> float:
            correctness = stat.verified_correct_count / max(1, stat.sample_count)
            avg_lat = stat.total_latency_ms / max(1, stat.sample_count)
            avg_tok = stat.total_tokens / max(1, stat.sample_count)
            if preference == "speed":
                return correctness * 0.65 - (avg_lat / 10000.0) * 0.35
            if preference == "cost_efficiency":
                return correctness * 0.65 - (avg_tok / 4000.0) * 0.35
            if preference == "reliability":
                return correctness * 0.90 - (stat.failure_count / max(1, stat.sample_count)) * 0.10
            return correctness * 0.75 - (avg_lat / 15000.0) * 0.15 - (avg_tok / 5000.0) * 0.10

        best = max(eligible_stats, key=_score)
        rate = round(best.verified_correct_count / max(1, best.sample_count), 3)
        return (
            best.component_id,
            f"Historical optimizer selected '{best.component_id}' for '{capability_key}' "
            f"(samples={best.sample_count}, correctness_rate={rate}, preference={preference}).",
        )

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
