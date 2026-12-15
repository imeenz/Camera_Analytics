"""Local webcam video source adapter and device discovery."""

from __future__ import annotations

import sys
import time
from typing import Any, Callable

import cv2

from ..config.settings import WebcamConfig
from ..core.schemas import FrameInfo, FramePacket, SourceType, VideoMetadata
from ..utils.logging_config import get_logger
from .base import SourceConnectionError, VideoSource

logger = get_logger(__name__)


def probe_webcams(
    max_index: int = 5,
    capture_factory: Callable[[int], Any] | None = None,
) -> list[dict[str, Any]]:
    """Probe local webcam indices 0..max_index and return available device descriptors."""
    available: list[dict[str, Any]] = []
    for index in range(max(0, max_index) + 1):
        cap = None
        try:
            cap = _open_capture(index, capture_factory)
            if cap is None or not cap.isOpened():
                continue
            ret, _ = cap.read()
            if not ret:
                continue
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 30.0
            available.append(
                {
                    "device_index": index,
                    "width": width,
                    "height": height,
                    "fps": fps,
                }
            )
        except Exception as exc:
            logger.debug("Webcam probe failed at index %d: %s", index, exc)
        finally:
            if cap is not None:
                cap.release()
    return available


class WebcamVideoSource(VideoSource):
    """Live local webcam capture using elapsed monotonic timestamps."""

    def __init__(
        self,
        config: WebcamConfig | None = None,
        capture_factory: Callable[[int], Any] | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__()
        self.config = config or WebcamConfig()
        self._capture_factory = capture_factory
        self._clock_fn = clock_fn
        self._cap: Any = None
        self._start_monotonic: float = 0.0
        self._metadata: VideoMetadata | None = None
        self._fps: float = 30.0

    @property
    def source_type(self) -> SourceType:
        return "webcam"

    def open(self) -> None:
        if self.is_opened():
            return

        idx = self.config.device_index
        if idx < 0:
            raise SourceConnectionError(f"Webcam device index must be >= 0, got {idx}.")

        cap = _open_capture(idx, self._capture_factory)
        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            msg = f"Failed to open webcam at device index {idx}."
            self._last_error = msg
            logger.warning("%s Backend=%s", msg, _selected_backend(capture_factory=self._capture_factory))
            raise SourceConnectionError(msg)

        backend = _capture_backend_name(cap)

        if self.config.width is not None:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(self.config.width))
        if self.config.height is not None:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self.config.height))
        if self.config.fps is not None:
            cap.set(cv2.CAP_PROP_FPS, float(self.config.fps))

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or (self.config.width or 640))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or (self.config.height or 480))
        reported_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._fps = reported_fps if reported_fps > 0.0 else (self.config.fps or 30.0)

        self._cap = cap
        self._frame_index = 0
        self._start_monotonic = self._clock_fn()
        self._last_error = None
        self._metadata = VideoMetadata(
            source_type="webcam",
            display_source=f"webcam:{idx}",
            width=width,
            height=height,
            fps=self._fps,
            frame_count=None,
            duration_sec=None,
            is_live=True,
        )
        logger.info(
            "Opened webcam index %d using %s (%dx%d @ %.1ffps)",
            idx,
            backend,
            width,
            height,
            self._fps,
        )

    def read(self) -> FramePacket | None:
        if not self.is_opened():
            raise SourceConnectionError("Webcam source is not opened.")

        ret, frame = self._cap.read()
        if not ret or frame is None:
            msg = f"Webcam index {self.config.device_index} failed to deliver a frame."
            self._last_error = msg
            logger.warning("%s Backend=%s", msg, _capture_backend_name(self._cap))
            raise SourceConnectionError(msg)

        self._frame_index += 1
        h, w = frame.shape[:2]
        if self._frame_index == 1:
            logger.info(
                "Received first frame from webcam index %d (%dx%d)",
                self.config.device_index,
                w,
                h,
            )
        elapsed = max(0.0, self._clock_fn() - self._start_monotonic)
        info = FrameInfo(
            frame_index=self._frame_index,
            timestamp_sec=elapsed,
            width=w,
            height=h,
            source_fps=self._fps,
        )
        return FramePacket(frame=frame, frame_info=info, source_type="webcam")

    def get_metadata(self) -> VideoMetadata:
        if self._metadata is None:
            raise SourceConnectionError("Webcam metadata unavailable before open().")
        return self._metadata

    def is_opened(self) -> bool:
        return self._cap is not None and bool(self._cap.isOpened())

    def release(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            finally:
                self._cap = None


def _open_capture(
    device_index: int,
    capture_factory: Callable[[int], Any] | None,
) -> Any:
    """Use the Windows backend exercised by local webcams when no factory is injected."""
    if capture_factory is not None:
        return capture_factory(device_index)
    if sys.platform == "win32":
        return cv2.VideoCapture(device_index, cv2.CAP_DSHOW)
    return cv2.VideoCapture(device_index)


def _selected_backend(*, capture_factory: Callable[[int], Any] | None) -> str:
    if capture_factory is not None:
        return "injected capture factory"
    return "CAP_DSHOW" if sys.platform == "win32" else "OpenCV default"


def _capture_backend_name(capture: Any) -> str:
    try:
        return str(capture.getBackendName())
    except (AttributeError, cv2.error):
        return "unknown backend"
