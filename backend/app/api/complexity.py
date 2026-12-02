"""Complexity and modality estimation endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    get_component_registry,
    get_ingestion_service,
    get_telemetry_service,
)
from app.components.registry import ComponentRegistry
from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.phase1 import ComplexityAnalyzeRequest, ComplexityAnalyzeResponse
from app.services.telemetry import ComponentTelemetryInput, TelemetryService
from app.tools.ingestion import DocumentIngestionService

router = APIRouter(prefix="/complexity", tags=["complexity"])


@router.post(
    "/analyze",
    response_model=ComplexityAnalyzeResponse,
    summary="Analyze request complexity, modality, and tool requirements",
)
async def analyze_complexity(
    payload: ComplexityAnalyzeRequest,
    registry: ComponentRegistry = Depends(get_component_registry),
    ingestion: DocumentIngestionService = Depends(get_ingestion_service),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> ComplexityAnalyzeResponse:
    """Analyze a request using the explainable heuristic estimator and record telemetry."""
    available_docs = len(ingestion.list_documents())
    component = registry.get("estimator.complexity")
    result = await component.execute(
        {
            "query": payload.query,
            "has_image": payload.has_image,
            "document_ids": payload.document_ids,
            "available_document_count": available_docs,
            "require_structured_output": payload.require_structured_output,
        }
    )

    band = result.output.get("complexity_band") if result.output else None
    score = result.output.get("complexity_score") if result.output else None

    run_id = telemetry.record_run(
        endpoint="/api/v1/complexity/analyze",
        request_summary=f"analyze: {payload.query[:200]}",
        status=result.status,
        complexity_tier=band,
        complexity_score=score,
        total_latency_ms=result.latency_ms,
        error_category=result.error_category,
        error_message=result.error_message,
        components=[
            ComponentTelemetryInput(
                component_id=result.component_id,
                component_category=result.category,
                latency_ms=result.latency_ms,
                status=result.status,
                is_model_call=False,
                error_category=result.error_category,
                error_message=result.error_message,
                metadata={"complexity_band": band, "complexity_score": score},
            )
        ],
    )

    if result.status != "success" or result.output is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error_message or "Complexity analysis failed.",
        )

    return ComplexityAnalyzeResponse(
        run_id=run_id,
        analysis=ComplexityAnalysisOutput.model_validate(result.output),
    )
