"""FastAPI application factory and ASGI entrypoint for NeuroRoute AI."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx

from app.adapters.registry import AdapterRegistry
from app.api.health import router as health_router
from app.api.models import router as models_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Create and configure the NeuroRoute AI FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s (%s) in %s mode",
            resolved_settings.neuroroute_app_name,
            resolved_settings.neuroroute_phase,
            resolved_settings.neuroroute_env,
        )
        yield
        logger.info("Shutting down %s", resolved_settings.neuroroute_app_name)

    app = FastAPI(
        title=resolved_settings.neuroroute_app_name,
        version=resolved_settings.neuroroute_version,
        description="Self-Optimizing AI Inference Architecture (SNH-AI-02)",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.adapter_registry = AdapterRegistry(resolved_settings, transport=transport)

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

    return app


app = create_app()
