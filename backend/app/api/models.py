"""Model slot status and live connectivity verification endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.adapters.registry import AdapterRegistry
from app.api.dependencies import get_adapter_registry
from app.schemas.models import (
    ConnectivityTestRequest,
    ConnectivityTestResponse,
    ModelsStatusResponse,
)

router = APIRouter(prefix="/models", tags=["models"])


@router.get("/status", response_model=ModelsStatusResponse, summary="List configured model slots")
async def get_models_status(
    registry: AdapterRegistry = Depends(get_adapter_registry),
) -> ModelsStatusResponse:
    """Return safe configuration metadata for all registered model slots."""
    slots = registry.list_statuses()
    return ModelsStatusResponse(
        slots=slots,
        configured_count=sum(1 for item in slots if item.configured),
        total_count=len(slots),
    )


@router.post(
    "/test-connectivity",
    response_model=ConnectivityTestResponse,
    summary="Test live connectivity to configured model slots",
)
async def test_model_connectivity(
    payload: ConnectivityTestRequest,
    registry: AdapterRegistry = Depends(get_adapter_registry),
) -> ConnectivityTestResponse:
    """Execute real connectivity probes without fabricating responses or metrics."""
    results = await registry.test_connectivity(slot=payload.slot, prompt=payload.prompt)
    return ConnectivityTestResponse(
        results=results,
        connected_count=sum(1 for item in results if item.reachable),
        checked_at=datetime.now(UTC),
    )
