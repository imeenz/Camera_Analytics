"""Threaded, bounded-queue RTSP IP camera video source adapter."""

from __future__ import annotations

from collections import deque
import os
import threading
import time
from typing import Any, Callable, Literal
from urllib.parse import urlsplit

import cv2
import numpy as np

from ..config.settings import RTSPConfig
from ..core.schemas import FrameInfo, FramePacket, SourceType, VideoMetadata
from ..utils.logging_config import get_logger
from ..utils.security import sanitize_error_message, sanitize_rtsp_url
from .base import SourceConnectionError, VideoSource

logger = get_logger(__name__)

_FFMPEG_ENV_LOCK = threading.Lock()

ConnectionStatus = Literal[
    "disconnected",
    "connecting",
    "connected",
    "reconnecting",
    "stopped",
    "error",
]


def _default_rtsp_capture_factory(url: str, transport: str) -> Any:
    options = f"rtsp_transport;{transport}"
    with _FFMPEG_ENV_LOCK:
        previous = os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS")
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = options
        try:
            return cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        finally:
            if previous is None:
                os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
            else:
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = previous


class RTSPVideoSource(VideoSource):
    """RTSP stream adapter using a dedicated reader thread and drop-oldest bounded queue."""

    def __init__(
        self,
        config: RTSPConfig,
        capture_factory: Callable[[str, str], Any] = _default_rtsp_capture_factory,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__()
        self._validate_url(config.url)
        self.config = config
        self._safe_url = sanitize_rtsp_url(config.url)
        self._capture_factory = capture_factory
        self._clock_fn = clock_fn
        self._sleep_fn = sleep_fn

        self._queue: deque[np.ndarray] = deque(maxlen=max(1, config.queue_size))
        self._cond = threading.Condition()
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._cap: Any = None

        self._status: ConnectionStatus = "disconnected"
        self._dropped_frames: int = 0
        self._reconnect_count: int = 0
        self._start_monotonic: float = 0.0
        self._metadata: VideoMetadata | None = None
        self._fps: float = 25.0

    @staticmethod
    def _validate_url(url: str) -> None:
        if not url or not url.strip():
            raise ValueError("RTSP URL must not be empty.")
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"rtsp", "rtsps"} or not parsed.hostname:
            safe = sanitize_rtsp_url(url)
            raise ValueError(f"Invalid RTSP URL: {safe}")

    @property
    def source_type(self) -> SourceType:
        return "rtsp"

    @property
    def safe_url(self) -> str:
        """Return RTSP URL with credentials masked."""
        return self._safe_url

    @property
    def connection_status(self) -> ConnectionStatus:
        with self._cond:
            return self._status

    @property
    def dropped_frames(self) -> int:
        with self._cond:
            return self._dropped_frames

    @property
    def reconnect_count(self) -> int:
        with self._cond:
            return self._reconnect_count

    def _set_status(self, status: ConnectionStatus, error: str | None = None) -> None:
        with self._cond:
            self._status = status
            if error is not None:
                self._last_error = sanitize_error_message(error, [self.config.url])
            self._cond.notify_all()

    def _open_capture_with_retries(self, initial: bool) -> Any:
        max_attempts = 1 + max(0, self.config.reconnect_attempts)
        for attempt in range(1, max_attempts + 1):
            if self._stop_event.is_set():
                return None
            self._set_status("connecting" if (initial and attempt == 1) else "reconnecting")
            if attempt > 1 or not initial:
                with self._cond:
                    self._reconnect_count += 1
            try:
                cap = self._capture_factory(self.config.url, self.config.transport)
                if cap is not None and cap.isOpened():
                    return cap
                if cap is not None:
                    cap.release()
            except Exception as exc:
                safe_msg = sanitize_error_message(str(exc), [self.config.url])
                logger.warning("RTSP open error (%s) attempt %d/%d: %s", self._safe_url, attempt, max_attempts, safe_msg)

            if attempt < max_attempts and not self._stop_event.is_set():
                self._sleep_fn(max(0.0, self.config.reconnect_delay_sec))
        return None

    def _reader_loop(self) -> None:
        cap = self._open_capture_with_retries(initial=True)
        if cap is None:
            if not self._stop_event.is_set():
                self._set_status("error", f"Failed to connect to RTSP stream {self._safe_url}")
            self._ready_event.set()
            return

        self._cap = cap
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 360)
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._fps = raw_fps if raw_fps > 0.0 else 25.0
        self._start_monotonic = self._clock_fn()
        self._metadata = VideoMetadata(
            source_type="rtsp",
            display_source=self._safe_url,
            width=width,
            height=height,
            fps=self._fps,
            frame_count=None,
            duration_sec=None,
            is_live=True,
        )
        self._set_status("connected")
        self._ready_event.set()
        logger.info("Connected to RTSP stream %s (%dx%d @ %.1ffps)", self._safe_url, width, height, self._fps)

        try:
            while not self._stop_event.is_set():
                ret, frame = self._cap.read()
                if not ret or frame is None:
                    if self._stop_event.is_set():
                        break
                    logger.warning("RTSP stream %s dropped; attempting reconnect.", self._safe_url)
                    self._cap.release()
                    self._cap = None
                    cap = self._open_capture_with_retries(initial=False)
                    if cap is None:
                        if not self._stop_event.is_set():
                            self._set_status("error", f"Lost connection to RTSP stream {self._safe_url}")
                        break
                    self._cap = cap
                    self._set_status("connected")
                    continue

                with self._cond:
                    if len(self._queue) == self._queue.maxlen:
                        self._dropped_frames += 1
                    self._queue.append(frame)
                    self._cond.notify_all()
        finally:
            if self._cap is not None:
                try:
                    self._cap.release()
                finally:
                    self._cap = None
            with self._cond:
                if self._status not in {"error"}:
                    self._status = "stopped" if self._stop_event.is_set() else "disconnected"
                self._cond.notify_all()

    def open(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._ready_event.clear()
        with self._cond:
            self._queue.clear()
            self._dropped_frames = 0
            self._reconnect_count = 0
            self._last_error = None
            self._status = "connecting"

        self._frame_index = 0
        self._thread = threading.Thread(
            target=self._reader_loop,
            name=f"rtsp-reader-{id(self)}",
            daemon=True,
        )
        self._thread.start()

        if not self._ready_event.wait(timeout=max(0.5, self.config.read_timeout_sec)):
            self.release()
            msg = f"Timed out connecting to RTSP stream {self._safe_url}"
            self._last_error = msg
            raise SourceConnectionError(msg)

        if self.connection_status == "error":
            err = self._last_error or f"Failed to connect to RTSP stream {self._safe_url}"
            self.release()
            raise SourceConnectionError(err)

    def read(self) -> FramePacket | None:
        deadline = self._clock_fn() + max(0.05, self.config.read_timeout_sec)
        with self._cond:
            while not self._queue:
                if self._stop_event.is_set() or self._status == "stopped":
                    return None
                if self._status == "error":
                    raise SourceConnectionError(self._last_error or f"RTSP error on {self._safe_url}")
                remaining = deadline - self._clock_fn()
                if remaining <= 0:
                    msg = f"Timed out waiting for frame from RTSP stream {self._safe_url}"
                    self._last_error = msg
                    raise SourceConnectionError(msg)
                self._cond.wait(timeout=remaining)

            frame = self._queue.popleft()

        self._frame_index += 1
        h, w = frame.shape[:2]
        elapsed = max(0.0, self._clock_fn() - self._start_monotonic)
        info = FrameInfo(
            frame_index=self._frame_index,
            timestamp_sec=elapsed,
            width=w,
            height=h,
            source_fps=self._fps,
        )
        return FramePacket(frame=frame, frame_info=info, source_type="rtsp")

    def get_metadata(self) -> VideoMetadata:
        if self._metadata is None:
            raise SourceConnectionError(f"RTSP metadata unavailable before open() on {self._safe_url}")
        return self._metadata

    def is_opened(self) -> bool:
        return (
            not self._stop_event.is_set()
            and self._thread is not None
            and self._thread.is_alive()
            and self.connection_status in {"connected", "reconnecting", "connecting"}
        )

    def release(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._queue.clear()
            self._cond.notify_all()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        if self._cap is not None:
            try:
                self._cap.release()
            finally:
                self._cap = None
