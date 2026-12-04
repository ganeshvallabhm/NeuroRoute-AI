"""Abstract computational component contract and canonical execution metadata."""

from abc import ABC, abstractmethod
import asyncio
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.adapters.base import TokenUsage

ComponentCategory = Literal[
    "deterministic_tool",
    "retrieval",
    "vision",
    "model",
    "verifier",
    "estimator",
]


class ComponentDescriptor(BaseModel):
    """Public metadata describing a registered allowlisted computational component."""

    component_id: str
    category: ComponentCategory
    name: str
    description: str
    capabilities: list[str]
    timeout_seconds: float
    allowlisted: bool = True
    uses_llm: bool = False
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class ComponentExecutionResult(BaseModel):
    """Normalized execution output and telemetry returned by any registered component."""

    component_id: str
    category: ComponentCategory
    status: Literal["success", "error", "timeout", "unavailable", "rejected"]
    latency_ms: float
    output: dict[str, Any] | None = None
    provider: str | None = None
    model_id: str | None = None
    usage: TokenUsage | None = None
    is_model_call: bool = False
    error_category: str | None = None
    error_message: str | None = None
    http_attempts: int = 1


class ComponentError(Exception):
    """Raised when a component validates inputs poorly or fails during execution."""

    def __init__(
        self,
        message: str,
        *,
        status: Literal["error", "timeout", "unavailable", "rejected"] = "error",
        error_category: str = "execution_error",
        http_attempts: int = 0,
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.error_category = error_category
        self.http_attempts = http_attempts
        self.provider = provider
        self.model_id = model_id


class BaseComponent(ABC):
    """Abstract base class for every allowlisted NeuroRoute computational component."""

    component_id: str
    category: ComponentCategory
    name: str
    description: str
    capabilities: list[str]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    uses_llm: bool = False

    def __init__(self, *, timeout_seconds: float = 10.0) -> None:
        self.timeout_seconds = timeout_seconds

    def adapter_endpoint(self) -> tuple[str, str, bool] | None:
        """Return (provider, base_url, is_configured) if backed by a model adapter."""
        return None

    def descriptor(self) -> ComponentDescriptor:
        """Return schema-backed component descriptor for API discovery and DAG validation."""
        return ComponentDescriptor(
            component_id=self.component_id,
            category=self.category,
            name=self.name,
            description=self.description,
            capabilities=list(self.capabilities),
            timeout_seconds=self.timeout_seconds,
            allowlisted=True,
            uses_llm=self.uses_llm,
            input_schema=self.input_model.model_json_schema(),
            output_schema=self.output_model.model_json_schema(),
        )

    @abstractmethod
    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        """Execute validated input and return (output_model, extra_telemetry_dict)."""

    async def execute(
        self,
        raw_input: dict[str, Any] | BaseModel,
        *,
        timeout_seconds: float | None = None,
    ) -> ComponentExecutionResult:
        """Validate input, enforce timeout, measure monotonic latency, and capture errors."""
        start = time.monotonic()
        effective_timeout = max(0.001, min(timeout_seconds or self.timeout_seconds, 120.0))
        try:
            parsed = (
                raw_input
                if isinstance(raw_input, self.input_model)
                else self.input_model.model_validate(raw_input)
            )
        except Exception as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status="rejected",
                latency_ms=elapsed,
                is_model_call=self.uses_llm,
                error_category="invalid_input",
                error_message=str(exc)[:300],
                http_attempts=0,
            )

        try:
            output_model, extra = await asyncio.wait_for(
                self._run(parsed),
                timeout=effective_timeout,
            )
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status="success",
                latency_ms=elapsed,
                output=output_model.model_dump(),
                provider=extra.get("provider"),
                model_id=extra.get("model_id"),
                usage=extra.get("usage"),
                is_model_call=bool(extra.get("is_model_call", self.uses_llm)),
                http_attempts=int(extra.get("http_attempts", 1)),
            )
        except TimeoutError:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status="timeout",
                latency_ms=elapsed,
                is_model_call=self.uses_llm,
                error_category="timeout",
                error_message=f"Component {self.component_id} timed out after {self.timeout_seconds:.1f}s.",
            )
        except ComponentError as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status=exc.status,
                latency_ms=elapsed,
                provider=exc.provider,
                model_id=exc.model_id,
                is_model_call=self.uses_llm,
                error_category=exc.error_category,
                error_message=exc.message[:300],
                http_attempts=exc.http_attempts,
            )
        except asyncio.CancelledError:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status="error",
                latency_ms=elapsed,
                is_model_call=self.uses_llm,
                error_category="cancelled",
                error_message="Component execution was cancelled.",
            )
        except Exception as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ComponentExecutionResult(
                component_id=self.component_id,
                category=self.category,
                status="error",
                latency_ms=elapsed,
                is_model_call=self.uses_llm,
                error_category="unexpected_error",
                error_message=f"Unexpected component failure: {type(exc).__name__}"[:300],
            )
