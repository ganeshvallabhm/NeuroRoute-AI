"""Allowlisted computational component registry for Phase 1 tools, models, and analyzers."""

from app.components.base import BaseComponent, ComponentDescriptor


class ComponentNotAllowedError(KeyError):
    """Raised when requesting a component that is not registered on the allowlist."""


class ComponentRegistry:
    """Central explicit allowlist registry of all computational components."""

    def __init__(self) -> None:
        self._components: dict[str, BaseComponent] = {}

    def register(self, component: BaseComponent) -> None:
        """Register an explicitly allowlisted component instance."""
        if component.component_id in self._components:
            raise ValueError(f"Duplicate component_id: {component.component_id}")
        self._components[component.component_id] = component

    def is_allowlisted(self, component_id: str) -> bool:
        """Return True iff component_id is registered."""
        return component_id in self._components

    def get(self, component_id: str) -> BaseComponent:
        """Return registered component or raise ComponentNotAllowedError."""
        component = self._components.get(component_id)
        if component is None:
            raise ComponentNotAllowedError(
                f"Component '{component_id}' is not registered in the NeuroRoute allowlist."
            )
        return component

    def list_descriptors(self) -> list[ComponentDescriptor]:
        """Return typed descriptors for every allowlisted component in registration order."""
        return [component.descriptor() for component in self._components.values()]
