"""FastAPI dependency providers for settings, registries, database, and services."""

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.registry import AdapterRegistry
from app.benchmark.service import BenchmarkRunner
from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.engine.optimizer import RoutingOptimizer
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.services.telemetry import TelemetryService
from app.tools.ingestion import DocumentIngestionService


def get_app_settings(request: Request) -> Settings:
    """Retrieve application Settings stored on FastAPI app state."""
    return request.app.state.settings


def get_adapter_registry(request: Request) -> AdapterRegistry:
    """Retrieve AdapterRegistry stored on FastAPI app state."""
    return request.app.state.adapter_registry


def get_component_registry(request: Request) -> ComponentRegistry:
    """Retrieve allowlisted ComponentRegistry stored on FastAPI app state."""
    return request.app.state.component_registry


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """Retrieve SQLAlchemy Session factory stored on FastAPI app state."""
    return request.app.state.session_factory


def get_telemetry_service(request: Request) -> TelemetryService:
    """Retrieve TelemetryService stored on FastAPI app state."""
    return request.app.state.telemetry_service


def get_ingestion_service(request: Request) -> DocumentIngestionService:
    """Retrieve DocumentIngestionService stored on FastAPI app state."""
    return request.app.state.ingestion_service


def get_routing_optimizer(request: Request) -> RoutingOptimizer:
    """Retrieve RoutingOptimizer stored on FastAPI app state."""
    return request.app.state.routing_optimizer


def get_orchestrator(request: Request) -> AdaptiveInferenceOrchestrator:
    """Retrieve AdaptiveInferenceOrchestrator stored on FastAPI app state."""
    return request.app.state.orchestrator


def get_benchmark_runner(request: Request) -> BenchmarkRunner:
    """Retrieve the isolated benchmark runner stored on FastAPI application state."""
    return request.app.state.benchmark_runner
