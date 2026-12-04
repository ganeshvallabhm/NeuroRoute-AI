"""Provider-independent abstract base interface and canonical schemas for AI models."""

from abc import ABC, abstractmethod
from datetime import UTC, datetime
import time
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from app.core.config import ModelSlotName, ProviderKind

ConnectivityStatus = Literal["connected", "unconfigured", "unreachable", "error"]
ErrorCategory = Literal[
    "unconfigured",
    "rate_limited",
    "timeout",
    "unreachable",
    "auth_error",
    "model_unavailable",
    "provider_error",
    "invalid_input",
]
CostStatus = Literal["free_tier", "estimated", "unknown", "not_applicable"]


class ModelMessage(BaseModel):
    """Canonical chat message passed to any model provider."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class ModelRequest(BaseModel):
    """Canonical provider-independent model inference request."""

    messages: list[ModelMessage] = Field(min_length=1)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=120.0)
    image_base64: str | None = None
    image_mime_type: str | None = None


class TokenUsage(BaseModel):
    """Observed token usage and separated cost metadata (never fabricated)."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    thinking_tokens: int | None = None
    total_tokens: int | None = None
    raw_usage: dict[str, Any] | None = None
    actual_billed_cost_usd: float | None = None
    estimated_equivalent_cost_usd: float | None = None
    estimated_cost_usd: float | None = None
    cost_status: CostStatus = "unknown"


class ModelResponse(BaseModel):
    """Canonical provider-independent model inference response."""

    provider: ProviderKind
    model_id: str
    content: str
    latency_ms: float
    usage: TokenUsage = Field(default_factory=TokenUsage)
    finish_reason: str | None = None


class ConnectivityResult(BaseModel):
    """Honest result of probing a configured model slot."""

    slot: ModelSlotName
    provider: ProviderKind
    model_id: str
    base_url: str
    configured: bool
    reachable: bool
    status: ConnectivityStatus
    latency_ms: float | None = None
    response_preview: str | None = None
    usage: TokenUsage | None = None
    error: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AdapterError(Exception):
    """Structured error raised by model adapters when inference fails."""

    def __init__(
        self,
        message: str,
        *,
        kind: Literal["unconfigured", "unreachable", "error"] = "error",
        error_category: ErrorCategory | None = None,
        status_code: int | None = None,
        attempts: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status_code = status_code
        self.attempts = attempts
        if error_category is not None:
            self.error_category = error_category
        elif kind == "unconfigured":
            self.error_category = "unconfigured"
        elif kind == "unreachable":
            self.error_category = "unreachable"
        else:
            self.error_category = "provider_error"


def is_local_url(url: str) -> bool:
    """Return True if URL targets localhost or loopback address."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


class BaseModelAdapter(ABC):
    """Abstract base class defining the provider-independent AI adapter contract."""

    provider: ProviderKind

    def __init__(
        self,
        *,
        slot: ModelSlotName,
        model_id: str,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.slot = slot
        self.model_id = model_id.strip()
        self.base_url = base_url.strip().rstrip("/")
        self.api_key = api_key.strip() if api_key else None
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required endpoint, model ID, and credentials exist."""

    @abstractmethod
    def missing_configuration_reason(self) -> str | None:
        """Describe what configuration is missing, or None if configured."""

    @abstractmethod
    async def generate(self, request: ModelRequest) -> ModelResponse:
        """Execute a model inference call and return normalized output and telemetry."""

    async def _post_json(
        self,
        url: str,
        *,
        payload: dict[str, Any],
        headers: dict[str, str],
        timeout_seconds: float | None = None,
    ) -> tuple[dict[str, Any], float]:
        """Send an async JSON POST request and return (response_json, elapsed_ms)."""
        effective_timeout = timeout_seconds or self.timeout_seconds
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=effective_timeout,
                transport=self.transport,
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise AdapterError(
                f"Request timed out after {effective_timeout:.1f}s.",
                kind="unreachable",
                error_category="timeout",
            ) from exc
        except httpx.RequestError as exc:
            raise AdapterError(
                f"Network connection failed ({exc.__class__.__name__}).",
                kind="unreachable",
                error_category="unreachable",
            ) from exc

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

        if response.status_code >= 400:
            snippet = response.text.strip().replace("\n", " ")[:240]
            detail = f" ({snippet})" if snippet else ""
            category: ErrorCategory = "provider_error"
            if response.status_code == 429:
                category = "rate_limited"
            elif response.status_code in {401, 403}:
                category = "auth_error"
            elif response.status_code in {404, 503}:
                category = "model_unavailable"
            raise AdapterError(
                f"Provider returned HTTP {response.status_code}{detail}",
                kind="error",
                error_category=category,
                status_code=response.status_code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise AdapterError(
                "Provider returned invalid JSON response.",
                kind="error",
                status_code=response.status_code,
            ) from exc

        if not isinstance(data, dict):
            raise AdapterError(
                "Provider returned unexpected non-object JSON payload.",
                kind="error",
                status_code=response.status_code,
            )
        return data, elapsed_ms

    async def check_connectivity(self, prompt: str = "Reply with OK.") -> ConnectivityResult:
        """Probe the configured model endpoint honestly without fabricating output."""
        if not self.is_configured():
            return ConnectivityResult(
                slot=self.slot,
                provider=self.provider,
                model_id=self.model_id,
                base_url=self.base_url,
                configured=False,
                reachable=False,
                status="unconfigured",
                error=self.missing_configuration_reason(),
            )

        probe_request = ModelRequest(
            messages=[ModelMessage(role="user", content=prompt)],
            temperature=0.0,
            max_tokens=256,
            timeout_seconds=min(self.timeout_seconds, 20.0),
        )
        start = time.perf_counter()
        try:
            response = await self.generate(probe_request)
            preview = response.content.strip()[:160]
            return ConnectivityResult(
                slot=self.slot,
                provider=self.provider,
                model_id=self.model_id,
                base_url=self.base_url,
                configured=True,
                reachable=True,
                status="connected",
                latency_ms=response.latency_ms,
                response_preview=preview,
                usage=response.usage,
            )
        except AdapterError as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return ConnectivityResult(
                slot=self.slot,
                provider=self.provider,
                model_id=self.model_id,
                base_url=self.base_url,
                configured=True,
                reachable=False,
                status=exc.kind,
                latency_ms=elapsed_ms,
                error=exc.message,
            )
