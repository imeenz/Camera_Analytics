"""Pydantic schemas for analysis execution, progress tracking, WebSockets, and results."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .cameras import EnabledAnalyticsConfig


class LineGeometryInput(BaseModel):
    """Configurable directional counting line."""

    name: str = "main_entrance"
    x1: float = 320.0
    y1: float = 0.0
    x2: float = 320.0
    y2: float = 360.0
    normalized: bool = False
    hysteresis_px: float = Field(default=8.0, ge=0.0)
    check_segment_bounds: bool = True


class ZoneGeometryInput(BaseModel):
    """Configurable rectangular or polygonal zone."""

    name: str = Field(..., min_length=1, max_length=64)
    zone_type: Literal["rect", "polygon"] = "rect"
    points: list[tuple[float, float]]
    normalized: bool = False
    point_mode: Literal["center", "foot"] = "center"


class AnalysisStartRequest(BaseModel):
    """Request to start asynchronous analysis on a video file, sample, webcam, or RTSP camera."""

    source_type: Literal["file", "sample", "webcam", "rtsp"]
    video_id: str | None = None
    camera_id: str | None = None
    device_index: int | None = Field(default=None, ge=0, le=32)
    rtsp_url: str | None = None
    username: str | None = None
    password: str | None = None

    model_name: Literal["yolov8n.pt", "yolov8s.pt"] = "yolov8n.pt"
    conf_threshold: float = Field(default=0.25, ge=0.05, le=0.95)
    frame_stride: int = Field(default=1, ge=1, le=30)
    max_frames: int | None = Field(default=None, ge=1)
    save_annotated_video: bool = True
    save_heatmap: bool = True

    analytics: EnabledAnalyticsConfig = Field(default_factory=EnabledAnalyticsConfig)
    counting_line: LineGeometryInput | None = None
    queue_zone: ZoneGeometryInput | None = None
    single_zone: ZoneGeometryInput | None = None
    multi_zones: list[ZoneGeometryInput] | None = None

    @model_validator(mode="after")
    def _validate_source_inputs(self) -> AnalysisStartRequest:
        if self.source_type in {"file", "sample"} and not self.video_id:
            raise ValueError(f"video_id is required when source_type is '{self.source_type}'.")
        if self.source_type in {"webcam", "rtsp"} and not self.camera_id:
            if self.source_type == "webcam" and self.device_index is None:
                self.device_index = 0
            elif self.source_type == "rtsp" and not self.rtsp_url:
                raise ValueError("Either camera_id or rtsp_url is required for source_type='rtsp'.")
        return self


class AnalysisSessionResponse(BaseModel):
    """Public representation of an analysis session (no local paths or raw credentials)."""

    session_id: str
    source_type: str
    source_reference: str
    camera_id: str | None = None
    video_id: str | None = None
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    processed_frames: int
    total_frames: int | None = None
    processing_fps: float
    progress_percentage: float | None = None
    error_message: str | None = None
    created_at: datetime


class AnalysisSessionListResponse(BaseModel):
    """Paginated/filtered list of historical and active analysis sessions."""

    sessions: list[AnalysisSessionResponse]
    total: int


class AnalysisOutputsResponse(BaseModel):
    """Available downloadable/streamable artifacts for an analysis session."""

    session_id: str
    status: str
    has_annotated_video: bool
    has_heatmap: bool
    has_summary_json: bool
    has_timeseries_csv: bool
    has_occupancy_csv: bool
    video_codec: str | None = None
    browser_compatible_video: bool = False
    video_url: str | None = None
    heatmap_url: str | None = None
    export_json_url: str | None = None
    export_csv_url: str | None = None


class AnalysisResultResponse(BaseModel):
    """Structured analytics summary and history returned to the frontend."""

    session_id: str
    status: str
    total_people_detected: int
    entries: int
    exits: int
    occupancy: int
    average_queue_size: float
    peak_occupancy: int
    occupancy_history: list[dict[str, Any]] = Field(default_factory=list)
    entry_exit_metrics: dict[str, Any] = Field(default_factory=dict)
    queue_metrics: dict[str, Any] = Field(default_factory=dict)
    zone_metrics: dict[str, Any] = Field(default_factory=dict)
    multi_zone_metrics: dict[str, Any] = Field(default_factory=dict)
    heatmap_metrics: dict[str, Any] = Field(default_factory=dict)
    outputs: AnalysisOutputsResponse | None = None
    created_at: datetime


class WebSocketProgressEvent(BaseModel):
    """Structured WebSocket telemetry frame pushed at configured broadcast intervals."""

    event_type: Literal["started", "progress", "completed", "cancelled", "stopped", "failed", "snapshot"]
    session_id: str
    status: str
    processed_frames: int
    total_frames: int | None = None
    progress_percentage: float | None = None
    processing_fps: float
    current_occupancy: int | None = None
    current_people: int | None = None
    peak_occupancy: int | None = None
    entries: int | None = None
    exits: int | None = None
    queue_size: int | None = None
    average_wait_sec: float | None = None
    zone_counts: dict[str, int] | None = None
    error_message: str | None = None
