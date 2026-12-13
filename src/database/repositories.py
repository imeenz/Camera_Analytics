"""Repository classes encapsulating SQLAlchemy 2.x database operations."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import uuid

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from .models import AnalysisResult, AnalysisSession, Camera, VideoAsset, utc_now


class VideoAssetRepository:
    """CRUD operations for uploaded video assets."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        *,
        video_id: str,
        original_filename: str,
        stored_filename: str,
        width: int,
        height: int,
        fps: float,
        frame_count: int | None,
        duration_sec: float | None,
        file_size_bytes: int,
    ) -> VideoAsset:
        asset = VideoAsset(
            id=video_id,
            original_filename=original_filename,
            stored_filename=stored_filename,
            source_type="file",
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            duration_sec=duration_sec,
            file_size_bytes=file_size_bytes,
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def get(self, video_id: str) -> VideoAsset | None:
        return self.db.get(VideoAsset, video_id)

    def list_all(self) -> list[VideoAsset]:
        stmt = select(VideoAsset).order_by(desc(VideoAsset.created_at))
        return list(self.db.scalars(stmt).all())


class CameraRepository:
    """CRUD operations for registered cameras."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        *,
        name: str,
        description: str | None,
        location: str | None,
        source_type: str,
        sanitized_source: str,
        rtsp_host_url: str | None,
        device_index: int | None,
        transport: str,
        connection_status: str,
        enabled_analytics: dict[str, Any],
        config_json: dict[str, Any],
    ) -> Camera:
        camera = Camera(
            id=f"cam_{uuid.uuid4().hex[:12]}",
            name=name,
            description=description,
            location=location,
            source_type=source_type,
            sanitized_source=sanitized_source,
            rtsp_host_url=rtsp_host_url,
            device_index=device_index,
            transport=transport,
            connection_status=connection_status,
            enabled_analytics=enabled_analytics,
            config_json=config_json,
        )
        self.db.add(camera)
        self.db.commit()
        self.db.refresh(camera)
        return camera

    def get(self, camera_id: str) -> Camera | None:
        return self.db.get(Camera, camera_id)

    def list_all(self) -> list[Camera]:
        stmt = select(Camera).order_by(desc(Camera.created_at))
        return list(self.db.scalars(stmt).all())

    def update(self, camera: Camera, **fields: Any) -> Camera:
        for key, value in fields.items():
            if value is not None:
                setattr(camera, key, value)
        camera.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(camera)
        return camera

    def delete(self, camera: Camera) -> None:
        self.db.delete(camera)
        self.db.commit()


class AnalysisSessionRepository:
    """CRUD operations for analysis sessions and structured results."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        *,
        session_id: str,
        source_type: str,
        source_reference: str,
        camera_id: str | None,
        video_id: str | None,
        status: str,
        output_directory: str,
        analytics_config_json: dict[str, Any],
    ) -> AnalysisSession:
        session = AnalysisSession(
            id=session_id,
            source_type=source_type,
            source_reference=source_reference,
            camera_id=camera_id,
            video_id=video_id,
            status=status,
            output_directory=output_directory,
            analytics_config_json=analytics_config_json,
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def get(self, session_id: str) -> AnalysisSession | None:
        stmt = (
            select(AnalysisSession)
            .options(joinedload(AnalysisSession.result))
            .where(AnalysisSession.id == session_id)
        )
        return self.db.scalars(stmt).first()

    def list_all(
        self,
        *,
        status: str | None = None,
        source_type: str | None = None,
        camera_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AnalysisSession]:
        stmt = select(AnalysisSession).options(joinedload(AnalysisSession.result))
        if status is not None:
            stmt = stmt.where(AnalysisSession.status == status)
        if source_type is not None:
            stmt = stmt.where(AnalysisSession.source_type == source_type)
        if camera_id is not None:
            stmt = stmt.where(AnalysisSession.camera_id == camera_id)
        stmt = stmt.order_by(desc(AnalysisSession.created_at)).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def update_progress(
        self,
        session_id: str,
        *,
        status: str | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        processed_frames: int | None = None,
        total_frames: int | None = None,
        processing_fps: float | None = None,
        progress_percentage: float | None = None,
        clear_progress_percentage: bool = False,
        error_message: str | None = None,
    ) -> AnalysisSession | None:
        session = self.db.get(AnalysisSession, session_id)
        if session is None:
            return None
        if status is not None:
            session.status = status
        if started_at is not None:
            session.started_at = started_at
        if completed_at is not None:
            session.completed_at = completed_at
        if processed_frames is not None:
            session.processed_frames = processed_frames
        if total_frames is not None:
            session.total_frames = total_frames
        if processing_fps is not None:
            session.processing_fps = processing_fps
        if clear_progress_percentage:
            session.progress_percentage = None
        elif progress_percentage is not None:
            session.progress_percentage = progress_percentage
        if error_message is not None:
            session.error_message = error_message
        self.db.commit()
        self.db.refresh(session)
        return session

    def upsert_result(
        self,
        *,
        session_id: str,
        total_people_detected: int,
        entries: int,
        exits: int,
        occupancy: int,
        average_queue_size: float,
        peak_occupancy: int,
        result_metadata: dict[str, Any],
    ) -> AnalysisResult:
        existing = self.db.scalars(
            select(AnalysisResult).where(AnalysisResult.session_id == session_id)
        ).first()
        if existing is not None:
            existing.total_people_detected = total_people_detected
            existing.entries = entries
            existing.exits = exits
            existing.occupancy = occupancy
            existing.average_queue_size = average_queue_size
            existing.peak_occupancy = peak_occupancy
            existing.result_metadata = result_metadata
            self.db.commit()
            self.db.refresh(existing)
            return existing

        result = AnalysisResult(
            id=f"res_{uuid.uuid4().hex[:12]}",
            session_id=session_id,
            total_people_detected=total_people_detected,
            entries=entries,
            exits=exits,
            occupancy=occupancy,
            average_queue_size=average_queue_size,
            peak_occupancy=peak_occupancy,
            result_metadata=result_metadata,
        )
        self.db.add(result)
        self.db.commit()
        self.db.refresh(result)
        return result
