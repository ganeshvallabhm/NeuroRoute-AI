"""Deterministic calculator and bounded vision execution endpoints."""

import base64

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.dependencies import get_app_settings, get_component_registry, get_telemetry_service
from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.schemas.phase1 import (
    CalculatorExecuteRequest,
    CalculatorExecuteResponse,
    VisionAnalyzeResponse,
)
from app.services.telemetry import ComponentTelemetryInput, TelemetryService
from app.tools.vision import VisionOutput

router = APIRouter(tags=["tools-and-vision"])


@router.post(
    "/tools/calculator/execute",
    response_model=CalculatorExecuteResponse,
    summary="Execute safe AST deterministic calculation",
)
async def execute_calculator(
    payload: CalculatorExecuteRequest,
    registry: ComponentRegistry = Depends(get_component_registry),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> CalculatorExecuteResponse:
    """Evaluate arithmetic deterministically without calling an LLM and persist telemetry."""
    component = registry.get("tool.calculator")
    result = await component.execute({"expression": payload.expression})

    run_id = telemetry.record_run(
        endpoint="/api/v1/tools/calculator/execute",
        request_summary=f"calculator: {payload.expression[:200]}",
        status=result.status,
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
            )
        ],
    )

    if result.status != "success" or result.output is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error_message or "Expression evaluation failed.",
        )

    return CalculatorExecuteResponse(
        run_id=run_id,
        expression=result.output["expression"],
        result=result.output["result"],
        formatted_result=result.output["formatted_result"],
        evaluated_without_llm=result.output["evaluated_without_llm"],
        duration_ms=result.output["duration_ms"],
    )


@router.post(
    "/vision/analyze",
    response_model=VisionAnalyzeResponse,
    summary="Validate PNG/JPEG image and run vision analysis",
)
async def analyze_vision_image(
    prompt: str = Form(..., min_length=1, max_length=4000),
    file: UploadFile = File(...),
    max_tokens: int = Form(256, ge=16, le=2048),
    temperature: float = Form(0.1, ge=0.0, le=1.0),
    settings: Settings = Depends(get_app_settings),
    registry: ComponentRegistry = Depends(get_component_registry),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> VisionAnalyzeResponse:
    """Validate an uploaded PNG/JPEG image, invoke vision model, and record telemetry."""
    raw_bytes = await file.read(settings.neuroroute_max_image_bytes + 1)
    if len(raw_bytes) > settings.neuroroute_max_image_bytes:
        telemetry.record_run(
            endpoint="/api/v1/vision/analyze",
            request_summary=f"vision rejected oversize ({len(raw_bytes)} bytes)",
            status="rejected",
            total_latency_ms=0.0,
            error_category="invalid_input",
            error_message="Image exceeds maximum allowed byte size.",
            components=[
                ComponentTelemetryInput(
                    component_id="tool.vision_handler",
                    component_category="vision",
                    latency_ms=0.0,
                    status="rejected",
                    is_model_call=False,
                    error_category="invalid_input",
                    error_message="Image exceeds maximum allowed byte size.",
                )
            ],
        )
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image exceeds max size of {settings.neuroroute_max_image_bytes} bytes.",
        )

    encoded = base64.b64encode(raw_bytes).decode("ascii")
    component = registry.get("tool.vision_handler")
    result = await component.execute(
        {
            "prompt": prompt,
            "image_base64": encoded,
            "content_type": file.content_type,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
    )

    run_id = telemetry.record_run(
        endpoint="/api/v1/vision/analyze",
        request_summary=f"vision: {prompt[:180]}",
        status=result.status,
        total_latency_ms=result.latency_ms,
        error_category=result.error_category,
        error_message=result.error_message,
        components=[
            ComponentTelemetryInput(
                component_id=result.component_id,
                component_category=result.category,
                latency_ms=result.latency_ms,
                status=result.status,
                provider=result.provider,
                model_id=result.model_id,
                usage=result.usage,
                is_model_call=result.is_model_call,
                error_category=result.error_category,
                error_message=result.error_message,
            )
        ],
    )

    if result.status != "success" or result.output is None:
        http_status_map = {
            "invalid_input": status.HTTP_400_BAD_REQUEST,
            "unconfigured": status.HTTP_503_SERVICE_UNAVAILABLE,
            "model_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
            "rate_limited": status.HTTP_429_TOO_MANY_REQUESTS,
            "timeout": status.HTTP_504_GATEWAY_TIMEOUT,
        }
        code = http_status_map.get(result.error_category or "", status.HTTP_502_BAD_GATEWAY)
        raise HTTPException(status_code=code, detail=result.error_message or "Vision inference failed.")

    return VisionAnalyzeResponse(run_id=run_id, vision=VisionOutput.model_validate(result.output))
