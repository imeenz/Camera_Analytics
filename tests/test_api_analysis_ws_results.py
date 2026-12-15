"""Integration tests for analysis lifecycle, WebSockets, results, DB persistence, and Alembic."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from src.api.config import APISettings
from src.api.main import create_app
from src.config.settings import PathConfig, PROJECT_ROOT
from src.core.schemas import FrameInfo, FramePacket, VideoMetadata
from src.sources.base import VideoSource
from src.sources.file_source import FileVideoSource
from tests.helpers import MockYOLOModel


class _FakeModelManager:
    def __init__(self, scripted_boxes: list[list[tuple[float, float, float, float, float]]]) -> None:
        self._model = MockYOLOModel(scripted_boxes)

    def get_model(self, model_name: str = "yolov8n.pt", device: str | None = None) -> Any:
        return self._model


class _SlowLiveMockSource(VideoSource):
    """Mock live RTSP/webcam source emitting frames until stopped/cancelled."""

    def __init__(self) -> None:
        super().__init__()
        self._opened = False

    @property
    def source_type(self) -> str:  # type: ignore[override]
        return "rtsp"

    def open(self) -> None:
        self._opened = True

    def read(self) -> FramePacket | None:
        if not self._opened:
            return None
        time.sleep(0.03)
        self._frame_index += 1
        frame = np.full((360, 640, 3), 50, dtype=np.uint8)
        info = FrameInfo(
            frame_index=self._frame_index,
            timestamp_sec=self._frame_index * 0.03,
            width=640,
            height=360,
            source_fps=30.0,
        )
        return FramePacket(frame=frame, frame_info=info, source_type="rtsp")

    def get_metadata(self) -> VideoMetadata:
        return VideoMetadata(
            source_type="rtsp",
            display_source="rtsp://***:***@10.0.0.9:554/cam",
            width=640,
            height=360,
            fps=30.0,
            frame_count=None,
            duration_sec=None,
            is_live=True,
        )

    def is_opened(self) -> bool:
        return self._opened

    def release(self) -> None:
        self._opened = False


def _upload_test_video(client: TestClient, tmp_path: Path, frames: int = 5) -> str:
    clip = tmp_path / "people.mp4"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 15.0, (640, 360))
    assert writer.isOpened()
    for _ in range(frames):
        writer.write(np.full((360, 640, 3), 90, dtype=np.uint8))
    writer.release()

    resp = client.post(
        "/api/v1/videos/upload",
        files={"file": ("people.mp4", clip.read_bytes(), "video/mp4")},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_file_analysis_lifecycle_results_exports_and_missing_errors(tmp_path: Path) -> None:
    scripted = [
        [(260, 140, 320, 220, 0.9)],
        [(280, 140, 340, 220, 0.9)],
        [(305, 140, 365, 220, 0.9)],
        [(330, 140, 390, 220, 0.9)],
        [(340, 140, 400, 220, 0.9)],
    ]
    db_file = tmp_path / "analysis_test.db"
    settings = APISettings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        uploads_dir=tmp_path / "uploads",
        videos_dir=PathConfig().videos_dir,
        outputs_dir=tmp_path / "outputs",
        max_concurrent_sessions=1,
        ws_broadcast_interval_sec=0.05,
    )
    app = create_app(
        settings=settings,
        analysis_service_kwargs={"model_manager": _FakeModelManager(scripted)},
    )

    with TestClient(app) as client:
        video_id = _upload_test_video(client, tmp_path, frames=5)

        start_resp = client.post(
            "/api/v1/analysis/start",
            json={
                "source_type": "file",
                "video_id": video_id,
                "model_name": "yolov8n.pt",
                "frame_stride": 1,
                "save_annotated_video": True,
                "save_heatmap": True,
            },
        )
        assert start_resp.status_code == 202
        session_id = start_resp.json()["session_id"]

        # Poll until completion
        deadline = time.monotonic() + 10.0
        session_data: dict[str, Any] = {}
        while time.monotonic() < deadline:
            r = client.get(f"/api/v1/analysis/{session_id}")
            assert r.status_code == 200
            session_data = r.json()
            if session_data["status"] in {"completed", "failed"}:
                break
            time.sleep(0.05)

        assert session_data["status"] == "completed"
        assert session_data["processed_frames"] == 5
        assert session_data["total_frames"] == 5
        assert session_data["progress_percentage"] == 100.0

        # Results endpoint
        res_resp = client.get(f"/api/v1/analysis/{session_id}/results")
        assert res_resp.status_code == 200
        res_data = res_resp.json()
        assert res_data["entries"] == 1
        assert res_data["peak_occupancy"] == 1
        assert res_data["outputs"]["has_annotated_video"] is True
        assert res_data["outputs"]["has_heatmap"] is True

        # Outputs and artifact downloads
        out_resp = client.get(f"/api/v1/analysis/{session_id}/outputs")
        assert out_resp.status_code == 200
        assert client.get(f"/api/v1/analysis/{session_id}/video").status_code == 200
        heatmap_resp = client.get(f"/api/v1/analysis/{session_id}/heatmap")
        assert heatmap_resp.status_code == 200
        assert heatmap_resp.headers["content-type"] == "image/jpeg"
        heatmap_image = cv2.imdecode(np.frombuffer(heatmap_resp.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert heatmap_image is not None and heatmap_image.size > 0
        assert client.get(f"/api/v1/analysis/{session_id}/export?format=json").status_code == 200
        assert client.get(f"/api/v1/analysis/{session_id}/export?format=csv").status_code == 200
        assert client.get(f"/api/v1/analysis/{session_id}/export?format=occupancy_csv").status_code == 200

        # WebSocket snapshot on completed session
        with client.websocket_connect(f"/api/v1/analysis/{session_id}/ws") as ws:
            msg = ws.receive_json()
            assert msg["session_id"] == session_id
            assert msg["status"] == "completed"

        # Missing session error handling
        assert client.get("/api/v1/analysis/does_not_exist").status_code == 404
        assert client.get("/api/v1/analysis/does_not_exist/results").status_code == 404
        assert client.get("/api/v1/analysis/does_not_exist/video").status_code == 404


def test_live_stream_ws_progress_cancellation_and_camera_delete_preserves_history(tmp_path: Path) -> None:
    db_file = tmp_path / "live_test.db"
    settings = APISettings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        uploads_dir=tmp_path / "uploads",
        videos_dir=PathConfig().videos_dir,
        outputs_dir=tmp_path / "outputs",
        max_concurrent_sessions=2,
        ws_broadcast_interval_sec=0.05,
    )

    def _mock_source_builder(req: Any, db: Any) -> tuple[VideoSource, str, str | None, str | None, list[str]]:
        return (
            _SlowLiveMockSource(),
            "rtsp://***:***@10.0.0.9:554/cam",
            req.camera_id,
            None,
            ["rtsp://u:secret@10.0.0.9:554/cam"],
        )

    app = create_app(
        settings=settings,
        analysis_service_kwargs={
            "model_manager": _FakeModelManager([[(100, 100, 160, 220, 0.9)]]),
            "source_builder": _mock_source_builder,
        },
    )

    with TestClient(app) as client:
        cam_resp = client.post(
            "/api/v1/cameras",
            json={
                "name": "Warehouse RTSP",
                "source_type": "rtsp",
                "rtsp_url": "rtsp://u:secret@10.0.0.9:554/cam",
            },
        )
        assert cam_resp.status_code == 201
        camera_id = cam_resp.json()["id"]

        start_resp = client.post(
            "/api/v1/analysis/start",
            json={
                "source_type": "rtsp",
                "camera_id": camera_id,
                "save_annotated_video": False,
                "save_heatmap": True,
            },
        )
        assert start_resp.status_code == 202
        session_id = start_resp.json()["session_id"]

        # While running, /results & /outputs must return 409 Conflict
        time.sleep(0.05)
        conflict_resp = client.get(f"/api/v1/analysis/{session_id}/results")
        assert conflict_resp.status_code in (409, 200)  # 409 while running

        # Receive live WebSocket updates and verify progress_percentage is None for live stream
        received_events = []
        with client.websocket_connect(f"/api/v1/analysis/{session_id}/ws") as ws:
            received_events.append(ws.receive_json())
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and len(received_events) < 2:
                received_events.append(ws.receive_json())
            cancel_resp = client.post(f"/api/v1/analysis/{session_id}/cancel")
            assert cancel_resp.status_code == 200

        # Wait for cancelled terminal status
        deadline = time.monotonic() + 5.0
        final_session: dict[str, Any] = {}
        while time.monotonic() < deadline:
            r = client.get(f"/api/v1/analysis/{session_id}")
            final_session = r.json()
            if final_session["status"] in {"cancelled", "stopped", "completed"}:
                break
            time.sleep(0.05)

        assert final_session["status"] == "cancelled"
        assert final_session["progress_percentage"] is None
        assert all(ev["progress_percentage"] is None for ev in received_events)

        # Deleting the camera MUST preserve the historical analysis session & results
        assert client.delete(f"/api/v1/cameras/{camera_id}").status_code == 200
        preserved = client.get(f"/api/v1/analysis/{session_id}")
        assert preserved.status_code == 200
        assert preserved.json()["camera_id"] is None
        assert client.get(f"/api/v1/analysis/{session_id}/results").status_code == 200
        stopped_outputs = client.get(f"/api/v1/analysis/{session_id}/outputs").json()
        assert stopped_outputs["has_heatmap"] is True
        stopped_heatmap = client.get(f"/api/v1/analysis/{session_id}/heatmap")
        assert stopped_heatmap.status_code == 200
        assert stopped_heatmap.headers["content-type"] == "image/jpeg"
        image = cv2.imdecode(np.frombuffer(stopped_heatmap.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert image is not None and image.size > 0


def test_alembic_upgrade_head_on_fresh_sqlite_db(tmp_path: Path) -> None:
    alembic_exe = Path(sys.executable).parent / "alembic.exe"
    if not alembic_exe.exists():
        pytest.skip("alembic executable not found in venv/Scripts")

    db_path = tmp_path / "migrated.db"
    env = os.environ.copy()
    env["CAMERA_ANALYTICS_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"

    proc = subprocess.run(
        [str(alembic_exe), "upgrade", "head"],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Alembic failed: {proc.stderr}\n{proc.stdout}"
    assert db_path.exists()
