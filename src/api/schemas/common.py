"""Shared Pydantic response envelopes and error schemas."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    error: str
    detail: str
    status_code: int
    details: Any | None = None


class HealthResponse(BaseModel):
    """Service health and environment summary."""

    status: str = "ok"
    app_name: str
    version: str
    environment: str
    database_connected: bool
    torch_device: str
    available_models: list[str]
    active_sessions: int = 0
    max_concurrent_sessions: int


class MessageResponse(BaseModel):
    """Generic action confirmation response."""

    message: str
    data: dict[str, Any] = Field(default_factory=dict)
