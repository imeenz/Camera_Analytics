"""Camera CRUD, connection testing, and local webcam discovery router."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from ..dependencies import get_camera_service, get_db
from ..schemas.cameras import (
    CameraConnectionCredentials,
    CameraCreateRequest,
    CameraListResponse,
    CameraResponse,
    CameraTestResponse,
    CameraUpdateRequest,
    WebcamListResponse,
)
from ..schemas.common import MessageResponse
from ..services.camera_service import CameraService

router = APIRouter(prefix="/api/v1/cameras", tags=["Cameras"])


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
) -> MessageResponse:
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
