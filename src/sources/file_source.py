"""Uploaded and sample video-file source adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import cv2

from ..config.settings import PathConfig, SUPPORTED_VIDEO_EXTENSIONS, resolve_project_path
from ..core.schemas import FrameInfo, FramePacket, SourceType, VideoMetadata
from ..utils.logging_config import get_logger
from .base import InvalidVideoError, UnsupportedVideoError, VideoSource

logger = get_logger(__name__)


def discover_sample_videos(videos_dir: str | Path | None = None) -> list[Path]:
    """Return sorted list of supported sample video files in data/videos/."""
    directory = PathConfig().videos_dir if videos_dir is None else resolve_project_path(videos_dir)
    if not directory.exists() or not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS
    )


def validate_video_file(video_path: str | Path) -> Path:
    """Validate existence, file type, non-empty size, and supported extension."""
    resolved = resolve_project_path(video_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Video file not found: {resolved}")
    if not resolved.is_file():
        raise InvalidVideoError(f"Video path is not a file: {resolved}")
    if resolved.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        raise UnsupportedVideoError(
            f"Unsupported video extension '{resolved.suffix}'. Supported: {SUPPORTED_VIDEO_EXTENSIONS}"
        )
    if resolved.stat().st_size <= 0:
        raise InvalidVideoError(f"Video file is empty (0 bytes): {resolved}")
    return resolved


def inspect_video_file(
    video_path: str | Path,
    capture_factory: Callable[[str], Any] = cv2.VideoCapture,
) -> VideoMetadata:
    """Extract resolution, FPS, frame count, and duration without loading video into memory."""
    source = FileVideoSource(video_path=video_path, capture_factory=capture_factory)
    try:
        source.open()
        return source.get_metadata()
    finally:
        source.release()


class FileVideoSource(VideoSource):
    """Sequential reader for uploaded and sample video files (.mp4, .avi)."""

    def __init__(
        self,
        video_path: str | Path,
        source_type: SourceType | None = None,
        capture_factory: Callable[[str], Any] = cv2.VideoCapture,
    ) -> None:
        super().__init__()
        self._raw_path = video_path
        self._resolved_path: Path | None = None
        self._explicit_source_type = source_type
        self._capture_factory = capture_factory
        self._cap: Any = None
        self._metadata: VideoMetadata | None = None
        self._fps: float = 30.0

    @property
    def path(self) -> Path:
        if self._resolved_path is None:
            self._resolved_path = resolve_project_path(self._raw_path)
        return self._resolved_path

    @property
    def source_type(self) -> SourceType:
        if self._explicit_source_type is not None:
            return self._explicit_source_type
        samples_dir = PathConfig().videos_dir.resolve()
        if self.path.parent.resolve() == samples_dir:
            return "sample"
        return "file"

    def open(self) -> None:
        if self.is_opened():
            return
        validated = validate_video_file(self._raw_path)
        self._resolved_path = validated

        cap = self._capture_factory(str(validated))
        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            raise InvalidVideoError(f"OpenCV failed to open video file: {validated}")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps = raw_fps if raw_fps > 0.0 else 30.0
        raw_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame_count = raw_frames if raw_frames > 0 else None

        if width <= 0 or height <= 0:
            cap.release()
            raise InvalidVideoError(f"Video file has invalid dimensions ({width}x{height}): {validated}")

        duration_sec = (frame_count / fps) if (frame_count is not None and fps > 0.0) else None
        self._cap = cap
        self._fps = fps
        self._frame_index = 0
        self._last_error = None
        self._metadata = VideoMetadata(
            source_type=self.source_type,
            display_source=validated.name,
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            duration_sec=duration_sec,
            is_live=False,
        )
        logger.info(
            "Opened %s video '%s' (%dx%d @ %.2ffps, frames=%s)",
            self.source_type,
            validated.name,
            width,
            height,
            fps,
            frame_count,
        )

    def read(self) -> FramePacket | None:
        if not self.is_opened():
            raise InvalidVideoError("Cannot read from closed FileVideoSource. Call open() first.")

        ret, frame = self._cap.read()
        if not ret or frame is None:
            return None

        self._frame_index += 1
        h, w = frame.shape[:2]
        timestamp_sec = self._frame_index / self._fps
        info = FrameInfo(
            frame_index=self._frame_index,
            timestamp_sec=timestamp_sec,
            width=w,
            height=h,
            source_fps=self._fps,
        )
        return FramePacket(frame=frame, frame_info=info, source_type=self.source_type)

    def get_metadata(self) -> VideoMetadata:
        if self._metadata is None:
            raise InvalidVideoError("Metadata unavailable before open() is called.")
        return self._metadata

    def is_opened(self) -> bool:
        return self._cap is not None and bool(self._cap.isOpened())

    def release(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            finally:
                self._cap = None
