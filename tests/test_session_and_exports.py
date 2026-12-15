"""Integration tests for AnnotatedVideoWriter, SessionExporter, and ProcessingSessionManager."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import time

import cv2
import numpy as np
import pytest

from src.config.settings import AnalyticsConfig, DetectorConfig, ProcessingConfig, RTSPConfig
from src.core.pipeline import AnalyticsPipeline
from src.core.session_manager import ProcessingSessionManager
from src.core.video_writer import AnnotatedVideoWriter
from src.detection.person_detection import PersonDetector
from src.sources.file_source import FileVideoSource
from src.sources.rtsp_source import RTSPVideoSource
from tests.helpers import MockYOLOModel


def _write_test_mp4(path: Path, width: int = 640, height: int = 360, frames: int = 6, fps: float = 15.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened()
    for i in range(frames):
        img = np.full((height, width, 3), fill_value=20 + i * 10, dtype=np.uint8)
        writer.write(img)
    writer.release()
    return path


def test_annotated_video_writer_writes_readable_frames(tmp_path: Path) -> None:
    out_mp4 = tmp_path / "out.mp4"
    frame = np.full((360, 640, 3), 100, dtype=np.uint8)
    with AnnotatedVideoWriter(out_mp4, fps=15.0) as writer:
        for _ in range(4):
            writer.write(frame)
        assert writer.frames_written == 4
        assert writer.codec_used in {"avc1", "mp4v"}

    cap = cv2.VideoCapture(str(out_mp4))
    assert cap.isOpened()
    ok, read_frame = cap.read()
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    assert ok is True and read_frame is not None
    assert count == 4


def test_session_manager_file_lifecycle_and_exports(tmp_path: Path) -> None:
    video_path = _write_test_mp4(tmp_path / "input.mp4", frames=6, fps=15.0)
    outputs_root = tmp_path / "outputs"

    scripted = [
        [(260, 140, 320, 220, 0.90)],
        [(280, 140, 340, 220, 0.90)],
        [(305, 140, 365, 220, 0.90)],
        [(330, 140, 390, 220, 0.90)],
        [(340, 140, 400, 220, 0.90)],
        [],
    ]
    detector = PersonDetector(DetectorConfig(), model=MockYOLOModel(scripted))
    a_cfg = AnalyticsConfig(occupancy_smoothing_window=1)
    p_cfg = ProcessingConfig(frame_stride=1)

    manager = ProcessingSessionManager(outputs_root=outputs_root)
    src = FileVideoSource(video_path)
    session = manager.create_session(src, analytics_config=a_cfg, processing_config=p_cfg, session_id="sess_01")
    pipeline = AnalyticsPipeline(config=a_cfg, detector=detector, render_annotations=True)

    manager.run_session("sess_01", pipeline=pipeline)
    snap = session.snapshot()

    assert snap.status == "completed"
    assert snap.processed_frames == 6
    assert snap.total_frames == 6
    assert snap.progress_pct == 100.0
    assert not src.is_opened()
    assert snap.outputs is not None
    assert snap.outputs.annotated_video_path is not None and snap.outputs.annotated_video_path.exists()
    assert snap.outputs.heatmap_image_path is not None and snap.outputs.heatmap_image_path.exists()
    heatmap_image = cv2.imread(str(snap.outputs.heatmap_image_path))
    assert heatmap_image is not None and heatmap_image.size > 0
    assert snap.outputs.summary_json_path is not None and snap.outputs.summary_json_path.exists()
    assert snap.outputs.csv_paths["timeseries"].exists()
    assert snap.outputs.csv_paths["occupancy_history"].exists()

    summary = json.loads(snap.outputs.summary_json_path.read_text(encoding="utf-8"))
    assert summary["session_id"] == "sess_01"
    assert summary["status"] == "completed"
    assert summary["analytics"]["occupancy"]["peak"] == 1
    assert summary["analytics"]["entry_exit"]["entered_total"] == 1
    assert isinstance(summary["analytics"]["queue"]["average_queue_size"], (int, float))

    with snap.outputs.csv_paths["timeseries"].open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 7  # header + 6 frames

    # Running a second session creates a separate directory without overwriting sess_01
    src2 = FileVideoSource(video_path)
    s2 = manager.create_session(src2, analytics_config=a_cfg, processing_config=ProcessingConfig(frame_stride=2), session_id="sess_02")
    p2 = AnalyticsPipeline(config=a_cfg, detector=PersonDetector(DetectorConfig(), model=MockYOLOModel(scripted)), render_annotations=True)
    manager.run_session("sess_02", pipeline=p2)
    snap2 = s2.snapshot()
    assert snap2.processed_frames == 3  # 6 frames with stride=2 -> frames 1, 3, 5
    assert snap2.progress_pct == 100.0
    assert (outputs_root / "sess_01" / "summary.json").exists()
    assert (outputs_root / "sess_02" / "summary.json").exists()


def test_disabled_heatmap_is_not_exported(tmp_path: Path) -> None:
    video_path = _write_test_mp4(tmp_path / "no_heatmap.mp4", frames=2)
    config = AnalyticsConfig()
    processing = ProcessingConfig(save_annotated_video=False, save_heatmap=False, enable_heatmap=False)
    detector = PersonDetector(DetectorConfig(), model=MockYOLOModel([[(100, 100, 160, 220, 0.9)]]))
    pipeline = AnalyticsPipeline(config=config, detector=detector, enable_heatmap=False, render_annotations=False)
    manager = ProcessingSessionManager(outputs_root=tmp_path / "outputs")
    session = manager.create_session(
        FileVideoSource(video_path),
        analytics_config=config,
        processing_config=processing,
        session_id="heatmap_disabled",
    )

    manager.run_session("heatmap_disabled", pipeline=pipeline)

    outputs = session.snapshot().outputs
    assert outputs is not None
    assert outputs.heatmap_image_path is None
    assert not (outputs.session_dir / "heatmap.jpg").exists()


def test_live_rtsp_session_stop_exports_heatmap_without_fake_progress(tmp_path: Path) -> None:
    class _EndlessMockRTSPCap:
        def __init__(self) -> None:
            self.released = False

        def isOpened(self) -> bool:
            return not self.released

        def get(self, prop_id: int) -> float:
            if prop_id == cv2.CAP_PROP_FRAME_WIDTH:
                return 640.0
            if prop_id == cv2.CAP_PROP_FRAME_HEIGHT:
                return 480.0
            if prop_id == cv2.CAP_PROP_FPS:
                return 25.0
            return 0.0

        def read(self) -> tuple[bool, np.ndarray]:
            time.sleep(0.01)
            return True, np.zeros((480, 640, 3), dtype=np.uint8)

        def release(self) -> None:
            self.released = True

    rtsp_src = RTSPVideoSource(
        config=RTSPConfig(url="rtsp://operator:TopSecret99@10.1.1.20:554/cam1", queue_size=2),
        capture_factory=lambda u, t: _EndlessMockRTSPCap(),
        sleep_fn=lambda _: None,
    )
    a_cfg = AnalyticsConfig()
    detector = PersonDetector(DetectorConfig(), model=MockYOLOModel([[(100, 100, 160, 220, 0.9)]]))
    pipeline = AnalyticsPipeline(config=a_cfg, detector=detector, render_annotations=True)

    manager = ProcessingSessionManager(outputs_root=tmp_path / "outputs")
    session = manager.create_session(rtsp_src, analytics_config=a_cfg, processing_config=ProcessingConfig(), session_id="rtsp_live")
    manager.run_session("rtsp_live", background=True, pipeline=pipeline)

    # Wait briefly until at least 2 frames are processed, then cancel cleanly.
    deadline = time.monotonic() + 3.0
    while session.snapshot().processed_frames < 2 and time.monotonic() < deadline:
        time.sleep(0.02)

    mid_snap = session.snapshot()
    assert mid_snap.total_frames is None
    assert mid_snap.progress_pct is None  # Live streams never invent progress %

    manager.stop_session("rtsp_live")
    assert session.wait(timeout=3.0) is True

    end_snap = session.snapshot()
    assert end_snap.status == "stopped"
    assert end_snap.progress_pct is None
    assert not rtsp_src.is_opened()
    assert end_snap.outputs is not None and end_snap.outputs.summary_json_path is not None
    assert end_snap.outputs.heatmap_image_path is not None and end_snap.outputs.heatmap_image_path.exists()
    stopped_heatmap = cv2.imread(str(end_snap.outputs.heatmap_image_path))
    assert stopped_heatmap is not None and stopped_heatmap.size > 0
    summary_text = end_snap.outputs.summary_json_path.read_text(encoding="utf-8")
    assert "TopSecret99" not in summary_text
    assert "operator" not in summary_text
    assert "rtsp://***:***@10.1.1.20:554/cam1" in summary_text
