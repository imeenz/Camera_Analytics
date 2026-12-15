"""Centralized, CWD-independent configuration dataclasses for Camera Analytics."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# Resolve repository root regardless of current working directory.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

DEFAULT_MODEL: str = "yolov8n.pt"
AVAILABLE_MODELS: tuple[str, ...] = ("yolov8n.pt", "yolov8s.pt")
DEFAULT_PROCESSING_SIZE: tuple[int, int] = (640, 360)
SUPPORTED_VIDEO_EXTENSIONS: tuple[str, ...] = (".mp4", ".avi")


def resolve_project_path(path: str | Path) -> Path:
    """Resolve a path relative to PROJECT_ROOT unless already absolute."""
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return (PROJECT_ROOT / candidate).resolve()


@dataclass(frozen=True)
class PathConfig:
    """Filesystem paths anchored at PROJECT_ROOT."""

    project_root: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    videos_dir: Path = PROJECT_ROOT / "data" / "videos"
    uploads_dir: Path = PROJECT_ROOT / "data" / "uploads"
    analytics_dir: Path = PROJECT_ROOT / "data" / "analytics"
    outputs_dir: Path = PROJECT_ROOT / "data" / "outputs"
    default_video: Path = PROJECT_ROOT / "data" / "videos" / "store.mp4"

    def model_path(self, model_name: str = DEFAULT_MODEL) -> Path:
        """Resolve a model weights filename or path relative to project root."""
        return resolve_project_path(model_name)

    def ensure_analytics_dir(self) -> Path:
        """Ensure analytics output directory exists and return it."""
        self.analytics_dir.mkdir(parents=True, exist_ok=True)
        return self.analytics_dir

    def ensure_uploads_dir(self) -> Path:
        """Ensure uploaded-video directory exists and return it."""
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        return self.uploads_dir

    def session_output_dir(self, session_id: str) -> Path:
        """Return and create a unique output directory for a processing session."""
        target = self.outputs_dir / session_id
        target.mkdir(parents=True, exist_ok=True)
        return target


@dataclass(frozen=True)
class DetectorConfig:
    """Configuration for YOLO person detection."""

    model_name: str = DEFAULT_MODEL
    conf_threshold: float = 0.25
    classes: tuple[int, ...] = (0,)
    device: str | None = None
    imgsz: int | None = None


@dataclass(frozen=True)
class TrackerConfig:
    """Configuration for ByteTrack people tracking."""

    tracker_type: str = "bytetrack"
    track_high_thresh: float = 0.25
    track_low_thresh: float = 0.10
    new_track_thresh: float = 0.25
    track_buffer: int = 30
    match_thresh: float = 0.80
    fuse_score: bool = True


@dataclass(frozen=True)
class LineConfig:
    """Configuration for a directional counting line."""

    name: str = "main_entrance"
    x1: float = 320.0
    y1: float = 0.0
    x2: float = 320.0
    y2: float = 360.0
    normalized: bool = False
    hysteresis_px: float = 8.0
    check_segment_bounds: bool = False
    history_ttl_frames: int = 300
    max_history: int = 2000


@dataclass(frozen=True)
class ZoneConfig:
    """Configuration for a rectangular or polygonal analytics zone."""

    name: str
    zone_type: Literal["rect", "polygon"] = "rect"
    points: tuple[tuple[float, float], ...] = ((220.0, 120.0), (500.0, 320.0))
    normalized: bool = False
    point_mode: Literal["center", "foot"] = "center"

    def __post_init__(self) -> None:
        if self.zone_type == "rect" and len(self.points) != 2:
            raise ValueError(f"Rectangular zone '{self.name}' requires exactly 2 points, got {len(self.points)}.")
        if self.zone_type == "polygon" and len(self.points) < 3:
            raise ValueError(f"Polygon zone '{self.name}' requires at least 3 points, got {len(self.points)}.")


@dataclass(frozen=True)
class QueueConfig:
    """Configuration for queue detection and wait-time estimation."""

    zone: ZoneConfig = field(
        default_factory=lambda: ZoneConfig(
            name="Checkout Queue",
            zone_type="rect",
            points=((220.0, 120.0), (500.0, 320.0)),
            normalized=False,
        )
    )
    grace_period_sec: float = 1.5
    min_wait_sec: float = 0.0
    max_completed_waits: int = 1000


@dataclass(frozen=True)
class HeatmapConfig:
    """Configuration for spatial heatmap accumulation and rendering."""

    radius: int = 15
    blur_kernel_size: int = 31
    blur_sigma: float = 0.0
    alpha: float = 0.55
    decay: float = 1.0
    min_intensity_threshold: float = 1e-4
    point_mode: Literal["center", "foot"] = "center"


@dataclass(frozen=True)
class WebcamConfig:
    """Configuration for local webcam video capture."""

    device_index: int = 0
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    max_probe_index: int = 5


@dataclass(frozen=True)
class RTSPConfig:
    """Configuration for RTSP IP camera ingestion."""

    url: str
    transport: Literal["tcp", "udp"] = "tcp"
    queue_size: int = 2
    reconnect_attempts: int = 3
    reconnect_delay_sec: float = 1.0
    read_timeout_sec: float = 5.0


@dataclass(frozen=True)
class ProcessingConfig:
    """Execution options for a video-processing session."""

    frame_stride: int = 1
    max_frames: int | None = None
    save_annotated_video: bool = True
    save_heatmap: bool = True
    render_annotations: bool = False
    save_json_summary: bool = True
    save_csv_exports: bool = True
    preferred_video_codecs: tuple[str, ...] = ("avc1", "mp4v")
    enable_tracking: bool = True
    enable_entry_exit: bool = True
    enable_occupancy: bool = True
    enable_queue: bool = True
    enable_single_zone: bool = True
    enable_multi_zone: bool = True
    enable_heatmap: bool = True

    def __post_init__(self) -> None:
        if self.frame_stride < 1:
            raise ValueError("frame_stride must be >= 1.")
        if self.max_frames is not None and self.max_frames < 1:
            raise ValueError("max_frames must be >= 1 when specified.")


@dataclass(frozen=True)
class AnalyticsConfig:
    """Top-level configuration bundle for the CV pipeline."""

    processing_size: tuple[int, int] = DEFAULT_PROCESSING_SIZE
    paths: PathConfig = field(default_factory=PathConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    counting_line: LineConfig = field(default_factory=LineConfig)
    occupancy_smoothing_window: int = 3
    queue: QueueConfig = field(default_factory=QueueConfig)
    single_zone: ZoneConfig = field(
        default_factory=lambda: ZoneConfig(
            name="Checkout Zone",
            zone_type="rect",
            points=((220.0, 120.0), (500.0, 320.0)),
            normalized=False,
        )
    )
    multi_zones: tuple[ZoneConfig, ...] = field(
        default_factory=lambda: (
            ZoneConfig(name="entrance", zone_type="rect", points=((0.0, 0.0), (200.0 / 640.0, 1.0)), normalized=True),
            ZoneConfig(
                name="shopping",
                zone_type="rect",
                points=((200.0 / 640.0, 0.0), (450.0 / 640.0, 1.0)),
                normalized=True,
            ),
            ZoneConfig(name="checkout", zone_type="rect", points=((450.0 / 640.0, 0.0), (1.0, 1.0)), normalized=True),
        )
    )
    heatmap: HeatmapConfig = field(default_factory=HeatmapConfig)
