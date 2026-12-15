"""Business logic for camera CRUD, webcam discovery, and connection testing."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.orm import Session

from ...config.settings import RTSPConfig, WebcamConfig
from ...database.models import Camera
from ...database.repositories import CameraRepository
from ...sources.base import SourceConnectionError, VideoSource
from ...sources.rtsp_source import RTSPVideoSource
from ...sources.webcam_source import WebcamVideoSource, probe_webcams
from ...utils.security import (
    inject_rtsp_credentials,
    sanitize_error_message,
    sanitize_rtsp_url,
    strip_rtsp_credentials,
)
from ..exceptions import NotFoundError, ValidationAppError
from ..schemas.cameras import (
    CameraConnectionCredentials,
    CameraCreateRequest,
    CameraListResponse,
    CameraResponse,
    CameraTestResponse,
    CameraUpdateRequest,
    WebcamDeviceResponse,
    WebcamListResponse,
)


class CameraService:
    """Manages persistent cameras without storing plaintext RTSP credentials."""

    def __init__(
        self,
        webcam_probe_fn: Callable[[int], list[dict[str, Any]]] = probe_webcams,
        webcam_source_cls: type[WebcamVideoSource] = WebcamVideoSource,
        rtsp_source_cls: type[RTSPVideoSource] = RTSPVideoSource,
    ) -> None:
        self._webcam_probe_fn = webcam_probe_fn
        self._webcam_source_cls = webcam_source_cls
        self._rtsp_source_cls = rtsp_source_cls

    @staticmethod
    def _to_response(camera: Camera) -> CameraResponse:
        return CameraResponse(
            id=camera.id,
            name=camera.name,
            description=camera.description,
            location=camera.location,
            source_type=camera.source_type,  # type: ignore[arg-type]
            sanitized_source=camera.sanitized_source,
            device_index=camera.device_index,
            transport=camera.transport,
            connection_status=camera.connection_status,
            requires_credentials=bool((camera.config_json or {}).get("requires_credentials", False)),
            enabled_analytics=dict(camera.enabled_analytics or {}),
            config_json={
                k: v
                for k, v in (camera.config_json or {}).items()
                if k != "requires_credentials"
            },
            created_at=camera.created_at,
            updated_at=camera.updated_at,
        )

    def create_camera(self, db: Session, req: CameraCreateRequest) -> CameraResponse:
        config_json = dict(req.config_json)
        rtsp_host_url: str | None = None
        device_index: int | None = None

        if req.source_type == "rtsp":
            assert req.rtsp_url is not None
            try:
                RTSPVideoSource._validate_url(req.rtsp_url)
            except ValueError as exc:
                raise ValidationAppError(str(exc)) from exc
            rtsp_host_url, had_creds = strip_rtsp_credentials(req.rtsp_url)
            sanitized_source = sanitize_rtsp_url(req.rtsp_url)
            config_json["requires_credentials"] = had_creds
        else:
            device_index = 0 if req.device_index is None else req.device_index
            sanitized_source = f"webcam:{device_index}"

        camera = CameraRepository(db).create(
            name=req.name,
            description=req.description,
            location=req.location,
            source_type=req.source_type,
            sanitized_source=sanitized_source,
            rtsp_host_url=rtsp_host_url,
            device_index=device_index,
            transport=req.transport,
            connection_status="unknown",
            enabled_analytics=req.enabled_analytics.model_dump(),
            config_json=config_json,
        )
        return self._to_response(camera)

    def list_cameras(self, db: Session) -> CameraListResponse:
        cameras = CameraRepository(db).list_all()
        return CameraListResponse(
            cameras=[self._to_response(c) for c in cameras],
            total=len(cameras),
        )

    def get_camera(self, db: Session, camera_id: str) -> CameraResponse:
        camera = CameraRepository(db).get(camera_id)
        if camera is None:
            raise NotFoundError(f"Camera '{camera_id}' not found.")
        return self._to_response(camera)

    def get_camera_model(self, db: Session, camera_id: str) -> Camera:
        camera = CameraRepository(db).get(camera_id)
        if camera is None:
            raise NotFoundError(f"Camera '{camera_id}' not found.")
        return camera

    def set_connection_status(self, db: Session, camera_id: str, connection_status: str) -> None:
        """Persist a status observed by a live stream without altering camera config."""
        repo = CameraRepository(db)
        camera = repo.get(camera_id)
        if camera is not None and camera.connection_status != connection_status:
            repo.update(camera, connection_status=connection_status)

    def update_camera(self, db: Session, camera_id: str, req: CameraUpdateRequest) -> CameraResponse:
        repo = CameraRepository(db)
        camera = repo.get(camera_id)
        if camera is None:
            raise NotFoundError(f"Camera '{camera_id}' not found.")

        updates: dict[str, Any] = {}
        if req.name is not None:
            updates["name"] = req.name
        if req.description is not None:
            updates["description"] = req.description
        if req.location is not None:
            updates["location"] = req.location
        if req.transport is not None:
            updates["transport"] = req.transport
        if req.enabled_analytics is not None:
            updates["enabled_analytics"] = req.enabled_analytics.model_dump()

        merged_cfg = dict(camera.config_json or {})
        if req.config_json is not None:
            merged_cfg.update(req.config_json)
            updates["config_json"] = merged_cfg

        if req.rtsp_url is not None:
            if camera.source_type != "rtsp":
                raise ValidationAppError("Cannot set rtsp_url on a webcam camera.")
            try:
                RTSPVideoSource._validate_url(req.rtsp_url)
            except ValueError as exc:
                raise ValidationAppError(str(exc)) from exc
            host_url, had_creds = strip_rtsp_credentials(req.rtsp_url)
            updates["rtsp_host_url"] = host_url
            updates["sanitized_source"] = sanitize_rtsp_url(req.rtsp_url)
            merged_cfg["requires_credentials"] = had_creds
            updates["config_json"] = merged_cfg

        if req.device_index is not None:
            if camera.source_type != "webcam":
                raise ValidationAppError("Cannot set device_index on an RTSP camera.")
            updates["device_index"] = req.device_index
            updates["sanitized_source"] = f"webcam:{req.device_index}"

        updated = repo.update(camera, **updates)
        return self._to_response(updated)

    def delete_camera(self, db: Session, camera_id: str) -> None:
        repo = CameraRepository(db)
        camera = repo.get(camera_id)
        if camera is None:
            raise NotFoundError(f"Camera '{camera_id}' not found.")
        repo.delete(camera)

    def build_runtime_rtsp_url(
        self,
        camera: Camera,
        creds: CameraConnectionCredentials | None = None,
    ) -> str:
        """Construct an in-memory RTSP URL from sanitized stored host + transient credentials."""
        if creds and creds.rtsp_url_override:
            try:
                RTSPVideoSource._validate_url(creds.rtsp_url_override)
            except ValueError as exc:
                raise ValidationAppError(str(exc)) from exc
            return creds.rtsp_url_override
        base = camera.rtsp_host_url or camera.sanitized_source
        if creds and (creds.username or creds.password):
            return inject_rtsp_credentials(base, creds.username, creds.password)
        return base

    def create_video_source(
        self,
        camera: Camera,
        creds: CameraConnectionCredentials | None = None,
    ) -> VideoSource:
        """Build a transient source adapter for a registered camera."""
        if camera.source_type == "webcam":
            index = 0 if camera.device_index is None else camera.device_index
            return self._webcam_source_cls(WebcamConfig(device_index=index))
        runtime_url = self.build_runtime_rtsp_url(camera, creds)
        return self._rtsp_source_cls(
            RTSPConfig(
                url=runtime_url,
                transport=camera.transport,  # type: ignore[arg-type]
            )
        )

    def test_connection(
        self,
        db: Session,
        camera_id: str,
        creds: CameraConnectionCredentials | None = None,
    ) -> CameraTestResponse:
        """Open camera briefly to verify live connectivity and update connection_status."""
        repo = CameraRepository(db)
        camera = repo.get(camera_id)
        if camera is None:
            raise NotFoundError(f"Camera '{camera_id}' not found.")

        source: WebcamVideoSource | RTSPVideoSource
        secret_urls: list[str] = []
        if camera.source_type == "webcam":
            idx = 0 if camera.device_index is None else camera.device_index
            source = self._webcam_source_cls(WebcamConfig(device_index=idx))
        else:
            runtime_url = self.build_runtime_rtsp_url(camera, creds)
            secret_urls.append(runtime_url)
            source = self._rtsp_source_cls(
                RTSPConfig(
                    url=runtime_url,
                    transport=camera.transport,  # type: ignore[arg-type]
                    reconnect_attempts=0,
                    read_timeout_sec=3.0,
                )
            )

        try:
            source.open()
            packet = source.read()
            if packet is None:
                raise SourceConnectionError("Camera opened but did not deliver a video frame.")
            meta = source.get_metadata()
            repo.update(camera, connection_status="online")
            return CameraTestResponse(
                camera_id=camera.id,
                success=True,
                connection_status="online",
                sanitized_source=camera.sanitized_source,
                width=meta.width,
                height=meta.height,
                fps=meta.fps,
                message="Camera connection verified successfully.",
            )
        except (SourceConnectionError, ValueError) as exc:
            safe_msg = sanitize_error_message(str(exc), secret_urls)
            repo.update(camera, connection_status="offline")
            return CameraTestResponse(
                camera_id=camera.id,
                success=False,
                connection_status="offline",
                sanitized_source=camera.sanitized_source,
                message=safe_msg,
            )
        except Exception as exc:
            safe_msg = sanitize_error_message(str(exc), secret_urls)
            repo.update(camera, connection_status="error")
            return CameraTestResponse(
                camera_id=camera.id,
                success=False,
                connection_status="error",
                sanitized_source=camera.sanitized_source,
                message=safe_msg,
            )
        finally:
            source.release()

    def discover_webcams(self, max_index: int = 5) -> WebcamListResponse:
        devices = self._webcam_probe_fn(max_index)
        items = [
            WebcamDeviceResponse(
                device_index=int(d["device_index"]),
                width=int(d["width"]),
                height=int(d["height"]),
                fps=float(d["fps"]),
            )
            for d in devices
        ]
        return WebcamListResponse(webcams=items, total=len(items))
