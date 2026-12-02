"""Health check response schema."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Service liveness and configuration readiness summary."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    phase: str
    timestamp: datetime
    configured_slots: int
    total_slots: int
    database_ready: bool = True
    registered_components: int = 0
