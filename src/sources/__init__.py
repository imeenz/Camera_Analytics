"""Unified video source adapters (uploaded/sample files, webcam, RTSP)."""

from .base import (
    InvalidVideoError,
    SourceConnectionError,
    UnsupportedVideoError,
    VideoSource,
    VideoSourceError,
)
from .file_source import FileVideoSource, discover_sample_videos, inspect_video_file, validate_video_file
from .rtsp_source import RTSPVideoSource
from .source_factory import create_video_source
from .webcam_source import WebcamVideoSource, probe_webcams

__all__ = [
    "FileVideoSource",
    "InvalidVideoError",
    "RTSPVideoSource",
    "SourceConnectionError",
    "UnsupportedVideoError",
    "VideoSource",
    "VideoSourceError",
    "WebcamVideoSource",
    "create_video_source",
    "discover_sample_videos",
    "inspect_video_file",
    "probe_webcams",
    "validate_video_file",
]
