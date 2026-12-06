"""Adaptive inference, workflow inspection, feedback, and routing policy endpoints."""

from datetime import UTC, datetime
import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_orchestrator, get_routing_optimizer, get_session_factory
from app.db.models import WorkflowRunDetail
from app.engine.optimizer import RoutingOptimizer, run_isolated_optimizer_evaluation
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.schemas.infer import (
    FeedbackRequest,
    FeedbackResponse,
    InferRequest,
    InferResponse,
    OptimizerEvaluationResponse,
    RoutingPolicyResponse,
)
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
    """Return persisted workflow graph, revisions, confidence, and budget details."""
    with session_factory() as session:
        detail = session.get(WorkflowRunDetail, run_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workflow detail for run '{run_id}' not found.",
        )
    return {
        "run_id": detail.run_id,
        "optimization_preference": detail.optimization_preference,
        "workflow_graph": json.loads(detail.workflow_json),
        "graph_revisions": json.loads(detail.revisions_json),
        "confidence": json.loads(detail.confidence_json),
        "budget_usage": json.loads(detail.budget_json),
        "termination_reason": detail.termination_reason,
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
