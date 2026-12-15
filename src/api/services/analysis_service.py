"""Controlled background analysis execution bridging Phase 2 engine, SQLite, and WebSockets."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable
import uuid

from sqlalchemy.orm import Session, sessionmaker

from ...config.settings import (
    AnalyticsConfig,
    DetectorConfig,
    LineConfig,
    ProcessingConfig,
    QueueConfig,
    RTSPConfig,
    WebcamConfig,
    ZoneConfig,
)
from ...core.model_manager import ModelManager, get_default_model_manager
from ...core.schemas import FrameAnalyticsResult
from ...core.session_manager import ProcessingSessionManager
from ...database.repositories import AnalysisSessionRepository
from ...sources.base import VideoSource
from ...sources.file_source import FileVideoSource
from ...sources.rtsp_source import RTSPVideoSource
from ...sources.webcam_source import WebcamVideoSource
from ...utils.logging_config import get_logger
from ...utils.security import inject_rtsp_credentials, sanitize_error_message, sanitize_rtsp_url
from ..config import APISettings
from ..exceptions import ConflictError, NotFoundError, ValidationAppError
from ..schemas.analysis import (
    AnalysisSessionListResponse,
    AnalysisSessionResponse,
    AnalysisStartRequest,
    WebSocketProgressEvent,
    ZoneGeometryInput,
)
from ..schemas.cameras import CameraConnectionCredentials
from .camera_service import CameraService
from .camera_stream_service import CameraStreamManager, CameraStreamUnavailable
from .video_service import VideoService
from ..ws_manager import WebSocketManager

logger = get_logger(__name__)


def _to_zone_config(z: ZoneGeometryInput) -> ZoneConfig:
    return ZoneConfig(
        name=z.name,
        zone_type=z.zone_type,
        points=tuple(z.points),
        normalized=z.normalized,
        point_mode=z.point_mode,
    )


class AnalysisService:
    """Orchestrates asynchronous CV jobs using a bounded ThreadPoolExecutor."""

    def __init__(
        self,
        settings: APISettings,
        db_session_factory: sessionmaker[Session],
        video_service: VideoService,
        camera_service: CameraService,
        ws_manager: WebSocketManager,
        model_manager: ModelManager | None = None,
        source_builder: Callable[[AnalysisStartRequest, Session], tuple[VideoSource, str, str | None, str | None, list[str]]] | None = None,
        camera_stream_manager: CameraStreamManager | None = None,
    ) -> None:
        self.settings = settings
        self._db_session_factory = db_session_factory
        self._video_service = video_service
        self._camera_service = camera_service
        self._ws_manager = ws_manager
        self._model_manager = model_manager or get_default_model_manager()
        self._custom_source_builder = source_builder
        self._camera_stream_manager = camera_stream_manager
        self._camera_sessions: dict[str, str] = {}

        self._session_manager = ProcessingSessionManager(
            model_manager=self._model_manager,
            outputs_root=settings.outputs_dir,
        )
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, settings.max_concurrent_sessions),
            thread_name_prefix="cv-worker",
        )
        self._lock = threading.RLock()
        self._pre_cancelled: set[str] = set()
        self._pre_stopped: set[str] = set()
        self._active_count: int = 0
        self._shutting_down: bool = False

    @property
    def active_session_count(self) -> int:
        with self._lock:
            return self._active_count

    @staticmethod
    def _to_response(record: Any) -> AnalysisSessionResponse:
        return AnalysisSessionResponse(
            session_id=record.id,
            source_type=record.source_type,
            source_reference=record.source_reference,
            camera_id=record.camera_id,
            video_id=record.video_id,
            status=record.status,
            started_at=record.started_at,
            completed_at=record.completed_at,
            processed_frames=record.processed_frames,
            total_frames=record.total_frames,
            processing_fps=round(float(record.processing_fps or 0.0), 2),
            progress_percentage=record.progress_percentage,
            error_message=record.error_message,
            created_at=record.created_at,
        )

    def _build_configs(self, req: AnalysisStartRequest) -> tuple[AnalyticsConfig, ProcessingConfig]:
        defaults = AnalyticsConfig()
        counting_line = (
            LineConfig(
                name=req.counting_line.name,
                x1=req.counting_line.x1,
                y1=req.counting_line.y1,
                x2=req.counting_line.x2,
                y2=req.counting_line.y2,
                normalized=req.counting_line.normalized,
                hysteresis_px=req.counting_line.hysteresis_px,
                check_segment_bounds=req.counting_line.check_segment_bounds,
            )
            if req.counting_line is not None
            else defaults.counting_line
        )
        queue_cfg = (
            QueueConfig(zone=_to_zone_config(req.queue_zone))
            if req.queue_zone is not None
            else defaults.queue
        )
        single_zone = (
            _to_zone_config(req.single_zone)
            if req.single_zone is not None
            else defaults.single_zone
        )
        multi_zones = (
            tuple(_to_zone_config(z) for z in req.multi_zones)
            if req.multi_zones is not None
            else defaults.multi_zones
        )

        analytics_cfg = AnalyticsConfig(
            detector=DetectorConfig(
                model_name=req.model_name,
                conf_threshold=req.conf_threshold,
            ),
            counting_line=counting_line,
            queue=queue_cfg,
            single_zone=single_zone,
            multi_zones=multi_zones,
        )

        a = req.analytics
        processing_cfg = ProcessingConfig(
            frame_stride=req.frame_stride,
            max_frames=req.max_frames,
            save_annotated_video=req.save_annotated_video,
            save_heatmap=req.save_heatmap and a.heatmap,
            render_annotations=bool(req.camera_id and req.source_type in {"webcam", "rtsp"}),
            save_json_summary=True,
            save_csv_exports=True,
            enable_tracking=a.tracking or a.entry_exit or a.queue,
            enable_entry_exit=a.entry_exit,
            enable_occupancy=a.occupancy,
            enable_queue=a.queue,
            enable_single_zone=a.single_zone,
            enable_multi_zone=a.multi_zone,
            enable_heatmap=a.heatmap,
        )
        return analytics_cfg, processing_cfg

    def _build_source(
        self,
        req: AnalysisStartRequest,
        db: Session,
    ) -> tuple[VideoSource, str, str | None, str | None, list[str]]:
        if self._custom_source_builder is not None:
            return self._custom_source_builder(req, db)

        if req.source_type in {"file", "sample"}:
            assert req.video_id is not None
            path, resolved_type = self._video_service.resolve_video_path(db, req.video_id)
            return FileVideoSource(path, source_type=resolved_type), req.video_id, None, req.video_id, []

        if req.source_type == "webcam":
            if req.camera_id:
                cam = self._camera_service.get_camera_model(db, req.camera_id)
                if cam.source_type != "webcam":
                    raise ValidationAppError(f"Camera '{req.camera_id}' is not a webcam camera.")
                idx = 0 if cam.device_index is None else cam.device_index
                return WebcamVideoSource(WebcamConfig(device_index=idx)), cam.sanitized_source, cam.id, None, []
            idx = 0 if req.device_index is None else req.device_index
            return WebcamVideoSource(WebcamConfig(device_index=idx)), f"webcam:{idx}", None, None, []

        # RTSP source
        secret_urls: list[str] = []
        if req.camera_id:
            cam = self._camera_service.get_camera_model(db, req.camera_id)
            if cam.source_type != "rtsp":
                raise ValidationAppError(f"Camera '{req.camera_id}' is not an RTSP camera.")
            creds = CameraConnectionCredentials(
                username=req.username,
                password=req.password,
                rtsp_url_override=req.rtsp_url,
            )
            runtime_url = self._camera_service.build_runtime_rtsp_url(cam, creds)
            secret_urls.append(runtime_url)
            src = RTSPVideoSource(RTSPConfig(url=runtime_url, transport=cam.transport))  # type: ignore[arg-type]
            return src, sanitize_rtsp_url(runtime_url), cam.id, None, secret_urls

        assert req.rtsp_url is not None
        try:
            RTSPVideoSource._validate_url(req.rtsp_url)
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc
        runtime_url = inject_rtsp_credentials(req.rtsp_url, req.username, req.password)
        secret_urls.append(runtime_url)
        return RTSPVideoSource(RTSPConfig(url=runtime_url)), sanitize_rtsp_url(runtime_url), None, None, secret_urls

    def start_analysis(self, db: Session, req: AnalysisStartRequest) -> AnalysisSessionResponse:
        """Create a persistent session and schedule background execution."""
        with self._lock:
            if self._shutting_down:
                raise ConflictError("Server is shutting down; new analysis sessions cannot be started.")

        video_source, source_ref, camera_id, video_id, secret_urls = self._build_source(req, db)
        analytics_cfg, processing_cfg = self._build_configs(req)
        session_id = f"ana_{uuid.uuid4().hex[:12]}"

        if camera_id and self._camera_stream_manager is not None:
            try:
                self._camera_stream_manager.begin_analysis(camera_id, video_source.source_type)
            except CameraStreamUnavailable as exc:
                video_source.release()
                raise ConflictError(str(exc)) from exc

        try:
            self._session_manager.create_session(
                source=video_source,
                analytics_config=analytics_cfg,
                processing_config=processing_cfg,
                session_id=session_id,
            )

            record = AnalysisSessionRepository(db).create(
                session_id=session_id,
                source_type=video_source.source_type,
                source_reference=source_ref,
                camera_id=camera_id,
                video_id=video_id,
                status="queued",
                output_directory=session_id,
                analytics_config_json={
                    "model_name": req.model_name,
                    "conf_threshold": req.conf_threshold,
                    "frame_stride": req.frame_stride,
                    "analytics": req.analytics.model_dump(),
                },
            )

            if camera_id and self._camera_stream_manager is not None:
                with self._lock:
                    self._camera_sessions[session_id] = camera_id
            self._executor.submit(self._run_worker, session_id, secret_urls)
        except Exception:
            video_source.release()
            if camera_id and self._camera_stream_manager is not None:
                with self._lock:
                    self._camera_sessions.pop(session_id, None)
            if camera_id and self._camera_stream_manager is not None:
                self._camera_stream_manager.end_analysis(camera_id)
            raise
        return self._to_response(record)

    def _run_worker(self, session_id: str, secret_urls: list[str]) -> None:
        pre_terminated = False
        with self._lock:
            if session_id in self._pre_cancelled or self._shutting_down:
                self._pre_cancelled.discard(session_id)
                self._mark_pre_terminated(session_id, "cancelled")
                pre_terminated = True
            elif session_id in self._pre_stopped:
                self._pre_stopped.discard(session_id)
                self._mark_pre_terminated(session_id, "stopped")
                pre_terminated = True
            else:
                self._active_count += 1
        if pre_terminated:
            self._end_camera_stream_for_session(session_id)
            return

        camera_id = self._camera_sessions.get(session_id)

        last_push = 0.0
        peak_occupancy = 0
        interval = max(0.05, self.settings.ws_broadcast_interval_sec)

        try:
            with self._db_session_factory() as db:
                AnalysisSessionRepository(db).update_progress(
                    session_id,
                    status="running",
                    started_at=datetime.now(timezone.utc),
                )

            self._ws_manager.publish_from_thread(
                session_id,
                WebSocketProgressEvent(
                    event_type="started",
                    session_id=session_id,
                    status="running",
                    processed_frames=0,
                    processing_fps=0.0,
                ),
            )

            def _on_frame(res: FrameAnalyticsResult) -> None:
                nonlocal last_push, peak_occupancy
                current_people = res.tracks.count if res.tracks is not None else res.detections.count
                if res.occupancy is not None:
                    peak_occupancy = max(peak_occupancy, res.occupancy.occupancy)
                snap = self._session_manager.get_session(session_id).snapshot()
                if camera_id and self._camera_stream_manager is not None:
                    self._camera_stream_manager.publish_analytics_frame(
                        camera_id,
                        res,
                        processing_fps=snap.processing_fps,
                    )
                now = time.monotonic()
                if (now - last_push) < interval:
                    return
                last_push = now
                with self._db_session_factory() as db:
                    AnalysisSessionRepository(db).update_progress(
                        session_id,
                        processed_frames=snap.processed_frames,
                        total_frames=snap.total_frames,
                        processing_fps=snap.processing_fps,
                        progress_percentage=snap.progress_pct,
                        clear_progress_percentage=(snap.progress_pct is None),
                    )

                self._ws_manager.publish_from_thread(
                    session_id,
                    WebSocketProgressEvent(
                        event_type="progress",
                        session_id=session_id,
                        status="running",
                        processed_frames=snap.processed_frames,
                        total_frames=snap.total_frames,
                        progress_percentage=snap.progress_pct,
                        processing_fps=snap.processing_fps,
                        current_occupancy=res.occupancy.occupancy if res.occupancy else None,
                        current_people=current_people if res.detections is not None else None,
                        peak_occupancy=peak_occupancy if res.occupancy else None,
                        entries=res.entry_exit.entered_total if res.entry_exit else None,
                        exits=res.entry_exit.exited_total if res.entry_exit else None,
                        queue_size=res.queue.queue_size if res.queue else None,
                        average_wait_sec=res.queue.avg_wait_sec if res.queue else None,
                        zone_counts=(dict(res.multi_zone.zone_counts) if res.multi_zone else ({res.single_zone.zone_name: res.single_zone.count} if res.single_zone else None)),
                    ),
                )

            session_obj = self._session_manager.run_session(
                session_id,
                background=False,
                on_frame=_on_frame,
            )
            snap = session_obj.snapshot()
            safe_error = (
                sanitize_error_message(snap.error_message, secret_urls)
                if snap.error_message
                else None
            )

            self._persist_terminal_state(session_id, snap, safe_error)

        except Exception as exc:
            safe_err = sanitize_error_message(str(exc), secret_urls)
            logger.exception("Background worker error for session %s: %s", session_id, safe_err)
            with self._db_session_factory() as db:
                AnalysisSessionRepository(db).update_progress(
                    session_id,
                    status="failed",
                    completed_at=datetime.now(timezone.utc),
                    error_message=safe_err,
                )
            self._ws_manager.publish_from_thread(
                session_id,
                WebSocketProgressEvent(
                    event_type="failed",
                    session_id=session_id,
                    status="failed",
                    processed_frames=0,
                    processing_fps=0.0,
                    error_message=safe_err,
                ),
            )
        finally:
            with self._lock:
                self._active_count = max(0, self._active_count - 1)
            self._end_camera_stream_for_session(session_id)

    def _end_camera_stream_for_session(self, session_id: str) -> None:
        with self._lock:
            camera_id = self._camera_sessions.pop(session_id, None)
        if camera_id and self._camera_stream_manager is not None:
            self._camera_stream_manager.end_analysis(camera_id)

    def _mark_pre_terminated(self, session_id: str, final_status: str) -> None:
        session = self._session_manager.get_session(session_id)
        try:
            session.source.release()
        except Exception:
            pass
        with self._db_session_factory() as db:
            AnalysisSessionRepository(db).update_progress(
                session_id,
                status=final_status,
                completed_at=datetime.now(timezone.utc),
            )
        self._ws_manager.publish_from_thread(
            session_id,
            WebSocketProgressEvent(
                event_type=final_status,  # type: ignore[arg-type]
                session_id=session_id,
                status=final_status,
                processed_frames=0,
                processing_fps=0.0,
            ),
        )

    def _persist_terminal_state(
        self,
        session_id: str,
        snap: Any,
        safe_error: str | None,
    ) -> None:
        summary_data: dict[str, Any] = {}
        if snap.outputs and snap.outputs.summary_json_path and snap.outputs.summary_json_path.exists():
            try:
                summary_data = json.loads(snap.outputs.summary_json_path.read_text(encoding="utf-8"))
            except Exception:
                summary_data = {}

        analytics = summary_data.get("analytics") or {}
        occ = analytics.get("occupancy") or {}
        ee = analytics.get("entry_exit") or {}
        q = analytics.get("queue") or {}
        out_meta = summary_data.get("outputs") or {}

        final_occ = int(occ.get("latest", 0))
        peak_occ = int(occ.get("peak", 0))
        entries = int(ee.get("entered_total", 0))
        exits = int(ee.get("exited_total", 0))
        avg_queue = float(q.get("average_queue_size") or 0.0)
        total_detected = max(peak_occ, entries + exits)

        # Strip raw host paths before persisting to SQLite.
        safe_metadata = {
            "current_people": analytics.get("current_people"),
            "occupancy": occ,
            "entry_exit": ee,
            "queue": q,
            "single_zone": analytics.get("single_zone") or {},
            "multi_zone": analytics.get("multi_zone") or {},
            "heatmap": analytics.get("heatmap") or {},
            "video_codec": out_meta.get("video_codec"),
            "browser_compatible_video": bool(out_meta.get("browser_compatible_video", False)),
        }

        with self._db_session_factory() as db:
            repo = AnalysisSessionRepository(db)
            if snap.processed_frames > 0 or snap.status in {"completed", "stopped", "cancelled"}:
                repo.upsert_result(
                    session_id=session_id,
                    total_people_detected=total_detected,
                    entries=entries,
                    exits=exits,
                    occupancy=final_occ,
                    average_queue_size=avg_queue,
                    peak_occupancy=peak_occ,
                    result_metadata=safe_metadata,
                )
            # Publish terminal status only after the result exists. Clients may
            # request results as soon as they observe a terminal session state.
            repo.update_progress(
                session_id,
                status=snap.status,
                completed_at=datetime.now(timezone.utc),
                processed_frames=snap.processed_frames,
                total_frames=snap.total_frames,
                processing_fps=snap.processing_fps,
                progress_percentage=snap.progress_pct,
                clear_progress_percentage=(snap.progress_pct is None),
                error_message=safe_error,
            )

        event_type = snap.status if snap.status in {"completed", "cancelled", "stopped", "failed"} else "progress"
        self._ws_manager.publish_from_thread(
            session_id,
            WebSocketProgressEvent(
                event_type=event_type,  # type: ignore[arg-type]
                session_id=session_id,
                status=snap.status,
                processed_frames=snap.processed_frames,
                total_frames=snap.total_frames,
                progress_percentage=snap.progress_pct,
                processing_fps=snap.processing_fps,
                current_occupancy=final_occ if occ else None,
                current_people=analytics.get("current_people"),
                peak_occupancy=peak_occ if occ else None,
                entries=entries if ee else None,
                exits=exits if ee else None,
                queue_size=int(q["final_queue_size"]) if "final_queue_size" in q else None,
                average_wait_sec=q.get("avg_wait_sec"),
                zone_counts=(analytics.get("multi_zone") or ({analytics["single_zone"]["zone_name"]: analytics["single_zone"]["final_count"]} if analytics.get("single_zone") else None)),
                error_message=safe_error,
            ),
        )

    def list_sessions(
        self,
        db: Session,
        *,
        status: str | None = None,
        source_type: str | None = None,
        camera_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AnalysisSessionListResponse:
        rows = AnalysisSessionRepository(db).list_all(
            status=status,
            source_type=source_type,
            camera_id=camera_id,
            limit=limit,
            offset=offset,
        )
        return AnalysisSessionListResponse(
            sessions=[self._to_response(r) for r in rows],
            total=len(rows),
        )

    def get_session(self, db: Session, session_id: str) -> AnalysisSessionResponse:
        row = AnalysisSessionRepository(db).get(session_id)
        if row is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        return self._to_response(row)

    def stop_session(self, db: Session, session_id: str) -> AnalysisSessionResponse:
        row = AnalysisSessionRepository(db).get(session_id)
        if row is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        if row.status in {"completed", "cancelled", "stopped", "failed"}:
            return self._to_response(row)
        if row.status == "queued":
            with self._lock:
                self._pre_stopped.add(session_id)
        try:
            self._session_manager.stop_session(session_id)
        except KeyError:
            pass
        return self._to_response(row)

    def cancel_session(self, db: Session, session_id: str) -> AnalysisSessionResponse:
        row = AnalysisSessionRepository(db).get(session_id)
        if row is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        if row.status in {"completed", "cancelled", "stopped", "failed"}:
            return self._to_response(row)
        if row.status == "queued":
            with self._lock:
                self._pre_cancelled.add(session_id)
        try:
            self._session_manager.cancel_session(session_id)
        except KeyError:
            pass
        return self._to_response(row)

    def build_ws_snapshot_event(self, db: Session, session_id: str) -> WebSocketProgressEvent | None:
        row = AnalysisSessionRepository(db).get(session_id)
        if row is None:
            return None
        metadata = (row.result.result_metadata or {}) if row.result else {}
        entries = row.result.entries if row.result and metadata.get("entry_exit") else None
        exits = row.result.exits if row.result and metadata.get("entry_exit") else None
        occ = row.result.occupancy if row.result and metadata.get("occupancy") else None
        queue_data = metadata.get("queue") or {}
        return WebSocketProgressEvent(
            event_type="snapshot",
            session_id=row.id,
            status=row.status,
            processed_frames=row.processed_frames,
            total_frames=row.total_frames,
            progress_percentage=row.progress_percentage,
            processing_fps=round(float(row.processing_fps or 0.0), 2),
            current_occupancy=occ,
            current_people=metadata.get("current_people"),
            peak_occupancy=row.result.peak_occupancy if row.result and metadata.get("occupancy") else None,
            entries=entries,
            exits=exits,
            queue_size=queue_data.get("final_queue_size"),
            average_wait_sec=queue_data.get("avg_wait_sec"),
            zone_counts=(metadata.get("multi_zone") or ({metadata["single_zone"]["zone_name"]: metadata["single_zone"]["final_count"]} if metadata.get("single_zone") else None)),
            error_message=row.error_message,
        )

    def shutdown(self) -> None:
        """Stop active sessions and wait for worker pool cleanup on app shutdown."""
        with self._lock:
            self._shutting_down = True
        for snap in self._session_manager.list_sessions():
            if snap.status == "running":
                try:
                    self._session_manager.cancel_session(snap.session_id)
                except KeyError:
                    pass
        self._executor.shutdown(wait=True, cancel_futures=True)
