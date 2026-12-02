"""FastAPI dependency providers for settings and adapter registry."""

from fastapi import Request

from app.adapters.registry import AdapterRegistry
from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    """Retrieve application Settings stored on FastAPI app state."""
    return request.app.state.settings


def get_adapter_registry(request: Request) -> AdapterRegistry:
    """Retrieve AdapterRegistry stored on FastAPI app state."""
    return request.app.state.adapter_registry
