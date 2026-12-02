"""FastAPI application factory and ASGI entrypoint for NeuroRoute AI."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx

from app.adapters.registry import AdapterRegistry
from app.api.complexity import router as complexity_router
from app.api.components import router as components_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.infer import router as infer_router
from app.api.models import router as models_router
from app.api.telemetry import router as telemetry_router
from app.api.tools import router as tools_router
from app.components.model_components import build_component_registry
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.database import create_db_engine, create_session_factory, init_db
from app.engine.optimizer import RoutingOptimizer
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.services.reliability import ModelCallGuard
from app.services.telemetry import TelemetryService
from app.tools.ingestion import DocumentIngestionService

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    database_url: str | None = None,
) -> FastAPI:
    """Create and configure the NeuroRoute AI FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging()

    effective_db_url = database_url or resolved_settings.neuroroute_database_url
    engine = create_db_engine(effective_db_url)
    init_db(engine)
    session_factory = create_session_factory(engine)

    adapter_registry = AdapterRegistry(resolved_settings, transport=transport)
    call_guard = ModelCallGuard(resolved_settings)
    telemetry_service = TelemetryService(session_factory, resolved_settings)
    ingestion_service = DocumentIngestionService(session_factory, resolved_settings)
    component_registry = build_component_registry(
        settings=resolved_settings,
        session_factory=session_factory,
        adapter_registry=adapter_registry,
        call_guard=call_guard,
        ingestion_service=ingestion_service,
    )
    routing_optimizer = RoutingOptimizer(session_factory=session_factory)
    orchestrator = AdaptiveInferenceOrchestrator(
        settings=resolved_settings,
        session_factory=session_factory,
        registry=component_registry,
        telemetry=telemetry_service,
        ingestion=ingestion_service,
        optimizer=routing_optimizer,
    )

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s (%s) in %s mode",
            resolved_settings.neuroroute_app_name,
            resolved_settings.neuroroute_phase,
            resolved_settings.neuroroute_env,
        )
        yield
        logger.info("Shutting down %s", resolved_settings.neuroroute_app_name)
        engine.dispose()

    app = FastAPI(
        title=resolved_settings.neuroroute_app_name,
        version=resolved_settings.neuroroute_version,
        description="Self-Optimizing AI Inference Architecture (SNH-AI-02)",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.db_engine = engine
    app.state.session_factory = session_factory
    app.state.adapter_registry = adapter_registry
    app.state.call_guard = call_guard
    app.state.telemetry_service = telemetry_service
    app.state.ingestion_service = ingestion_service
    app.state.component_registry = component_registry
    app.state.routing_optimizer = routing_optimizer
    app.state.orchestrator = orchestrator

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.neuroroute_cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    api_prefix = resolved_settings.neuroroute_api_prefix.rstrip("/")
    app.include_router(health_router)
    app.include_router(health_router, prefix=api_prefix)
    app.include_router(models_router, prefix=api_prefix)
    app.include_router(components_router, prefix=api_prefix)
    app.include_router(tools_router, prefix=api_prefix)
    app.include_router(documents_router, prefix=api_prefix)
    app.include_router(complexity_router, prefix=api_prefix)
    app.include_router(telemetry_router, prefix=api_prefix)
    app.include_router(infer_router, prefix=api_prefix)

    return app


app = create_app()
