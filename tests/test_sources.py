"""Unit tests for file, sample, webcam, and RTSP video sources."""

from __future__ import annotations

import logging
from pathlib import Path
import time

import cv2
import numpy as np
import pytest

from src.config.settings import RTSPConfig, WebcamConfig
from src.sources.base import (
    InvalidVideoError,
    SourceConnectionError,
    UnsupportedVideoError,
)
from src.sources.file_source import (
    FileVideoSource,
    discover_sample_videos,
    inspect_video_file,
)
from src.sources.rtsp_source import RTSPVideoSource
from src.sources.source_factory import create_video_source
from src.sources import webcam_source
from src.sources.webcam_source import WebcamVideoSource, probe_webcams
from src.utils.security import sanitize_rtsp_url


def _create_temp_video(path: Path, codec: str = "MJPG", num_frames: int = 6, fps: float = 15.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, (320, 180))
    assert writer.isOpened()
    for i in range(num_frames):
        frame = np.full((180, 320, 3), fill_value=(i * 30) % 255, dtype=np.uint8)
        writer.write(frame)
    writer.release()
    return path


class _MockCapture:
    """Mock cv2.VideoCapture for webcam and RTSP tests."""

    def __init__(
        self,
        *,
        opened: bool = True,
        width: int = 640,
        height: int = 480,
        fps: float = 30.0,
        frames: list[tuple[bool, np.ndarray | None]] | None = None,
        delay_per_read: float = 0.0,
    ) -> None:
        self._opened = opened
        self.width = width
        self.height = height
        self.fps = fps
        self.frames = list(frames) if frames is not None else []
        self.delay_per_read = delay_per_read
        self.released = False
        self.set_calls: list[tuple[int, float]] = []
        self._idx = 0

    def isOpened(self) -> bool:
        return self._opened and not self.released

    def set(self, prop_id: int, value: float) -> bool:
        self.set_calls.append((prop_id, value))
        if prop_id == cv2.CAP_PROP_FRAME_WIDTH:
            self.width = int(value)
        elif prop_id == cv2.CAP_PROP_FRAME_HEIGHT:
            self.height = int(value)
        elif prop_id == cv2.CAP_PROP_FPS:
            self.fps = float(value)
        return True

    def get(self, prop_id: int) -> float:
        if prop_id == cv2.CAP_PROP_FRAME_WIDTH:
            return float(self.width)
        if prop_id == cv2.CAP_PROP_FRAME_HEIGHT:
            return float(self.height)
        if prop_id == cv2.CAP_PROP_FPS:
            return float(self.fps)
        return 0.0

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self.delay_per_read > 0:
            time.sleep(self.delay_per_read)
        if self._idx < len(self.frames):
            item = self.frames[self._idx]
            self._idx += 1
            return item
        return (False, None)

    def release(self) -> None:
        self.released = True


def test_discover_sample_videos_includes_store_and_vid() -> None:
    samples = discover_sample_videos()
    names = [p.name for p in samples]
    assert "store.mp4" in names
    assert "vid.mp4" in names


def test_file_source_reads_avi_and_mp4_sequentially_with_metadata(tmp_path: Path) -> None:
    avi_path = _create_temp_video(tmp_path / "sample.avi", codec="MJPG", num_frames=5, fps=20.0)
    meta = inspect_video_file(avi_path)
    assert meta.source_type == "file"
    assert meta.width == 320
    assert meta.height == 180
    assert meta.fps == pytest.approx(20.0, rel=1e-2)
    assert meta.frame_count == 5
    assert meta.duration_sec == pytest.approx(0.25, rel=1e-2)
    assert meta.is_live is False

    with FileVideoSource(avi_path) as src:
        packets = []
        while (pkt := src.read()) is not None:
            packets.append(pkt)
        assert len(packets) == 5
        assert [p.frame_info.frame_index for p in packets] == [1, 2, 3, 4, 5]
        assert packets[0].frame_info.timestamp_sec == pytest.approx(1 / 20.0)
        assert packets[-1].frame_info.timestamp_sec == pytest.approx(5 / 20.0)
    assert not src.is_opened()


def test_file_source_invalid_and_unsupported_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        FileVideoSource(tmp_path / "missing.mp4").open()

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("not a video", encoding="utf-8")
    with pytest.raises(UnsupportedVideoError):
        FileVideoSource(txt_file).open()

    empty_mp4 = tmp_path / "empty.mp4"
    empty_mp4.write_bytes(b"")
    with pytest.raises(InvalidVideoError):
        FileVideoSource(empty_mp4).open()

    corrupt_mp4 = tmp_path / "corrupt.mp4"
    corrupt_mp4.write_bytes(b"not-real-mp4-data")
    with pytest.raises(InvalidVideoError):
        FileVideoSource(corrupt_mp4).open()


