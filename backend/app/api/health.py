"""Health and readiness endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.adapters.registry import AdapterRegistry
from app.api.dependencies import get_adapter_registry, get_app_settings
from app.core.config import Settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(
    settings: Settings = Depends(get_app_settings),
    registry: AdapterRegistry = Depends(get_adapter_registry),
) -> HealthResponse:
    """Return service liveness and honest model slot configuration count."""
    statuses = registry.list_statuses()
    configured_slots = sum(1 for item in statuses if item.configured)
    return HealthResponse(
        status="ok",
        service=settings.neuroroute_app_name,
        version=settings.neuroroute_version,
        environment=settings.neuroroute_env,
        phase=settings.neuroroute_phase,
        timestamp=datetime.now(UTC),
        configured_slots=configured_slots,
        total_slots=len(statuses),
    )
