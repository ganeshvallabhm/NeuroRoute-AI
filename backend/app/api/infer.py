"""Adaptive inference, workflow inspection, feedback, and routing policy endpoints."""

from datetime import UTC, datetime
import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_orchestrator, get_routing_optimizer, get_session_factory
from app.db.models import VerificationEscalationEvent, WorkflowRunDetail
from app.engine.optimizer import RoutingOptimizer, run_isolated_optimizer_evaluation
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.schemas.infer import (
    FeedbackRequest,
    FeedbackResponse,
    InferRequest,
    InferResponse,
    OptimizerEvaluationResponse,
    RoutingDecisionSummaryDTO,
    RoutingPolicyResponse,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

router = APIRouter(tags=["adaptive-inference"])


@router.post("/infer", response_model=InferResponse, summary="Execute adaptive DAG inference")
async def execute_adaptive_inference(
    payload: InferRequest,
    orchestrator: AdaptiveInferenceOrchestrator = Depends(get_orchestrator),
) -> InferResponse:
    """Run complexity estimation, DAG planning/validation, async execution, verification, and escalation."""
    return await orchestrator.run(payload)


@router.get(
    "/infer/{run_id}/workflow",
    summary="Inspect generated workflow graph and revisions for a run",
)
async def get_run_workflow(
    run_id: str,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, object]:
    """Return persisted workflow graph, revisions, confidence, budget, and decision summary."""
    with session_factory() as session:
        detail = session.get(WorkflowRunDetail, run_id)
        decision_ev = session.execute(
            select(VerificationEscalationEvent).where(
                VerificationEscalationEvent.run_id == run_id,
                VerificationEscalationEvent.event_type == "routing_decision",
            )
        ).scalar_one_or_none()
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow detail for run '{run_id}' not found.",
        )
    workflow_obj = json.loads(detail.workflow_json)
    decision_summary: dict[str, object]
    if decision_ev is not None and decision_ev.details_json:
        try:
            parsed = json.loads(decision_ev.details_json)
            decision_summary = parsed if isinstance(parsed, dict) else {}
        except ValueError:
            decision_summary = {}
    else:
        nodes = workflow_obj.get("nodes", []) if isinstance(workflow_obj, dict) else []
        selected_components = list(
            dict.fromkeys(str(n.get("component_id")) for n in nodes if isinstance(n, dict) and n.get("component_id"))
        )
        decision_summary = RoutingDecisionSummaryDTO(
            detected_task_types=["Unknown"],
            complexity_band="Unknown",
            complexity_score=None,
            complexity_signals=["Unknown (historical run recorded prior to Phase 10 explainability trace)."],
            selected_components=selected_components or ["Unknown"],
            routing_rationale=str(workflow_obj.get("rationale") or "Unknown") if isinstance(workflow_obj, dict) else "Unknown",
            budget_allocation="Unknown",
            avoided_calls_reason="Unknown",
            verification_outcome="Unknown",
            escalation_trigger="Unknown",
            strategy_changes=[],
            final_stopping_reason=detail.termination_reason or "Unknown",
            is_legacy_partial=True,
        ).model_dump(mode="json")

    return {
        "run_id": detail.run_id,
        "optimization_preference": detail.optimization_preference,
        "workflow_graph": workflow_obj,
        "graph_revisions": json.loads(detail.revisions_json),
        "confidence": json.loads(detail.confidence_json),
        "budget_usage": json.loads(detail.budget_json),
        "termination_reason": detail.termination_reason,
        "decision_summary": decision_summary,
    }


@router.post("/feedback", response_model=FeedbackResponse, summary="Submit run correctness feedback")
async def submit_feedback(
    payload: FeedbackRequest,
    optimizer: RoutingOptimizer = Depends(get_routing_optimizer),
) -> FeedbackResponse:
    """Record explicit correctness feedback to inform future historical routing decisions."""
    try:
        fb_id, updated_keys = optimizer.record_execution_feedback(
            run_id=payload.run_id,
            is_correct=payload.is_correct,
            notes=payload.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Feedback already submitted for run '{payload.run_id}'.",
        ) from exc

    return FeedbackResponse(
        feedback_id=fb_id,
        run_id=payload.run_id,
        is_correct=payload.is_correct,
        updated_capability_keys=updated_keys,
        created_at=datetime.now(UTC),
    )


@router.get(
    "/routing/policy",
    response_model=RoutingPolicyResponse,
    summary="Inspect historical routing optimizer statistics",
)
async def get_routing_policy(
    optimizer: RoutingOptimizer = Depends(get_routing_optimizer),
) -> RoutingPolicyResponse:
    """Return aggregated per-capability/component feedback statistics and policy audit history."""
    return RoutingPolicyResponse(
        min_sample_threshold=optimizer.min_sample_threshold,
        switch_margin_threshold=optimizer.switch_margin,
        correctness_floor=optimizer.correctness_floor,
        stats=optimizer.list_policy_stats(),
        audit_history=optimizer.list_audit_history(),
    )


@router.post(
    "/routing/simulate-evaluation",
    response_model=OptimizerEvaluationResponse,
    summary="Run isolated 6-step optimizer lifecycle simulation without mutating production DB",
)
async def simulate_optimizer_evaluation(
    optimizer: RoutingOptimizer = Depends(get_routing_optimizer),
) -> OptimizerEvaluationResponse:
    """Execute controlled synthetic feedback lifecycle in an isolated in-memory SQLite database."""
    return run_isolated_optimizer_evaluation(
        min_sample_threshold=optimizer.min_sample_threshold,
    )
