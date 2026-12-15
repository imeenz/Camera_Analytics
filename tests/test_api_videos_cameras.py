"""API tests for health, video upload/samples, camera CRUD, webcam probe, and RTSP security."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import select

from src.api.config import APISettings
from src.api.main import create_app
from src.api.services.camera_service import CameraService
from src.config.settings import PathConfig
from src.database.models import Camera


def _make_mp4_bytes(tmp_path: Path, name: str = "clip.mp4", frames: int = 4) -> bytes:
    out = tmp_path / name
    writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), 15.0, (320, 180))
    assert writer.isOpened()
    for i in range(frames):
        writer.write(np.full((180, 320, 3), 40 + i * 20, dtype=np.uint8))
    writer.release()
    return out.read_bytes()


class _FakeSuccessRTSP:
    def __init__(self, config: Any) -> None:
        self.config = config
        self.opened = False

    def open(self) -> None:
        self.opened = True

    def get_metadata(self) -> Any:
        from src.core.schemas import VideoMetadata

        return VideoMetadata(
            source_type="rtsp",
            display_source="rtsp://***:***@192.168.1.50:554/stream1",
            width=1280,
            height=720,
            fps=25.0,
            is_live=True,
        )

    def read(self) -> object:
        return object()

    def release(self) -> None:
        self.opened = False


@pytest.fixture
def api_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_api.db"
    settings = APISettings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        uploads_dir=tmp_path / "uploads",
        videos_dir=PathConfig().videos_dir,
        outputs_dir=tmp_path / "outputs",
        max_upload_size_mb=1,
        max_concurrent_sessions=2,
        ws_broadcast_interval_sec=0.05,
    )
    cam_service = CameraService(
        webcam_probe_fn=lambda max_idx: [{"device_index": 0, "width": 640, "height": 480, "fps": 30.0}],
        rtsp_source_cls=_FakeSuccessRTSP,  # type: ignore[arg-type]
    )
    app = create_app(settings=settings, camera_service=cam_service)
    with TestClient(app) as client:
        yield client


def test_health_and_openapi_and_cors(api_client: TestClient) -> None:
    resp = api_client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database_connected"] is True
    assert "yolov8n.pt" in data["available_models"]

    openapi = api_client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/api/v1/videos/upload" in openapi.json()["paths"]


def test_sample_videos_and_upload_validation(api_client: TestClient, tmp_path: Path) -> None:
    samples_resp = api_client.get("/api/v1/videos/samples")
    assert samples_resp.status_code == 200
    samples = samples_resp.json()["samples"]
    assert len(samples) >= 2
    sample_names = {s["name"] for s in samples}
    assert {"store.mp4", "vid.mp4"}.issubset(sample_names)
    # Ensure local filesystem paths are never leaked
    assert "C:\\" not in samples_resp.text and "data/videos" not in samples_resp.text

    # Valid upload (even with path-traversal attempt in filename)
    mp4_bytes = _make_mp4_bytes(tmp_path)
    up_resp = api_client.post(
        "/api/v1/videos/upload",
        files={"file": ("../../evil_dir/store_clip.mp4", mp4_bytes, "video/mp4")},
    )
    assert up_resp.status_code == 201
    up_data = up_resp.json()
    assert up_data["width"] == 320
    assert up_data["height"] == 180
    assert up_data["frame_count"] == 4
    assert "/" not in up_data["id"]

    meta_resp = api_client.get(f"/api/v1/videos/{up_data['id']}")
    assert meta_resp.status_code == 200
    assert meta_resp.json()["id"] == up_data["id"]

    # Invalid extension rejected
    bad_ext = api_client.post(
        "/api/v1/videos/upload",
        files={"file": ("bad.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # Corrupt MP4 rejected
    corrupt = api_client.post(
        "/api/v1/videos/upload",
        files={"file": ("corrupt.mp4", b"not-a-valid-mp4", "video/mp4")},
    )
    assert corrupt.status_code == 400

    # Oversized upload (> 1 MB limit configured in fixture) rejected with 413
    oversized = b"0" * (1024 * 1024 + 128)
    too_big = api_client.post(
        "/api/v1/videos/upload",
        files={"file": ("huge.mp4", oversized, "video/mp4")},
    )
    assert too_big.status_code == 413


def test_camera_crud_rtsp_credential_protection_and_webcam_probe(api_client: TestClient) -> None:
    # Webcam discovery
    webcams = api_client.get("/api/v1/cameras/webcams")
    assert webcams.status_code == 200
    assert webcams.json()["total"] == 1
    assert webcams.json()["webcams"][0]["device_index"] == 0

    probe = api_client.post("/api/v1/cameras/webcams/probe?max_index=2")
    assert probe.status_code == 200
    assert probe.json()["total"] == 1

    # Invalid RTSP URL rejected
    bad_cam = api_client.post(
        "/api/v1/cameras",
        json={"name": "BadCam", "source_type": "rtsp", "rtsp_url": "http://192.168.1.10/live"},
    )
    assert bad_cam.status_code == 400

    # Register RTSP camera with embedded credentials -> credentials stripped & masked
    secret_pw = "MyUltraSecretPass987"
    create_resp = api_client.post(
        "/api/v1/cameras",
        json={
            "name": "Front Door",
            "location": "Entrance",
            "source_type": "rtsp",
            "rtsp_url": f"rtsp://admin:{secret_pw}@192.168.1.50:554/stream1",
            "transport": "tcp",
        },
    )
    assert create_resp.status_code == 201
    cam = create_resp.json()
    assert secret_pw not in create_resp.text
    assert "admin" not in create_resp.text
    assert cam["sanitized_source"] == "rtsp://***:***@192.168.1.50:554/stream1"
    assert cam["requires_credentials"] is True

    # Verify SQLite row does NOT store plaintext password or username
    with api_client.app.state.db_session_factory() as db:
        row = db.scalars(select(Camera).where(Camera.id == cam["id"])).first()
        assert row is not None
        assert secret_pw not in (row.rtsp_host_url or "")
        assert "admin" not in (row.rtsp_host_url or "")
        assert row.rtsp_host_url == "rtsp://192.168.1.50:554/stream1"

    # Connection test with transient credentials updates status to online
    test_resp = api_client.post(
        f"/api/v1/cameras/{cam['id']}/test",
        json={"username": "admin", "password": secret_pw},
    )
    assert test_resp.status_code == 200
    assert test_resp.json()["success"] is True
    assert test_resp.json()["connection_status"] == "online"
    assert secret_pw not in test_resp.text

    # Patch & delete
    patch_resp = api_client.patch(
        f"/api/v1/cameras/{cam['id']}",
        json={"location": "Main Lobby"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["location"] == "Main Lobby"

    del_resp = api_client.delete(f"/api/v1/cameras/{cam['id']}")
    assert del_resp.status_code == 200
    assert api_client.get(f"/api/v1/cameras/{cam['id']}").status_code == 404


def test_camera_stream_lease_status_route_and_retry(api_client: TestClient) -> None:
    from tests.test_camera_stream_service import _FakeCameraSource

    response = api_client.post(
        "/api/v1/cameras",
        json={"name": "Preview webcam", "source_type": "webcam", "device_index": 0},
    )
    assert response.status_code == 201
    camera_id = response.json()["id"]
    with api_client.app.state.db_session_factory() as db:
        camera = db.get(Camera, camera_id)
        assert camera is not None
        manager = api_client.app.state.camera_stream_manager
        first_lease, _ = manager.start_stream(camera, _FakeCameraSource)

    status_url = f"/api/v1/cameras/streams/{first_lease}/status"
    before_frame = api_client.get(status_url)
    assert before_frame.status_code == 200
    assert before_frame.json()["stream_id"] == first_lease
    assert before_frame.json()["status"] in {"connecting", "connected"}

    frame_iter = manager.iter_mjpeg(first_lease)
    assert b"Content-Type: image/jpeg" in next(frame_iter)
    stopped = api_client.delete(f"/api/v1/cameras/streams/{first_lease}")
    assert stopped.status_code == 200
    frame_iter.close()
    unknown = api_client.get(status_url)
    assert unknown.status_code == 404
    assert unknown.json()["error"] == "not_found"

    with api_client.app.state.db_session_factory() as db:
        camera = db.get(Camera, camera_id)
        assert camera is not None
        retry_lease, _ = manager.start_stream(camera, _FakeCameraSource)
    assert retry_lease != first_lease
    retried = api_client.get(f"/api/v1/cameras/streams/{retry_lease}/status")
    assert retried.status_code == 200
    assert retried.json()["stream_id"] == retry_lease
    api_client.delete(f"/api/v1/cameras/streams/{retry_lease}")
