"""Reliability guardrails: concurrency limits, input bounds, and safe transient retries."""

import asyncio
import time

from app.adapters.base import AdapterError, BaseModelAdapter, ModelRequest, ModelResponse
from app.core.config import Settings

_NON_RETRYABLE_CATEGORIES = frozenset(
    {"unconfigured", "rate_limited", "auth_error", "invalid_input"}
)
_RETRYABLE_STATUS_CODES = frozenset({500, 502, 503, 504})


def is_transient_adapter_error(exc: AdapterError) -> bool:
    """Return True only for transient errors safe to retry once within free-tier rules."""
    if exc.error_category in _NON_RETRYABLE_CATEGORIES:
        return False
    if exc.status_code == 404:
        return False
    if exc.error_category in {"timeout", "unreachable"}:
        return True
    if exc.status_code in _RETRYABLE_STATUS_CODES:
        return True
    return False


def sanitize_error_message(message: str, *, max_length: int = 300) -> str:
    """Trim and normalize error messages without leaking multiline internals."""
    cleaned = " ".join(message.strip().split())
    return cleaned[:max_length]


class ModelCallGuard:
    """Applies concurrency caps, prompt length validation, and bounded transient retries."""

    def __init__(self, settings: Settings, *, max_attempts: int | None = None) -> None:
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.neuroroute_max_concurrent_model_calls)
        self.max_attempts = max_attempts or (1 + settings.neuroroute_max_transient_retries)

    def validate_request(self, request: ModelRequest) -> None:
        """Enforce maximum prompt character bounds prior to calling a provider."""
        total_chars = sum(len(msg.content) for msg in request.messages)
        if total_chars > self._settings.neuroroute_max_prompt_chars:
            raise AdapterError(
                f"Prompt exceeds maximum limit of {self._settings.neuroroute_max_prompt_chars} characters.",
                kind="error",
                error_category="invalid_input",
            )

    async def call_adapter(
        self,
        adapter: BaseModelAdapter,
        request: ModelRequest,
    ) -> tuple[ModelResponse, int]:
        """Execute adapter.generate under concurrency semaphore and bounded transient retries."""
        self.validate_request(request)
        if not adapter.is_configured():
            raise AdapterError(
                adapter.missing_configuration_reason() or "Model slot is unconfigured.",
                kind="unconfigured",
                error_category="unconfigured",
            )

        max_attempts = self.max_attempts
        timeout = request.timeout_seconds or self._settings.neuroroute_request_timeout_seconds
        last_error: AdapterError | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                async with self._semaphore:
                    start = time.monotonic()
                    response = await asyncio.wait_for(
                        adapter.generate(request),
                        timeout=timeout + 2.0,
                    )
                    measured_ms = round((time.monotonic() - start) * 1000.0, 2)
                    if response.latency_ms <= 0:
                        response.latency_ms = measured_ms
                    return response, attempt
            except TimeoutError as exc:
                last_error = AdapterError(
                    f"Model execution exceeded timeout of {timeout:.1f}s.",
                    kind="unreachable",
                    error_category="timeout",
                )
                last_error.__cause__ = exc
            except AdapterError as exc:
                last_error = AdapterError(
                    sanitize_error_message(exc.message),
                    kind=exc.kind,
                    error_category=exc.error_category,
                    status_code=exc.status_code,
                    attempts=attempt,
                )
                if not is_transient_adapter_error(last_error):
                    raise last_error

            if attempt < max_attempts:
                backoff = self._settings.neuroroute_retry_backoff_seconds * attempt
                if backoff > 0:
                    await asyncio.sleep(backoff)

        assert last_error is not None
        last_error.attempts = max_attempts
        raise last_error
