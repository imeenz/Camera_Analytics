"""Business logic for video uploads, sample discovery, and video metadata."""

from __future__ import annotations

from pathlib import Path
import uuid

from fastapi import UploadFile
from sqlalchemy.orm import Session

from ...config.settings import SUPPORTED_VIDEO_EXTENSIONS
from ...database.repositories import VideoAssetRepository
from ...sources.base import VideoSourceError
from ...sources.file_source import discover_sample_videos, inspect_video_file
from ...utils.security import sanitize_filename
from ..config import APISettings
from ..exceptions import NotFoundError, PayloadTooLargeError, ValidationAppError
from ..schemas.videos import SampleVideoListResponse, VideoListResponse, VideoMetadataResponse

_UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MiB


class VideoService:
    """Handles safe streaming uploads, validation, and sample video catalog."""

    def __init__(self, settings: APISettings) -> None:
        self.settings = settings

    @staticmethod
    def _sample_id_for_path(path: Path, all_paths: list[Path]) -> str:
        stem = sanitize_filename(path.stem).lower()
        duplicate_stems = sum(1 for p in all_paths if sanitize_filename(p.stem).lower() == stem) > 1
        if duplicate_stems:
            ext = path.suffix.lstrip(".").lower()
            return f"sample_{stem}_{ext}"
        return f"sample_{stem}"

    def _sample_catalog(self) -> dict[str, Path]:
        paths = discover_sample_videos(self.settings.videos_dir)
        return {self._sample_id_for_path(p, paths): p for p in paths}

    async def upload_video(self, db: Session, file: UploadFile) -> VideoMetadataResponse:
        """Stream an uploaded MP4/AVI file to disk, validate with OpenCV, and store metadata."""
        original_name = file.filename or "upload.mp4"
        safe_name = sanitize_filename(original_name)
        ext = Path(safe_name).suffix.lower()
        if ext not in SUPPORTED_VIDEO_EXTENSIONS:
            raise ValidationAppError(
                f"Unsupported video extension '{ext}'. Allowed extensions: {SUPPORTED_VIDEO_EXTENSIONS}"
            )

        uploads_dir = self.settings.uploads_dir.resolve()
        uploads_dir.mkdir(parents=True, exist_ok=True)

        video_id = f"vid_{uuid.uuid4().hex[:12]}"
        stored_filename = f"{video_id}_{safe_name}"
        dest_path = (uploads_dir / stored_filename).resolve()
        if not dest_path.is_relative_to(uploads_dir):
            raise ValidationAppError("Invalid upload filename.")

        total_bytes = 0
        max_bytes = self.settings.max_upload_size_bytes

        try:
            with dest_path.open("wb") as out_handle:
                while True:
                    chunk = await file.read(_UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise PayloadTooLargeError(
                            f"Upload exceeds maximum allowed size of {self.settings.max_upload_size_mb} MB."
                        )
                    out_handle.write(chunk)

            if total_bytes == 0:
                raise ValidationAppError("Uploaded video file is empty.")

            try:
                meta = inspect_video_file(dest_path)
            except (VideoSourceError, FileNotFoundError) as exc:
                raise ValidationAppError(f"Uploaded file is not a valid readable video: {exc}") from exc

            repo = VideoAssetRepository(db)
            asset = repo.create(
                video_id=video_id,
                original_filename=Path(original_name).name,
                stored_filename=stored_filename,
                width=meta.width,
                height=meta.height,
                fps=meta.fps,
                frame_count=meta.frame_count,
                duration_sec=meta.duration_sec,
                file_size_bytes=total_bytes,
            )
        except Exception:
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            raise
        finally:
            await file.close()

        return VideoMetadataResponse(
            id=asset.id,
            name=asset.original_filename,
            source_type="file",
            format=ext.lstrip("."),
            width=asset.width,
            height=asset.height,
            fps=asset.fps,
            frame_count=asset.frame_count,
            duration_sec=asset.duration_sec,
            file_size_bytes=asset.file_size_bytes,
            created_at=asset.created_at,
        )

    def list_samples(self) -> SampleVideoListResponse:
        """List all valid sample videos in data/videos/ without exposing local paths."""
        catalog = self._sample_catalog()
        samples: list[VideoMetadataResponse] = []
        for sample_id, path in catalog.items():
            try:
                meta = inspect_video_file(path)
            except Exception:
                continue
            samples.append(
                VideoMetadataResponse(
                    id=sample_id,
                    name=path.name,
                    source_type="sample",
                    format=path.suffix.lstrip(".").lower(),
                    width=meta.width,
                    height=meta.height,
                    fps=meta.fps,
                    frame_count=meta.frame_count,
                    duration_sec=meta.duration_sec,
                    file_size_bytes=path.stat().st_size,
                    created_at=None,
                )
            )
        return SampleVideoListResponse(samples=samples, total=len(samples))

    def list_uploaded(self, db: Session) -> VideoListResponse:
        """List uploaded videos recorded in SQLite."""
        assets = VideoAssetRepository(db).list_all()
        items = [
            VideoMetadataResponse(
                id=a.id,
                name=a.original_filename,
                source_type="file",
                format=Path(a.stored_filename).suffix.lstrip(".").lower(),
                width=a.width,
                height=a.height,
                fps=a.fps,
                frame_count=a.frame_count,
                duration_sec=a.duration_sec,
                file_size_bytes=a.file_size_bytes,
                created_at=a.created_at,
            )
            for a in assets
        ]
        return VideoListResponse(videos=items, total=len(items))

    def get_video_metadata(self, db: Session, video_id: str) -> VideoMetadataResponse:
        """Retrieve metadata for an uploaded or sample video by ID."""
        asset = VideoAssetRepository(db).get(video_id)
        if asset is not None:
            return VideoMetadataResponse(
                id=asset.id,
                name=asset.original_filename,
                source_type="file",
                format=Path(asset.stored_filename).suffix.lstrip(".").lower(),
                width=asset.width,
                height=asset.height,
                fps=asset.fps,
                frame_count=asset.frame_count,
                duration_sec=asset.duration_sec,
                file_size_bytes=asset.file_size_bytes,
                created_at=asset.created_at,
            )

        catalog = self._sample_catalog()
        if video_id in catalog:
            path = catalog[video_id]
            meta = inspect_video_file(path)
            return VideoMetadataResponse(
                id=video_id,
                name=path.name,
                source_type="sample",
                format=path.suffix.lstrip(".").lower(),
                width=meta.width,
                height=meta.height,
                fps=meta.fps,
                frame_count=meta.frame_count,
                duration_sec=meta.duration_sec,
                file_size_bytes=path.stat().st_size,
                created_at=None,
            )

        raise NotFoundError(f"Video '{video_id}' not found.")

    def resolve_video_path(self, db: Session, video_id: str) -> tuple[Path, str]:
        """Internal backend resolver returning (filesystem_path, source_type)."""
        asset = VideoAssetRepository(db).get(video_id)
        if asset is not None:
            uploads_dir = self.settings.uploads_dir.resolve()
            candidate = (uploads_dir / asset.stored_filename).resolve()
            if not candidate.is_relative_to(uploads_dir) or not candidate.exists():
                raise NotFoundError(f"Uploaded video file for '{video_id}' is missing.")
            return candidate, "file"

        catalog = self._sample_catalog()
        if video_id in catalog:
            return catalog[video_id], "sample"

        raise NotFoundError(f"Video '{video_id}' not found.")
