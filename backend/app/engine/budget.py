"""Async-safe computational budget controller with concurrent reservation."""

import asyncio
import time

from app.schemas.infer import BudgetUsageSummary


class BudgetExceededError(RuntimeError):
    """Raised when an execution step exceeds model call, token, time, or escalation budgets."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BudgetController:
    """Enforces model-call, token, duration, and escalation limits with atomic reservations."""

    def __init__(
        self,
        *,
        max_model_calls: int,
        max_execution_seconds: float,
        max_token_budget: int,
        max_escalations: int,
    ) -> None:
        self.max_model_calls = max_model_calls
        self.max_execution_seconds = max_execution_seconds
        self.max_token_budget = max_token_budget
        self.max_escalations = max_escalations

        self._used_model_calls = 0
        self._used_total_tokens = 0
        self._used_escalations = 0
        self._reserved_tokens = 0
        self._http_attempts = 0
        self._start_monotonic = time.monotonic()
        self._lock = asyncio.Lock()

    def elapsed_seconds(self) -> float:
        return round(time.monotonic() - self._start_monotonic, 3)

    def remaining_seconds(self) -> float:
        return max(0.0, self.max_execution_seconds - (time.monotonic() - self._start_monotonic))

    def is_time_exceeded(self) -> bool:
        return self.remaining_seconds() <= 0.0

    def remaining_model_calls(self) -> int:
        return max(0, self.max_model_calls - self._used_model_calls)

    def remaining_tokens(self) -> int:
        return max(0, self.max_token_budget - max(self._used_total_tokens, self._reserved_tokens))

    def remaining_escalations(self) -> int:
        return max(0, self.max_escalations - self._used_escalations)

    async def record_http_attempts(self, attempts: int) -> None:
        if attempts <= 0:
            return
        async with self._lock:
            self._http_attempts += max(1, attempts)

    async def reserve_model_call(self, *, estimated_min_tokens: int = 16) -> None:
        """Atomically reserve one model-call slot before launching an async provider call."""
        async with self._lock:
            if self.is_time_exceeded():
                raise BudgetExceededError(
                    f"Execution duration budget ({self.max_execution_seconds:.1f}s) exhausted."
                )
            if self._used_model_calls >= self.max_model_calls:
                raise BudgetExceededError(
                    f"Model call budget ({self.max_model_calls}) exhausted."
                )
            if self._used_total_tokens + estimated_min_tokens > self.max_token_budget:
                raise BudgetExceededError(
                    f"Token budget ({self.max_token_budget}) insufficient for next model call."
                )
            self._used_model_calls += 1
            self._reserved_tokens += max(estimated_min_tokens, 16)

    async def reconcile_tokens(self, provider_total_tokens: int | None) -> None:
        """Reconcile actual provider-reported total tokens after execution completes."""
        if provider_total_tokens is None or provider_total_tokens <= 0:
            return
        async with self._lock:
            self._used_total_tokens += provider_total_tokens

    async def reserve_escalation(self) -> int:
        """Reserve an escalation attempt if within max_escalations and remaining time."""
        async with self._lock:
            if self.is_time_exceeded():
                raise BudgetExceededError("Execution duration budget exhausted before escalation.")
            if self._used_escalations >= self.max_escalations:
                raise BudgetExceededError(
                    f"Escalation limit ({self.max_escalations}) reached."
                )
            self._used_escalations += 1
            return self._used_escalations

    def summary(self) -> BudgetUsageSummary:
        return BudgetUsageSummary(
            max_model_calls=self.max_model_calls,
            used_model_calls=self._used_model_calls,
            max_execution_seconds=self.max_execution_seconds,
            elapsed_seconds=self.elapsed_seconds(),
            max_token_budget=self.max_token_budget,
            used_total_tokens=self._used_total_tokens,
            max_escalations=self.max_escalations,
            used_escalations=self._used_escalations,
            http_attempts=self._http_attempts,
        )
