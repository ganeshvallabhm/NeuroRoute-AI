"""Schemas for model status and connectivity verification endpoints."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.adapters.base import ConnectivityResult
from app.adapters.registry import SlotStatus
from app.core.config import ModelSlotName


class ModelsStatusResponse(BaseModel):
    """Summary of all configured model slots without exposing secrets."""

    slots: list[SlotStatus]
    configured_count: int
    total_count: int


class ConnectivityTestRequest(BaseModel):
    """Request payload for running real model connectivity probes."""

    slot: ModelSlotName | None = Field(
        default=None,
        description="Optional single slot to probe; omit to probe all configured slots.",
    )
    prompt: str = Field(
        default="Reply with OK.",
        min_length=1,
        max_length=200,
        description="Short probe prompt sent to configured model endpoint(s).",
    )


class ConnectivityTestResponse(BaseModel):
    """Aggregated connectivity check report across probed slots."""

    results: list[ConnectivityResult]
    connected_count: int
    checked_at: datetime
