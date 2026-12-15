"""Camera CRUD, connection testing, and local webcam discovery router."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..dependencies import get_camera_service, get_camera_stream_manager, get_db
from ..services.camera_stream_service import CameraStreamManager, CameraStreamUnavailable
from ..schemas.cameras import (
    CameraConnectionCredentials,
    CameraCreateRequest,
    CameraListResponse,
    CameraResponse,
    CameraTestResponse,
    CameraUpdateRequest,
    CameraStreamResponse,
    CameraStreamStatusResponse,
    CameraStreamStopResponse,
    WebcamListResponse,
)
from ..schemas.common import MessageResponse
from ..services.camera_service import CameraService
from ..exceptions import NotFoundError

router = APIRouter(prefix="/api/v1/cameras", tags=["Cameras"])


@router.post(
    "/{camera_id}/streams",
    response_model=CameraStreamResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a browser-compatible live camera preview",
)
def start_camera_stream(
    camera_id: str,
    credentials: CameraConnectionCredentials | None = Body(default=None),
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
    stream_manager: CameraStreamManager = Depends(get_camera_stream_manager),
) -> CameraStreamResponse:
    camera = camera_service.get_camera_model(db, camera_id)
    transient_credentials = credentials or CameraConnectionCredentials()
    runtime_url: str | None = None
    if camera.source_type == "rtsp":
        runtime_url = camera_service.build_runtime_rtsp_url(camera, transient_credentials)
        transient_credentials = CameraConnectionCredentials(rtsp_url_override=runtime_url)

    def source_factory():
        return camera_service.create_video_source(camera, transient_credentials)

    try:
        stream_id, state = stream_manager.start_stream(
            camera,
            source_factory,
            secret_values=(runtime_url,) if runtime_url else (),
        )
    except CameraStreamUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    camera_service.set_connection_status(
        db,
        camera_id,
        "connected" if state.get("status") == "analyzing" else str(state.get("status", "connecting")),
    )

    return CameraStreamResponse(
        stream_id=stream_id,
        stream_url=f"/api/v1/cameras/streams/{stream_id}",
        status=str(state.get("status", "connecting")),
        mode=str(state.get("mode", "preview")),
    )


@router.get(
    "/streams/{stream_id}/status",
    response_model=CameraStreamStatusResponse,
    summary="Get camera stream status and analytics telemetry",
)
def get_camera_stream_status(
    stream_id: str,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
    stream_manager: CameraStreamManager = Depends(get_camera_stream_manager),
) -> CameraStreamStatusResponse:
    state = stream_manager.get_status(stream_id)
    if state is None:
        raise NotFoundError(f"Camera stream lease '{stream_id}' was not found or is no longer active.")
    camera_id = state.get("camera_id")
    if camera_id:
        raw_status = str(state.get("status", "unknown"))
        connection_status = (
            "connected" if raw_status in {"connected", "analyzing"}
            else "connecting" if raw_status in {"connecting", "reconnecting"}
            else "disconnected" if raw_status in {"error", "disconnected", "stopped"}
            else "unknown"
        )
        camera_service.set_connection_status(db, str(camera_id), connection_status)
    return CameraStreamStatusResponse.model_validate(state)


@router.get(
    "/streams/{stream_id}",
    summary="Read an MJPEG camera preview stream",
    responses={200: {"content": {"multipart/x-mixed-replace": {}}}},
)
def get_camera_stream(
    stream_id: str,
    stream_manager: CameraStreamManager = Depends(get_camera_stream_manager),
) -> StreamingResponse:
    state = stream_manager.get_status(stream_id)
    if state is None:
        raise NotFoundError(f"Camera stream lease '{stream_id}' was not found or is no longer active.")
    return StreamingResponse(
        stream_manager.iter_mjpeg(stream_id),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete(
    "/streams/{stream_id}",
    response_model=CameraStreamStopResponse,
    summary="Stop a camera preview and release its viewer lease",
)
def stop_camera_stream(
    stream_id: str,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
    stream_manager: CameraStreamManager = Depends(get_camera_stream_manager),
) -> CameraStreamStopResponse:
    state = stream_manager.get_status(stream_id)
    if state is None:
        raise NotFoundError(f"Camera stream lease '{stream_id}' was not found or is no longer active.")
    stream_manager.release_stream(stream_id)
    camera_id = state.get("camera_id")
    if camera_id and not stream_manager.has_active_stream(str(camera_id)) and state.get("mode") != "analytics":
        camera_service.set_connection_status(db, str(camera_id), "disconnected")
    return CameraStreamStopResponse(stream_id=stream_id)


@router.get(
    "/webcams",
    response_model=WebcamListResponse,
    summary="List available local webcam devices",
)
def list_webcams(
    max_index: int = Query(default=5, ge=0, le=16),
    camera_service: CameraService = Depends(get_camera_service),
) -> WebcamListResponse:
    return camera_service.discover_webcams(max_index=max_index)


@router.post(
    "/webcams/probe",
    response_model=WebcamListResponse,
    summary="Actively probe local webcam device indices",
)
def probe_local_webcams(
    max_index: int = Query(default=5, ge=0, le=16),
    camera_service: CameraService = Depends(get_camera_service),
) -> WebcamListResponse:
    return camera_service.discover_webcams(max_index=max_index)


@router.get(
    "",
    response_model=CameraListResponse,
    summary="List registered cameras",
)
def list_cameras(
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
) -> CameraListResponse:
    return camera_service.list_cameras(db)


@router.post(
    "",
    response_model=CameraResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an RTSP or webcam camera",
)
def create_camera(
    payload: CameraCreateRequest,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
) -> CameraResponse:
    return camera_service.create_camera(db, payload)


@router.get(
    "/{camera_id}",
    response_model=CameraResponse,
    summary="Get a registered camera by ID",
)
def get_camera(
    camera_id: str,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
) -> CameraResponse:
    return camera_service.get_camera(db, camera_id)


@router.patch(
    "/{camera_id}",
    response_model=CameraResponse,
    summary="Update a registered camera",
)
def update_camera(
    camera_id: str,
    payload: CameraUpdateRequest,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
) -> CameraResponse:
    return camera_service.update_camera(db, camera_id, payload)


@router.delete(
    "/{camera_id}",
    response_model=MessageResponse,
    summary="Delete a registered camera while preserving historical analysis sessions",
)
def delete_camera(
    camera_id: str,
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
    stream_manager: CameraStreamManager = Depends(get_camera_stream_manager),
) -> MessageResponse:
    stream_manager.release_camera(camera_id)
    camera_service.delete_camera(db, camera_id)
    return MessageResponse(message="Camera deleted.", data={"camera_id": camera_id})


@router.post(
    "/{camera_id}/test",
    response_model=CameraTestResponse,
    summary="Test live connection to a registered camera",
)
def test_camera_connection(
    camera_id: str,
    credentials: CameraConnectionCredentials | None = Body(default=None),
    db: Session = Depends(get_db),
    camera_service: CameraService = Depends(get_camera_service),
) -> CameraTestResponse:
    return camera_service.test_connection(db, camera_id, creds=credentials)
