"""FastAPI application factory and ASGI entrypoint for NeuroRoute AI."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
import httpx

from app.adapters.registry import AdapterRegistry
from app.api.benchmarks import router as benchmarks_router
from app.api.complexity import router as complexity_router
from app.api.components import router as components_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.infer import router as infer_router
from app.api.models import router as models_router
from app.api.telemetry import router as telemetry_router
from app.api.tools import router as tools_router
from app.benchmark.service import BenchmarkRunner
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
    init_db(engine, include_benchmark_tables=False)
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

    benchmark_db_url = resolved_settings.neuroroute_benchmark_database_url
    benchmark_db_explicit = "neuroroute_benchmark_database_url" in resolved_settings.model_fields_set
    separate_memory_stores = not benchmark_db_explicit and (
        effective_db_url in {"sqlite://", "sqlite:///:memory:"}
        or ":memory:" in effective_db_url
    )
    if separate_memory_stores:
        benchmark_db_url = "sqlite:///:memory:"
    if benchmark_db_url == effective_db_url and not separate_memory_stores:
        raise ValueError("Benchmark database URL must be separate from the application database URL.")
    benchmark_engine = create_db_engine(benchmark_db_url)
    init_db(benchmark_engine)
    benchmark_session_factory = create_session_factory(benchmark_engine)
    benchmark_telemetry = TelemetryService(benchmark_session_factory, resolved_settings)
    benchmark_ingestion = DocumentIngestionService(benchmark_session_factory, resolved_settings)
    benchmark_call_guard = ModelCallGuard(resolved_settings)
    benchmark_registry = build_component_registry(
        settings=resolved_settings,
        session_factory=benchmark_session_factory,
        adapter_registry=adapter_registry,
        call_guard=benchmark_call_guard,
        ingestion_service=benchmark_ingestion,
    )
    benchmark_optimizer = RoutingOptimizer(session_factory=benchmark_session_factory)
    benchmark_orchestrator = AdaptiveInferenceOrchestrator(
        settings=resolved_settings,
        session_factory=benchmark_session_factory,
        registry=benchmark_registry,
        telemetry=benchmark_telemetry,
        ingestion=benchmark_ingestion,
        optimizer=benchmark_optimizer,
    )
    benchmark_runner = BenchmarkRunner(
        session_factory=benchmark_session_factory,
        orchestrator=benchmark_orchestrator,
        adapter_registry=adapter_registry,
        ingestion=benchmark_ingestion,
        settings=resolved_settings,
        call_guard=benchmark_call_guard,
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
        await benchmark_runner.shutdown()
        logger.info("Shutting down %s", resolved_settings.neuroroute_app_name)
        engine.dispose()
        benchmark_engine.dispose()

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
    app.state.benchmark_engine = benchmark_engine
    app.state.benchmark_session_factory = benchmark_session_factory
    app.state.benchmark_orchestrator = benchmark_orchestrator
    app.state.benchmark_ingestion_service = benchmark_ingestion
    app.state.benchmark_runner = benchmark_runner

    @app.get("/", include_in_schema=False)
    async def service_info() -> dict[str, str]:
        """Return service links for the backend root URL."""
        api_prefix = resolved_settings.neuroroute_api_prefix.rstrip("/")
        return {
            "service": resolved_settings.neuroroute_app_name,
            "version": resolved_settings.neuroroute_version,
            "phase": resolved_settings.neuroroute_phase,
            "health": f"{api_prefix}/health",
            "docs": "/docs",
            "openapi": "/openapi.json",
        }

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        """Avoid a missing-icon response for backend root visitors."""
        return Response(status_code=204)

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
    app.include_router(benchmarks_router, prefix=api_prefix)

    return app


app = create_app()
