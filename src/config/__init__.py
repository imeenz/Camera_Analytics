"""Configuration package for Camera Analytics."""

from .settings import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    DEFAULT_PROCESSING_SIZE,
    PROJECT_ROOT,
    AnalyticsConfig,
    DetectorConfig,
    HeatmapConfig,
    LineConfig,
    PathConfig,
    QueueConfig,
    TrackerConfig,
    ZoneConfig,
    resolve_project_path,
)

__all__ = [
    "AVAILABLE_MODELS",
    "DEFAULT_MODEL",
    "DEFAULT_PROCESSING_SIZE",
    "PROJECT_ROOT",
    "AnalyticsConfig",
    "DetectorConfig",
    "HeatmapConfig",
    "LineConfig",
    "PathConfig",
    "QueueConfig",
    "TrackerConfig",
    "ZoneConfig",
    "resolve_project_path",
]
