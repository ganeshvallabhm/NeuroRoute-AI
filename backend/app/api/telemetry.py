"""Execution history and resource telemetry inspection endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import get_telemetry_service
from app.schemas.phase1 import (
    TelemetryExecutionItem,
    TelemetryRunDetail,
    TelemetryRunsListResponse,
    TelemetryRunSummary,
    TelemetrySummaryResponse,
    TelemetryVerificationItem,
)
from app.services.telemetry import TelemetryService

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


def _to_run_summary(run: object) -> TelemetryRunSummary:
    return TelemetryRunSummary(
        run_id=run.id,  # type: ignore[attr-defined]
        endpoint=run.endpoint,  # type: ignore[attr-defined]
        request_summary=run.request_summary,  # type: ignore[attr-defined]
        status=run.status,  # type: ignore[attr-defined]
        complexity_tier=run.complexity_tier,  # type: ignore[attr-defined]
        complexity_score=run.complexity_score,  # type: ignore[attr-defined]
        total_latency_ms=run.total_latency_ms,  # type: ignore[attr-defined]
        total_prompt_tokens=run.total_prompt_tokens,  # type: ignore[attr-defined]
        total_completion_tokens=run.total_completion_tokens,  # type: ignore[attr-defined]
        total_thinking_tokens=run.total_thinking_tokens,  # type: ignore[attr-defined]
        total_tokens=run.total_tokens,  # type: ignore[attr-defined]
        actual_billed_cost_usd=run.actual_billed_cost_usd,  # type: ignore[attr-defined]
        estimated_equivalent_cost_usd=run.estimated_equivalent_cost_usd,  # type: ignore[attr-defined]
        cost_status=run.cost_status,  # type: ignore[attr-defined]
        error_category=run.error_category,  # type: ignore[attr-defined]
        error_message=run.error_message,  # type: ignore[attr-defined]
        created_at=run.created_at,  # type: ignore[attr-defined]
    )


@router.get("/runs", response_model=TelemetryRunsListResponse, summary="List persisted execution runs")
async def list_telemetry_runs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    run_status: str | None = Query(default=None, alias="status"),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryRunsListResponse:
    """List persisted inference, tool, and analysis runs newest-first."""
    rows, total = telemetry.list_runs(limit=limit, offset=offset, status=run_status)
    return TelemetryRunsListResponse(
        runs=[_to_run_summary(row) for row in rows],
        total_count=total,
    )


@router.get(
    "/runs/{run_id}",
    response_model=TelemetryRunDetail,
    summary="Inspect a single execution run and component telemetry",
)
async def get_telemetry_run_detail(
    run_id: str,
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> TelemetryRunDetail:
    """Return full run detail, per-component metrics, raw usage metadata, and events."""
    run = telemetry.get_run_detail(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )

    base = _to_run_summary(run)
    executions = [
        TelemetryExecutionItem(
            execution_id=ex.id,
            component_id=ex.component_id,
            component_category=ex.component_category,
            provider=ex.provider,
            model_id=ex.model_id,
            latency_ms=ex.latency_ms,
            input_tokens=ex.input_tokens,
            output_tokens=ex.output_tokens,
            thinking_tokens=ex.thinking_tokens,
            provider_total_tokens=ex.provider_total_tokens,
            raw_usage=json.loads(ex.raw_usage_json) if ex.raw_usage_json else None,
            actual_billed_cost_usd=ex.actual_billed_cost_usd,
            estimated_equivalent_cost_usd=ex.estimated_equivalent_cost_usd,
            cost_status=ex.cost_status,
            status=ex.status,
            error_category=ex.error_category,
            error_message=ex.error_message,
            created_at=ex.created_at,
        )
        for ex in run.executions
    ]
    verification_events = [
        TelemetryVerificationItem(
            event_id=ev.id,
            event_type=ev.event_type,
            stage=ev.stage,
            passed=ev.passed,
            confidence_score=ev.confidence_score,
            from_component_id=ev.from_component_id,
            to_component_id=ev.to_component_id,
            reason=ev.reason,
            created_at=ev.created_at,
        )
        for ev in run.verification_events
    ]
    return TelemetryRunDetail(
        **base.model_dump(),
        executions=executions,
        verification_events=verification_events,
    )


@router.get(
    "/summary",
    response_model=TelemetrySummaryResponse,
    summary="Inspect aggregated token, latency, and cost telemetry",
)
async def get_telemetry_summary(
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> TelemetrySummaryResponse:
    """Return aggregated telemetry totals separated cleanly across token and cost categories."""
    return TelemetrySummaryResponse.model_validate(telemetry.get_summary())
