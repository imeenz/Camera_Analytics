"""API Pydantic schemas package."""

from .analysis import (
    AnalysisOutputsResponse,
    AnalysisResultResponse,
    AnalysisSessionListResponse,
    AnalysisSessionResponse,
    AnalysisStartRequest,
    LineGeometryInput,
    WebSocketProgressEvent,
    ZoneGeometryInput,
)
from .cameras import (
    CameraConnectionCredentials,
    CameraCreateRequest,
    CameraListResponse,
    CameraResponse,
    CameraTestResponse,
    CameraUpdateRequest,
    EnabledAnalyticsConfig,
    WebcamDeviceResponse,
    WebcamListResponse,
)
from .common import ErrorResponse, HealthResponse, MessageResponse
from .videos import SampleVideoListResponse, VideoListResponse, VideoMetadataResponse

__all__ = [
    "AnalysisOutputsResponse",
    "AnalysisResultResponse",
    "AnalysisSessionListResponse",
    "AnalysisSessionResponse",
    "AnalysisStartRequest",
    "CameraConnectionCredentials",
    "CameraCreateRequest",
    "CameraListResponse",
    "CameraResponse",
    "CameraTestResponse",
    "CameraUpdateRequest",
    "EnabledAnalyticsConfig",
    "ErrorResponse",
    "HealthResponse",
    "LineGeometryInput",
    "MessageResponse",
    "SampleVideoListResponse",
    "VideoListResponse",
    "VideoMetadataResponse",
    "WebSocketProgressEvent",
    "WebcamDeviceResponse",
    "WebcamListResponse",
    "ZoneGeometryInput",
]
