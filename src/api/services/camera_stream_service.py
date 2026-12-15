"""Shared, bounded MJPEG delivery for live camera previews."""

from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
import uuid
from collections.abc import Callable, Iterator

import cv2
import numpy as np

from ...core.schemas import FrameAnalyticsResult, VideoMetadata
from ...database.models import Camera
from ...sources.base import SourceConnectionError, VideoSource
from ...utils.security import sanitize_error_message
from ...utils.logging_config import get_logger
from ..schemas.cameras import CameraConnectionCredentials

SourceFactory = Callable[[], VideoSource]
logger = get_logger(__name__)


class CameraStreamUnavailable(RuntimeError):
    """Raised when a camera cannot provide its first preview frame."""


@dataclass
class _CameraFrameHub:
    camera_id: str
    source_type: str
    source_factory: SourceFactory | None = None
    secret_values: tuple[str, ...] = ()
    condition: threading.Condition = field(default_factory=threading.Condition)
    stop_event: threading.Event = field(default_factory=threading.Event)
    worker: threading.Thread | None = None
    source: VideoSource | None = None
    leases: set[str] = field(default_factory=set)
    analytics_active: bool = False
    mode: str = "preview"
    status: str = "connecting"
    jpeg: bytes | None = None
    sequence: int = 0
    metadata: VideoMetadata | None = None
    error_message: str | None = None
    occupancy: int | None = None
    entries: int | None = None
    exits: int | None = None
    queue_size: int | None = None
    processing_fps: float | None = None
    started_at: float = field(default_factory=time.monotonic)


