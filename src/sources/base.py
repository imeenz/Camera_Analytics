"""Abstract base interface and exceptions for unified video sources."""

from __future__ import annotations

from abc import ABC, abstractmethod
from types import TracebackType

from ..core.schemas import FramePacket, SourceType, VideoMetadata


class VideoSourceError(Exception):
    """Base exception for video acquisition errors."""


class SourceConnectionError(VideoSourceError):
    """Raised when a camera or stream cannot be opened or loses connection."""


class UnsupportedVideoError(VideoSourceError):
    """Raised when a video file format or extension is unsupported."""


class InvalidVideoError(VideoSourceError):
    """Raised when a video file is missing, unreadable, or corrupted."""


class VideoSource(ABC):
    """Common interface implemented by file, webcam, and RTSP video sources."""

    def __init__(self) -> None:
        self._frame_index: int = 0
        self._last_error: str | None = None

    @property
    @abstractmethod
    def source_type(self) -> SourceType:
        """Return the kind of source ('file', 'sample', 'webcam', 'rtsp')."""

    @property
    def frame_index(self) -> int:
        """Return 1-based count of frames read so far."""
        return self._frame_index

    @property
    def last_error(self) -> str | None:
        """Return the latest sanitized error message, if any."""
        return self._last_error

    @abstractmethod
    def open(self) -> None:
        """Open the underlying video capture resource."""

    @abstractmethod
    def read(self) -> FramePacket | None:
        """Read the next frame packet, or return None on EOF / graceful stop."""

    @abstractmethod
    def get_metadata(self) -> VideoMetadata:
        """Return metadata for the video source (credentials sanitized)."""

    @abstractmethod
    def is_opened(self) -> bool:
        """Return True if the video source is currently open and active."""

    @abstractmethod
    def release(self) -> None:
        """Release all capture and background-thread resources safely."""

    def __enter__(self) -> VideoSource:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.release()
