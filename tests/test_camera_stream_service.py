from __future__ import annotations

import time

import numpy as np

from src.api.services.camera_stream_service import CameraStreamManager
from src.core.schemas import FrameInfo, FramePacket, VideoMetadata
from src.database.models import Camera
from src.sources.base import SourceConnectionError, VideoSource


class _FakeCameraSource(VideoSource):
    def __init__(self) -> None:
        super().__init__()
        self.opened = False
        self.releases = 0
        self.frame = np.full((48, 64, 3), (20, 140, 220), dtype=np.uint8)

    @property
    def source_type(self) -> str:
        return "webcam"

    def open(self) -> None:
        self.opened = True

    def read(self) -> FramePacket:
        self._frame_index += 1
        time.sleep(0.005)
        return FramePacket(
            frame=self.frame,
            frame_info=FrameInfo(self._frame_index, self._frame_index / 30, 64, 48),
            source_type="webcam",
        )

    def get_metadata(self) -> VideoMetadata:
        return VideoMetadata("webcam", "webcam:0", 64, 48, 30, is_live=True)

    def is_opened(self) -> bool:
        return self.opened

    def release(self) -> None:
        self.opened = False
        self.releases += 1


class _FailingCameraSource(_FakeCameraSource):
    def read(self) -> FramePacket:
        raise SourceConnectionError("Device 0 did not deliver frames.")


def test_camera_stream_leases_share_one_mjpeg_capture() -> None:
    source = _FakeCameraSource()
    camera = Camera(id="cam-test", name="Test", source_type="webcam", sanitized_source="webcam:0")
    manager = CameraStreamManager(max_fps=30)
    try:
        first, _ = manager.start_stream(camera, lambda: source)
        second, _ = manager.start_stream(camera, lambda: _FakeCameraSource())

        stream_iter = manager.iter_mjpeg(first)
        chunk = next(stream_iter)
        assert b"Content-Type: image/jpeg" in chunk
        assert b"\xff\xd8" in chunk
        deadline = time.monotonic() + 1
        status = manager.get_status(first)
        while status and status.get("status") != "connected" and time.monotonic() < deadline:
            time.sleep(0.01)
            status = manager.get_status(first)
        assert status and status["status"] == "connected"
        assert source.releases == 0

        manager.release_stream(second)
        assert source.releases == 0
        stream_iter.close()
        assert source.releases == 1
    finally:
        manager.shutdown()


def test_failed_mjpeg_delivery_keeps_lease_status_available_until_stop() -> None:
    camera = Camera(id="cam-failure", name="Unavailable", source_type="webcam", sanitized_source="webcam:0")
    manager = CameraStreamManager(max_fps=30)
    stream_id, _ = manager.start_stream(camera, _FailingCameraSource)
    try:
        deadline = time.monotonic() + 3
        state = manager.get_status(stream_id)
        while state and state.get("status") != "error" and time.monotonic() < deadline:
            time.sleep(0.01)
            state = manager.get_status(stream_id)
        assert state is not None and state["status"] == "error"

        stream_iter = manager.iter_mjpeg(stream_id)
        try:
            next(stream_iter)
            raise AssertionError("A failed camera must not emit a frame.")
        except StopIteration:
            pass

        assert manager.get_status(stream_id) is not None
        manager.release_stream(stream_id)
        assert manager.get_status(stream_id) is None
    finally:
        manager.shutdown()