class CameraStreamManager:
    """Own one capture loop per camera and fan its latest JPEG out to viewers."""

    def __init__(self, *, max_fps: float = 15.0, max_viewers_per_camera: int = 8) -> None:
        self.max_fps = max(1.0, max_fps)
        self.max_viewers_per_camera = max(1, max_viewers_per_camera)
        self._lock = threading.RLock()
        self._states: dict[str, _CameraFrameHub] = {}
        self._leases: dict[str, str] = {}
        self._shutting_down = False

    def start_stream(
        self,
        camera: Camera,
        source_factory: SourceFactory,
        *,
        secret_values: tuple[str, ...] = (),
    ) -> tuple[str, dict[str, object]]:
        """Create a viewer lease; camera credentials stay in the backend factory closure."""
        with self._lock:
            if self._shutting_down:
                raise CameraStreamUnavailable("The camera stream service is shutting down.")
            state = self._states.get(camera.id)
            if state is None:
                state = _CameraFrameHub(camera_id=camera.id, source_type=camera.source_type)
                self._states[camera.id] = state
            elif len(state.leases) >= self.max_viewers_per_camera:
                raise CameraStreamUnavailable("This camera already has the maximum number of preview viewers.")

            # Keep the source factory from the first viewer. All viewers share that
            # single connection, including while analytics temporarily owns capture.
            if state.source_factory is None:
                state.source_factory = source_factory
                state.secret_values = secret_values

            stream_id = uuid.uuid4().hex
            state.leases.add(stream_id)
            self._leases[stream_id] = camera.id
            if not state.analytics_active and (state.worker is None or not state.worker.is_alive()):
                self._start_preview_locked(state)
        status = self._status_payload(stream_id)
        if status is None:  # The new lease must remain registered under this ID.
            raise RuntimeError("A newly created camera stream lease was not registered.")
        return stream_id, status

    def begin_analysis(self, camera_id: str, source_type: str) -> None:
        """Yield preview capture to the analytics source before it opens the camera."""
        worker: threading.Thread | None = None
        with self._lock:
            state = self._states.get(camera_id)
            if state is None:
                state = _CameraFrameHub(camera_id=camera_id, source_type=source_type)
                self._states[camera_id] = state
            if state.analytics_active:
                raise CameraStreamUnavailable("Analysis is already active for this camera.")
            state.analytics_active = True
            state.mode = "analytics"
            state.status = "analyzing"
            state.jpeg = None
            state.error_message = None
            worker = state.worker
            if worker is not None and worker.is_alive():
                state.stop_event.set()
                with state.condition:
                    state.condition.notify_all()

        if worker is not None and worker.is_alive():
            worker.join(timeout=8.0)
            if worker.is_alive():
                self.end_analysis(camera_id)
                raise CameraStreamUnavailable("The preview capture did not stop in time to start analysis.")

    def publish_analytics_frame(
        self,
        camera_id: str,
        result: FrameAnalyticsResult,
        *,
        processing_fps: float,
    ) -> None:
        """Publish an existing annotated analytics frame without running inference again."""
        with self._lock:
            state = self._states.get(camera_id)
            if state is None or not state.analytics_active or not state.leases:
                return
        frame = result.annotated_frame
        if frame is None:
            return
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            return
        with state.condition:
            if not state.analytics_active:
                return
            state.jpeg = encoded.tobytes()
            state.sequence += 1
            state.status = "analyzing"
            state.processing_fps = round(max(0.0, processing_fps), 2)
            state.occupancy = result.occupancy.occupancy if result.occupancy else None
            state.entries = result.entry_exit.entered_total if result.entry_exit else None
            state.exits = result.entry_exit.exited_total if result.entry_exit else None
            state.queue_size = result.queue.queue_size if result.queue else None
            state.condition.notify_all()

    def end_analysis(self, camera_id: str) -> None:
        """Resume one preview capture if viewers remain after analysis releases its source."""
        with self._lock:
            state = self._states.get(camera_id)
            if state is None:
                return
            state.analytics_active = False
            state.mode = "preview"
            state.jpeg = None
            state.occupancy = state.entries = state.exits = state.queue_size = None
            state.processing_fps = None
            if state.leases and state.source_factory is not None and not self._shutting_down:
                self._start_preview_locked(state)
            elif not state.leases:
                self._states.pop(camera_id, None)

    def release_stream(self, stream_id: str) -> None:
        """Release a viewer lease and stop capture when the last preview viewer leaves."""
        worker: threading.Thread | None = None
        state: _CameraFrameHub | None = None
        with self._lock:
            camera_id = self._leases.pop(stream_id, None)
            if camera_id is None:
                return
            state = self._states.get(camera_id)
            if state is None:
                return
            state.leases.discard(stream_id)
            if state.leases or state.analytics_active:
                return
            state.stop_event.set()
            with state.condition:
                state.condition.notify_all()
            worker = state.worker

        if worker is not None and worker.is_alive():
            worker.join(timeout=8.0)
        with self._lock:
            if self._states.get(camera_id) is state and not state.leases and not state.analytics_active:
                self._states.pop(camera_id, None)

    def release_camera(self, camera_id: str) -> None:
        """Close preview leases for a deleted camera while preserving active analytics."""
        with self._lock:
            state = self._states.get(camera_id)
            if state is None:
                return
            leases = list(state.leases)
        for lease in leases:
            self.release_stream(lease)

    def get_status(self, stream_id: str) -> dict[str, object] | None:
        """Return status only while this exact viewer lease is registered."""
        return self._status_payload(stream_id)

    def has_active_stream(self, camera_id: str) -> bool:
        with self._lock:
            state = self._states.get(camera_id)
            return bool(state and state.leases)

    def iter_mjpeg(self, stream_id: str) -> Iterator[bytes]:
        sequence = 0
        try:
            while True:
                item = self._next_frame(stream_id, sequence, timeout=15.0)
                if item is None:
                    # A quiet interval is not a disconnected stream. This is
                    # common before an analytics source publishes its first
                    # annotated frame, and while a camera reconnects.
                    state = self.get_status(stream_id)
                    if state is None or state.get("status") in {"stopped", "error", "disconnected"}:
                        return
                    continue
                sequence, jpeg = item
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    + jpeg
                    + b"\r\n"
                )
        finally:
            # A failed camera source must remain queryable so status polling can
            # report its real error. Healthy viewer disconnects still release
            # their lease; explicit stop/retry releases failed leases as well.
            state = self.get_status(stream_id)
            if state is not None and state.get("status") not in {"error", "disconnected"}:
                self.release_stream(stream_id)

    def shutdown(self) -> None:
        """Stop every preview capture loop during FastAPI shutdown."""
        with self._lock:
            self._shutting_down = True
            states = list(self._states.values())
            self._leases.clear()
            self._states.clear()
            for state in states:
                state.stop_event.set()
                with state.condition:
                    state.condition.notify_all()
        for state in states:
            if state.worker is not None and state.worker.is_alive():
                state.worker.join(timeout=8.0)

    def _start_preview_locked(self, state: _CameraFrameHub) -> None:
        if state.source_factory is None or self._shutting_down:
            return
        state.stop_event = threading.Event()
        state.mode = "preview"
        state.status = "connecting"
        state.error_message = None
        state.jpeg = None
        state.started_at = time.monotonic()
        state.worker = threading.Thread(
            target=self._preview_loop,
            args=(state,),
            name=f"camera-preview-{state.camera_id[:8]}",
            daemon=True,
        )
        state.worker.start()

    def _preview_loop(self, state: _CameraFrameHub) -> None:
        interval = 1.0 / self.max_fps
        for attempt in range(3):
            if state.stop_event.is_set():
                break
            source: VideoSource | None = None
            first_frame_logged = False
            first_jpeg_logged = False
            jpeg_failure_logged = False
            try:
                with state.condition:
                    state.status = "connecting" if attempt == 0 else "reconnecting"
                    state.condition.notify_all()
                source = state.source_factory() if state.source_factory else None
                if source is None:
                    raise SourceConnectionError("Camera preview source is unavailable.")
                source.open()
                with state.condition:
                    state.source = source
                    state.metadata = source.get_metadata()
                    state.status = "connecting"
                    state.error_message = None
                    state.condition.notify_all()
                logger.info(
                    "Camera preview source opened camera_id=%s source_type=%s attempt=%d size=%dx%d",
                    state.camera_id,
                    state.source_type,
                    attempt + 1,
                    state.metadata.width,
                    state.metadata.height,
                )
                last_encoded = 0.0
                while not state.stop_event.is_set():
                    packet = source.read()
                    if packet is None:
                        raise SourceConnectionError("Camera stopped delivering frames.")
                    if not first_frame_logged:
                        height, width = packet.frame.shape[:2]
                        logger.info(
                            "Camera preview received first frame camera_id=%s size=%dx%d",
                            state.camera_id,
                            width,
                            height,
                        )
                        first_frame_logged = True
                    now = time.monotonic()
                    if now - last_encoded < interval:
                        continue
                    ok, encoded = cv2.imencode(".jpg", packet.frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                    if not ok:
                        if not jpeg_failure_logged:
                            logger.warning("Camera preview JPEG encoding failed camera_id=%s", state.camera_id)
                            jpeg_failure_logged = True
                        continue
                    with state.condition:
                        if state.stop_event.is_set() or state.analytics_active:
                            break
                        state.jpeg = encoded.tobytes()
                        state.sequence += 1
                        if not first_jpeg_logged:
                            logger.info(
                                "Camera preview published first JPEG camera_id=%s sequence=%d bytes=%d",
                                state.camera_id,
                                state.sequence,
                                len(state.jpeg),
                            )
                            first_jpeg_logged = True
                        state.status = "connected"
                        state.error_message = None
                        state.condition.notify_all()
                    last_encoded = now
                break
            except Exception as exc:
                if state.stop_event.is_set():
                    break
                safe_error = sanitize_error_message(str(exc), list(state.secret_values))
                logger.warning(
                    "Camera preview worker failed camera_id=%s attempt=%d/3 error=%s",
                    state.camera_id,
                    attempt + 1,
                    safe_error,
                )
                with state.condition:
                    state.error_message = safe_error
                    state.status = "reconnecting" if attempt < 2 else "error"
                    state.condition.notify_all()
                if attempt < 2 and state.stop_event.wait(0.5 * (attempt + 1)):
                    break
            finally:
                if source is not None:
                    try:
                        source.release()
                    except Exception:
                        pass
                with state.condition:
                    state.source = None

        with state.condition:
            if state.analytics_active:
                state.mode = "analytics"
                state.status = "analyzing"
            elif state.stop_event.is_set():
                state.status = "stopped"
            elif state.status != "error":
                state.status = "disconnected"
            state.condition.notify_all()

    def _next_frame(self, stream_id: str, sequence: int, timeout: float) -> tuple[int, bytes] | None:
        with self._lock:
            camera_id = self._leases.get(stream_id)
            state = self._states.get(camera_id) if camera_id else None
        if state is None:
            return None
        deadline = time.monotonic() + timeout
        with state.condition:
            while stream_id in self._leases and (state.jpeg is None or state.sequence <= sequence) and state.status not in {"error", "stopped", "disconnected"}:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                state.condition.wait(timeout=remaining)
            if stream_id not in self._leases or state.status in {"error", "stopped", "disconnected"}:
                return None
            if state.jpeg is None:
                return None
            return state.sequence, state.jpeg

    def _status_payload(self, stream_id: str) -> dict[str, object] | None:
        with self._lock:
            camera_id = self._leases.get(stream_id)
            state = self._states.get(camera_id) if camera_id else None
        if state is None:
            return None
        with state.condition:
            if (
                state.mode == "preview"
                and state.jpeg is None
                and state.status in {"connecting", "reconnecting"}
                and time.monotonic() - state.started_at > 12.0
            ):
                state.status = "error"
                state.error_message = "The camera did not deliver a video frame within 12 seconds. Check that it is available and not in use by another application."
                state.condition.notify_all()
            metadata = state.metadata
            return {
                "stream_id": stream_id,
                "camera_id": state.camera_id,
                "status": state.status,
                "mode": state.mode,
                "width": metadata.width if metadata else None,
                "height": metadata.height if metadata else None,
                "fps": metadata.fps if metadata else None,
                "error_message": state.error_message,
                "occupancy": state.occupancy,
                "entries": state.entries,
                "exits": state.exits,
                "queue_size": state.queue_size,
                "processing_fps": state.processing_fps,
            }
