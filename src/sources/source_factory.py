"""Factory for creating unified VideoSource instances."""

from __future__ import annotations

from pathlib import Path

from ..config.settings import RTSPConfig, WebcamConfig
from ..core.schemas import SourceType
from .base import VideoSource
from .file_source import FileVideoSource
from .rtsp_source import RTSPVideoSource
from .webcam_source import WebcamVideoSource


def create_video_source(
    source_type: SourceType,
    source: str | int | Path,
    webcam_config: WebcamConfig | None = None,
    rtsp_config: RTSPConfig | None = None,
) -> VideoSource:
    """Instantiate the appropriate VideoSource adapter for the requested source type."""
    if source_type in {"file", "sample"}:
        if not isinstance(source, (str, Path)):
            raise TypeError(f"Expected file path for source_type='{source_type}', got {type(source).__name__}")
        return FileVideoSource(video_path=source, source_type=source_type)

    if source_type == "webcam":
        if webcam_config is not None:
            return WebcamVideoSource(config=webcam_config)
        device_index = int(source)
        return WebcamVideoSource(config=WebcamConfig(device_index=device_index))

    if source_type == "rtsp":
        if rtsp_config is not None:
            return RTSPVideoSource(config=rtsp_config)
        return RTSPVideoSource(config=RTSPConfig(url=str(source)))

    raise ValueError(f"Unsupported video source type: {source_type!r}")
