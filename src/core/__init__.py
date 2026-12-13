"""Core schemas and model management.

Note: AnalyticsPipeline is intentionally imported from `src.core.pipeline`
directly (or via lazy `__getattr__`) so subpackages importing `src.core.schemas`
never trigger circular imports back through `pipeline.py`.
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
    HeatmapResult,
    MultiZoneResult,
    OccupancyResult,
    QueueResult,
    TrackedPerson,
    TrackingResult,
    ZoneResult,
)

__all__ = [
    "AnalyticsPipeline",
    "BoundingBox",
    "CrossingEvent",
    "Detection",
    "DetectionResult",
    "EntryExitResult",
    "FrameAnalyticsResult",
    "FrameInfo",
    "HeatmapResult",
    "ModelManager",
    "MultiZoneResult",
    "OccupancyResult",
    "QueueResult",
    "TrackedPerson",
    "TrackingResult",
    "ZoneResult",
    "get_default_model_manager",
]


def __getattr__(name: str) -> Any:
    if name == "AnalyticsPipeline":
        from .pipeline import AnalyticsPipeline

        return AnalyticsPipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