def test_webcam_source_and_probe_with_mocked_devices() -> None:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    created_caps: dict[int, _MockCapture] = {}

    def fake_probe_factory(idx: int) -> _MockCapture:
        cap = _MockCapture(opened=(idx == 0), width=640, height=480, fps=30.0, frames=[(True, frame)])
        created_caps[idx] = cap
        return cap

    devices = probe_webcams(max_index=2, capture_factory=fake_probe_factory)
    assert len(devices) == 1
    assert devices[0]["device_index"] == 0
    assert all(cap.released for cap in created_caps.values())

    # Test WebcamVideoSource monotonic timestamps and release
    ticks = iter([100.0, 100.1, 100.25])
    mock_cam = _MockCapture(opened=True, frames=[(True, frame), (True, frame)])
    src = WebcamVideoSource(
        config=WebcamConfig(device_index=0, width=800, height=600, fps=24.0),
        capture_factory=lambda idx: mock_cam,
        clock_fn=lambda: next(ticks),
    )
    src.open()
    meta = src.get_metadata()
    assert meta.is_live is True
    assert meta.frame_count is None
    assert meta.duration_sec is None
    p1 = src.read()
    p2 = src.read()
    assert p1 is not None and p2 is not None
    assert p1.frame_info.timestamp_sec == pytest.approx(0.1)
    assert p2.frame_info.timestamp_sec == pytest.approx(0.25)
    src.release()
    assert mock_cam.released is True

    # Unavailable webcam fails cleanly
    with pytest.raises(SourceConnectionError):
        WebcamVideoSource(
            config=WebcamConfig(device_index=3),
            capture_factory=lambda idx: _MockCapture(opened=False),
        ).open()


def test_webcam_default_capture_uses_directshow_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    capture = _MockCapture(frames=[(True, frame)])
    calls: list[tuple[object, ...]] = []

    def fake_video_capture(*args: object) -> _MockCapture:
        calls.append(args)
        return capture

    monkeypatch.setattr(webcam_source.sys, "platform", "win32")
    monkeypatch.setattr(webcam_source.cv2, "VideoCapture", fake_video_capture)
    source = WebcamVideoSource(config=WebcamConfig(device_index=0))
    source.open()
    try:
        assert source.read() is not None
        assert calls == [(0, cv2.CAP_DSHOW)]
    finally:
        source.release()


def test_rtsp_credential_sanitization_never_leaks_secrets(caplog: pytest.LogCaptureFixture) -> None:
    secret_url = "rtsp://admin:SuperSecretPass123@192.168.1.50:554/stream1"
    masked = sanitize_rtsp_url(secret_url)
    assert "SuperSecretPass123" not in masked
    assert "admin" not in masked
    assert masked == "rtsp://***:***@192.168.1.50:554/stream1"

    with caplog.at_level(logging.WARNING):
        src = RTSPVideoSource(
            config=RTSPConfig(
                url=secret_url,
                reconnect_attempts=1,
                reconnect_delay_sec=0.0,
                read_timeout_sec=1.0,
            ),
            capture_factory=lambda url, transport: _MockCapture(opened=False),
            sleep_fn=lambda _: None,
        )
        with pytest.raises(SourceConnectionError) as exc_info:
            src.open()

    assert "SuperSecretPass123" not in str(exc_info.value)
    assert "SuperSecretPass123" not in (src.last_error or "")
    assert "SuperSecretPass123" not in caplog.text


def test_rtsp_bounded_queue_drops_old_frames_and_reconnects() -> None:
    frames_batch_1 = [(True, np.full((180, 320, 3), i, dtype=np.uint8)) for i in range(6)]
    frames_batch_2 = [(True, np.full((180, 320, 3), 99, dtype=np.uint8))] * 5
    calls: list[tuple[str, str]] = []

    def fake_rtsp_factory(url: str, transport: str) -> _MockCapture:
        calls.append((url, transport))
        if len(calls) == 1:
            return _MockCapture(opened=True, width=320, height=180, fps=25.0, frames=frames_batch_1)
        return _MockCapture(opened=True, width=320, height=180, fps=25.0, frames=frames_batch_2, delay_per_read=0.01)

    src = RTSPVideoSource(
        config=RTSPConfig(
            url="rtsp://user:pw@10.0.0.5:554/live",
            transport="tcp",
            queue_size=2,
            reconnect_attempts=2,
            reconnect_delay_sec=0.0,
            read_timeout_sec=2.0,
        ),
        capture_factory=fake_rtsp_factory,
        sleep_fn=lambda _: None,
    )
    src.open()
    # Allow background reader thread to push frames through batch 1 & reconnect to batch 2.
    time.sleep(0.15)
    pkt = src.read()
    assert pkt is not None
    assert src.get_metadata().display_source == "rtsp://***:***@10.0.0.5:554/live"
    assert src.dropped_frames > 0
    assert src.reconnect_count >= 1
    assert calls[0][1] == "tcp"
    src.release()
    assert not src.is_opened()


def test_source_factory_creates_expected_adapters(tmp_path: Path) -> None:
    vid = _create_temp_video(tmp_path / "f.mp4", codec="mp4v", num_frames=2)
    assert isinstance(create_video_source("file", vid), FileVideoSource)
    assert isinstance(create_video_source("webcam", 0), WebcamVideoSource)
    assert isinstance(create_video_source("rtsp", "rtsp://127.0.0.1/stream"), RTSPVideoSource)
