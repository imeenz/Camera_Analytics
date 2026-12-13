"""Core schemas, model management, exporting, and unified processing engine.

Note: AnalyticsPipeline and ProcessingSessionManager are exposed lazily via
`__getattr__` so subpackages importing `src.core.schemas` never trigger
circular imports.
"""

from __future__ import annotations

from typing import Any

from .model_manager import ModelManager, get_default_model_manager
from .schemas import (
    BoundingBox,
    CrossingEvent,
    Detection,
    DetectionResult,
    EntryExitResult,
    FrameAnalyticsResult,
    FrameInfo,
    FramePacket,
    HeatmapResult,
    MultiZoneResult,
    OccupancyResult,
    QueueResult,
    SessionOutputs,
    SessionStatus,
    SourceType,
    TrackedPerson,
    TrackingResult,
    VideoMetadata,
    ZoneResult,
)

__all__ = [
    "AnalyticsPipeline",
    "AnnotatedVideoWriter",
    "BoundingBox",
    "CrossingEvent",
    "Detection",
    "DetectionResult",
    "EntryExitResult",
    "FrameAnalyticsResult",
    "FrameInfo",
    "FramePacket",
    "HeatmapResult",
    "ModelManager",
    "MultiZoneResult",
    "OccupancyResult",
    "ProcessingSession",
    "ProcessingSessionManager",
    "ProcessingSessionSnapshot",
    "QueueResult",
    "SessionExporter",
    "SessionOutputs",
    "SessionStatus",
    "SourceType",
    "TrackedPerson",
    "TrackingResult",
    "VideoMetadata",
    "ZoneResult",
    "get_default_model_manager",
]


def __getattr__(name: str) -> Any:
    if name == "AnalyticsPipeline":
        from .pipeline import AnalyticsPipeline

        return AnalyticsPipeline
    if name == "AnnotatedVideoWriter":
        from .video_writer import AnnotatedVideoWriter

        return AnnotatedVideoWriter
    if name == "SessionExporter":
        from .exporter import SessionExporter

        return SessionExporter
    if name in {"ProcessingSession", "ProcessingSessionManager", "ProcessingSessionSnapshot"}:
        from . import session_manager

        return getattr(session_manager, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
