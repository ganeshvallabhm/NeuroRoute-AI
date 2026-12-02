"""Computational component registry inspection endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_component_registry
from app.components.base import ComponentDescriptor
from app.components.registry import ComponentNotAllowedError, ComponentRegistry
from app.schemas.phase1 import ComponentsListResponse

router = APIRouter(prefix="/components", tags=["components"])


@router.get("", response_model=ComponentsListResponse, summary="List allowlisted components")
async def list_components(
    registry: ComponentRegistry = Depends(get_component_registry),
) -> ComponentsListResponse:
    """Return metadata and JSON schemas for all allowlisted computational components."""
    descriptors = registry.list_descriptors()
    return ComponentsListResponse(components=descriptors, total_count=len(descriptors))


@router.get(
    "/{component_id}",
    response_model=ComponentDescriptor,
    summary="Inspect a single allowlisted component",
)
async def get_component(
    component_id: str,
    registry: ComponentRegistry = Depends(get_component_registry),
) -> ComponentDescriptor:
    """Return metadata for a specific allowlisted component or 404 if disallowed."""
    try:
        return registry.get(component_id).descriptor()
    except ComponentNotAllowedError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
