"""Shared immutable/structured data models for detection, tracking, and analytics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class FrameInfo:
    """Metadata describing a single video frame."""

    frame_index: int
    timestamp_sec: float
    width: int
    height: int
    source_fps: float = 30.0


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned bounding box in pixel coordinates (x1, y1, x2, y2)."""

    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def center(self) -> tuple[float, float]:
        """Return (center_x, center_y)."""
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)

    @property
    def foot_point(self) -> tuple[float, float]:
        """Return bottom-center (center_x, y2) suitable for floor-plane analytics."""
        return ((self.x1 + self.x2) / 2.0, self.y2)

    @property
    def width(self) -> float:
        """Return non-negative box width."""
        return max(0.0, self.x2 - self.x1)

    @property
    def height(self) -> float:
        """Return non-negative box height."""
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self) -> float:
        """Return box area in square pixels."""
        return self.width * self.height

    def to_xywh(self) -> tuple[float, float, float, float]:
        """Return (center_x, center_y, width, height)."""
        cx, cy = self.center
        return (cx, cy, self.width, self.height)

    def reference_point(self, mode: Literal["center", "foot"] = "center") -> tuple[float, float]:
        """Return reference point according to mode."""
        return self.foot_point if mode == "foot" else self.center


@dataclass(frozen=True)
class Detection:
    """Single object detection emitted by PersonDetector."""

    bbox: BoundingBox
    confidence: float
    class_id: int = 0
    class_name: str = "person"


@dataclass
class DetectionResult:
    """Collection of detections for one frame."""

    frame_info: FrameInfo
    detections: list[Detection] = field(default_factory=list)

    @property
    def count(self) -> int:
        """Return number of detections."""
        return len(self.detections)

    def to_arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return (xywh [N,4], conf [N], cls [N]) float32 arrays."""
        if not self.detections:
            return (
                np.empty((0, 4), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
            )
        xywh = np.asarray([d.bbox.to_xywh() for d in self.detections], dtype=np.float32)
        conf = np.asarray([d.confidence for d in self.detections], dtype=np.float32)
        cls = np.asarray([d.class_id for d in self.detections], dtype=np.float32)
        return xywh, conf, cls


@dataclass(frozen=True)
class TrackedPerson:
    """Single tracked person emitted by PeopleTracker."""

    track_id: int
    bbox: BoundingBox
    confidence: float
    class_id: int = 0
    class_name: str = "person"


@dataclass
class TrackingResult:
    """Collection of active tracked persons for one frame."""

    frame_info: FrameInfo
    tracks: list[TrackedPerson] = field(default_factory=list)

    @property
    def count(self) -> int:
        """Return number of active tracks."""
        return len(self.tracks)

    @property
    def track_ids(self) -> list[int]:
        """Return list of active track IDs."""
        return [track.track_id for track in self.tracks]


@dataclass(frozen=True)
class CrossingEvent:
    """Recorded line-crossing event."""

    track_id: int
    direction: Literal["enter", "exit"]
    timestamp_sec: float
    frame_index: int


@dataclass
class EntryExitResult:
    """Entry/exit counter state after processing a frame."""

    frame_info: FrameInfo
    entered_total: int
    exited_total: int
    net_count: int
    new_events: list[CrossingEvent] = field(default_factory=list)


@dataclass
class OccupancyResult:
    """Occupancy counter state after processing a frame."""

    frame_info: FrameInfo
    raw_count: int
    occupancy: int
    changed: bool


@dataclass
class QueueResult:
    """Queue analytics state after processing a frame."""

    frame_info: FrameInfo
    queue_size: int
    avg_wait_sec: float
    completed_count: int
    active_track_ids: list[int] = field(default_factory=list)
    newly_completed_waits_sec: list[float] = field(default_factory=list)


@dataclass
class ZoneResult:
    """Single-zone analytics state after processing a frame."""

    frame_info: FrameInfo
    zone_name: str
    count: int
    track_ids: list[int] = field(default_factory=list)


@dataclass
class MultiZoneResult:
    """Multi-zone analytics state after processing a frame."""

    frame_info: FrameInfo
    zone_counts: dict[str, int] = field(default_factory=dict)
    zone_track_ids: dict[str, list[int]] = field(default_factory=dict)


@dataclass
class HeatmapResult:
    """Spatial heatmap state after processing a frame."""

    frame_info: FrameInfo
    has_activity: bool
    max_intensity: float
    total_samples: int
    overlay_frame: np.ndarray | None = None
    heatmap_color: np.ndarray | None = None


@dataclass
class FrameAnalyticsResult:
    """Combined per-frame output produced by AnalyticsPipeline."""

    frame_info: FrameInfo
    detections: DetectionResult
    tracks: TrackingResult | None = None
    entry_exit: EntryExitResult | None = None
    occupancy: OccupancyResult | None = None
    queue: QueueResult | None = None
    single_zone: ZoneResult | None = None
    multi_zone: MultiZoneResult | None = None
    heatmap: HeatmapResult | None = None
    annotated_frame: np.ndarray | None = None
