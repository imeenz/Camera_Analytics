"""Video upload, sample discovery, and video metadata router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from ..dependencies import get_db, get_video_service
from ..schemas.videos import SampleVideoListResponse, VideoListResponse, VideoMetadataResponse
from ..services.video_service import VideoService

router = APIRouter(prefix="/api/v1/videos", tags=["Videos"])


@router.post(
    "/upload",
    response_model=VideoMetadataResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an MP4 or AVI video for analysis",
)
async def upload_video(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    video_service: VideoService = Depends(get_video_service),
) -> VideoMetadataResponse:
    return await video_service.upload_video(db, file)


@router.get(
    "/samples",
    response_model=SampleVideoListResponse,
    summary="List available sample videos",
)
def list_sample_videos(
    video_service: VideoService = Depends(get_video_service),
) -> SampleVideoListResponse:
    return video_service.list_samples()


@router.get(
    "",
    response_model=VideoListResponse,
    summary="List uploaded videos",
)
def list_uploaded_videos(
    db: Session = Depends(get_db),
    video_service: VideoService = Depends(get_video_service),
) -> VideoListResponse:
    return video_service.list_uploaded(db)


@router.get(
    "/{video_id}",
    response_model=VideoMetadataResponse,
    summary="Retrieve metadata for an uploaded or sample video",
)
def get_video_metadata(
    video_id: str,
    db: Session = Depends(get_db),
    video_service: VideoService = Depends(get_video_service),
) -> VideoMetadataResponse:
    return video_service.get_video_metadata(db, video_id)
