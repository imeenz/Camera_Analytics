"""Pydantic schemas for camera registration, updates, connection testing, and webcams."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class EnabledAnalyticsConfig(BaseModel):
    """Toggleable computer-vision analytics features."""

    detection: bool = True
    tracking: bool = True
    entry_exit: bool = True
    occupancy: bool = True
    queue: bool = True
    single_zone: bool = True
    multi_zone: bool = True
    heatmap: bool = True


class CameraCreateRequest(BaseModel):
    """Request payload to register an RTSP or local webcam source."""

    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=128)
    source_type: Literal["rtsp", "webcam"]
    rtsp_url: str | None = None
    device_index: int | None = Field(default=None, ge=0, le=32)
    transport: Literal["tcp", "udp"] = "tcp"
    enabled_analytics: EnabledAnalyticsConfig = Field(default_factory=EnabledAnalyticsConfig)
    config_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_source_fields(self) -> CameraCreateRequest:
        if self.source_type == "rtsp":
            if not self.rtsp_url or not self.rtsp_url.strip():
                raise ValueError("rtsp_url is required when source_type is 'rtsp'.")
        elif self.source_type == "webcam":
            if self.device_index is None:
                self.device_index = 0
        return self


class CameraUpdateRequest(BaseModel):
    """Partial update payload for an existing camera."""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=128)
    rtsp_url: str | None = None
    device_index: int | None = Field(default=None, ge=0, le=32)
    transport: Literal["tcp", "udp"] | None = None
    enabled_analytics: EnabledAnalyticsConfig | None = None
    config_json: dict[str, Any] | None = None


class CameraConnectionCredentials(BaseModel):
    """Optional transient credentials supplied at test or stream-start time (never stored)."""

    username: str | None = None
    password: str | None = None
    rtsp_url_override: str | None = None


class CameraResponse(BaseModel):
    """Public camera representation with sanitized connection string."""

    id: str
    name: str
    description: str | None
    location: str | None
    source_type: Literal["rtsp", "webcam"]
    sanitized_source: str
    device_index: int | None
    transport: str
    connection_status: str
    requires_credentials: bool = False
    enabled_analytics: dict[str, Any]
    config_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class CameraListResponse(BaseModel):
    """Response listing registered cameras."""

    cameras: list[CameraResponse]
    total: int


class CameraTestResponse(BaseModel):
    """Result of testing a camera connection."""

    camera_id: str
    success: bool
    connection_status: str
    sanitized_source: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    message: str


class CameraStreamResponse(BaseModel):
    """Opaque browser stream lease; camera credentials are never returned."""

    stream_id: str
    stream_url: str
    status: str
    mode: str


class CameraStreamStatusResponse(BaseModel):
    """Connection and analytics telemetry for one active browser stream lease."""

    stream_id: str
    camera_id: str | None = None
    status: str
    mode: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    error_message: str | None = None
    occupancy: int | None = None
    entries: int | None = None
    exits: int | None = None
    queue_size: int | None = None
    processing_fps: float | None = None


class CameraStreamStopResponse(BaseModel):
    """Acknowledgement for releasing a browser stream lease."""

    stream_id: str
    stopped: bool = True


class WebcamDeviceResponse(BaseModel):
    """Discovered local webcam device descriptor."""

    device_index: int
    width: int
    height: int
    fps: float


class WebcamListResponse(BaseModel):
    """Response listing available local webcams."""

    webcams: list[WebcamDeviceResponse]
    total: int
