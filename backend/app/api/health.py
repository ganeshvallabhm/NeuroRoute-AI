"""Health and readiness endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.registry import AdapterRegistry
from app.api.dependencies import (
    get_adapter_registry,
    get_app_settings,
    get_component_registry,
    get_session_factory,
)
from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(
    settings: Settings = Depends(get_app_settings),
    registry: AdapterRegistry = Depends(get_adapter_registry),
    components: ComponentRegistry = Depends(get_component_registry),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> HealthResponse:
    """Return service liveness, model slot readiness, and SQLite health."""
    statuses = registry.list_statuses()
    configured_slots = sum(1 for item in statuses if item.configured)

    db_ok = True
    try:
        with session_factory() as session:
            session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    return HealthResponse(
        status="ok",
        service=settings.neuroroute_app_name,
        version=settings.neuroroute_version,
        environment=settings.neuroroute_env,
        phase=settings.neuroroute_phase,
        timestamp=datetime.now(UTC),
        configured_slots=configured_slots,
        total_slots=len(statuses),
        database_ready=db_ok,
        registered_components=len(components.list_descriptors()),
    )
