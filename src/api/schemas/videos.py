"""Pydantic schemas for video upload, sample discovery, and metadata endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class VideoMetadataResponse(BaseModel):
    """Public metadata for an uploaded or sample video (no local filesystem paths)."""

    id: str
    name: str
    source_type: Literal["file", "sample"]
    format: str
    width: int
    height: int
    fps: float
    frame_count: int | None = None
    duration_sec: float | None = None
    file_size_bytes: int | None = None
    created_at: datetime | None = None


class SampleVideoListResponse(BaseModel):
    """Response listing available sample videos."""

    samples: list[VideoMetadataResponse]
    total: int


class VideoListResponse(BaseModel):
    """Response listing uploaded videos."""

    videos: list[VideoMetadataResponse]
    total: int
