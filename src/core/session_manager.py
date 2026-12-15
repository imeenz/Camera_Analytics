"""Unified processing engine and session lifecycle manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import threading
import time
from typing import Callable
import uuid

from ..config.settings import AnalyticsConfig, PathConfig, ProcessingConfig
from ..sources.base import VideoSource
from ..utils.logging_config import get_logger
from ..utils.security import sanitize_error_message
from .exporter import SessionExporter
from .model_manager import ModelManager, get_default_model_manager
from .pipeline import AnalyticsPipeline, resize_preserving_aspect_ratio
from .schemas import FrameAnalyticsResult, SessionOutputs, SessionStatus, SourceType, VideoMetadata
from .video_writer import AnnotatedVideoWriter

logger = get_logger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ProcessingSessionSnapshot:
    """Thread-safe immutable snapshot of a session's lifecycle state."""

    session_id: str
    source_type: SourceType
    source_info: VideoMetadata | None
    status: SessionStatus
    started_at: str | None
    finished_at: str | None
    processed_frames: int
    total_frames: int | None
    processing_fps: float
    progress_pct: float | None
    outputs: SessionOutputs | None
    error_message: str | None


@dataclass
class ProcessingSession:
    """Tracks state, controls, and outputs for a single video-processing session."""

    session_id: str
    source: VideoSource
    analytics_config: AnalyticsConfig
    processing_config: ProcessingConfig
    outputs_root: Path | None = None
    model_manager: ModelManager | None = None

    status: SessionStatus = "created"
    source_info: VideoMetadata | None = None
    started_at: str | None = None
    finished_at: str | None = None
    processed_frames: int = 0
    frames_read: int = 0
    total_frames: int | None = None
    processing_fps: float = 0.0
    outputs: SessionOutputs | None = None
    error_message: str | None = None

    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _stop_requested: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel_requested: threading.Event = field(default_factory=threading.Event, repr=False)
    _done_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _thread: threading.Thread | None = field(default=None, repr=False)

    @property
    def progress_pct(self) -> float | None:
        """Return completion percentage when total_frames is known; None for live streams."""
        with self._lock:
            if self.source_info is not None and self.source_info.is_live:
                return None
            if self.total_frames is None or self.total_frames <= 0:
                return None
            if self.status == "completed":
                return 100.0
            pct = (self.frames_read / float(self.total_frames)) * 100.0
            return round(min(100.0, max(0.0, pct)), 2)

    def snapshot(self) -> ProcessingSessionSnapshot:
        """Return a thread-safe status snapshot."""
        with self._lock:
            return ProcessingSessionSnapshot(
                session_id=self.session_id,
                source_type=self.source.source_type,
                source_info=self.source_info,
                status=self.status,
                started_at=self.started_at,
                finished_at=self.finished_at,
                processed_frames=self.processed_frames,
                total_frames=self.total_frames,
                processing_fps=round(self.processing_fps, 2),
                progress_pct=self.progress_pct,
                outputs=self.outputs,
                error_message=self.error_message,
            )

    def request_stop(self) -> None:
        """Signal graceful stop (typically used for live streams)."""
        self._stop_requested.set()

    def request_cancel(self) -> None:
        """Signal cooperative cancellation."""
        self._cancel_requested.set()
        self._stop_requested.set()

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for a background session to finish."""
        return self._done_event.wait(timeout=timeout)


class ProcessingSessionManager:
    """Creates, runs, stops, cancels, and cleans up video-processing sessions."""

    def __init__(
        self,
        model_manager: ModelManager | None = None,
        outputs_root: Path | None = None,
    ) -> None:
        self._model_manager = model_manager or get_default_model_manager()
        self._outputs_root = outputs_root if outputs_root is not None else PathConfig().outputs_dir
        self._lock = threading.RLock()
        self._sessions: dict[str, ProcessingSession] = {}

    def create_session(
        self,
        source: VideoSource,
        analytics_config: AnalyticsConfig | None = None,
        processing_config: ProcessingConfig | None = None,
        session_id: str | None = None,
    ) -> ProcessingSession:
        """Register a new processing session with an isolated ID."""
        sid = session_id or uuid.uuid4().hex[:12]
        with self._lock:
            if sid in self._sessions:
                raise ValueError(f"Session ID '{sid}' already exists.")
            session = ProcessingSession(
                session_id=sid,
                source=source,
                analytics_config=analytics_config or AnalyticsConfig(),
                processing_config=processing_config or ProcessingConfig(),
                outputs_root=self._outputs_root,
                model_manager=self._model_manager,
            )
            self._sessions[sid] = session
            return session

    def get_session(self, session_id: str) -> ProcessingSession:
        with self._lock:
            if session_id not in self._sessions:
                raise KeyError(f"Unknown session ID: {session_id}")
            return self._sessions[session_id]

    def list_sessions(self) -> list[ProcessingSessionSnapshot]:
        with self._lock:
            return [s.snapshot() for s in self._sessions.values()]

    def stop_session(self, session_id: str) -> None:
        session = self.get_session(session_id)
        session.request_stop()

    def cancel_session(self, session_id: str) -> None:
        session = self.get_session(session_id)
        session.request_cancel()

    def run_session(
        self,
        session_id: str,
        *,
        background: bool = False,
        on_frame: Callable[[FrameAnalyticsResult], None] | None = None,
        pipeline: AnalyticsPipeline | None = None,
    ) -> ProcessingSession:
        """Execute a session synchronously or in a background thread."""
        session = self.get_session(session_id)
        with session._lock:
            if session.status == "running":
                raise RuntimeError(f"Session '{session_id}' is already running.")
            session._stop_requested.clear()
            session._cancel_requested.clear()
            session._done_event.clear()

        if background:
            thread = threading.Thread(
                target=self._execute_session,
                args=(session, on_frame, pipeline),
                name=f"session-{session.session_id}",
                daemon=True,
            )
            session._thread = thread
            thread.start()
            return session

        self._execute_session(session, on_frame, pipeline)
        return session

    def _execute_session(
        self,
        session: ProcessingSession,
        on_frame: Callable[[FrameAnalyticsResult], None] | None,
        injected_pipeline: AnalyticsPipeline | None,
    ) -> None:
        p_cfg = session.processing_config
        a_cfg = session.analytics_config

        pipeline = injected_pipeline or AnalyticsPipeline(
            config=a_cfg,
            model_manager=session.model_manager or self._model_manager,
            enable_tracking=p_cfg.enable_tracking,
            enable_entry_exit=p_cfg.enable_entry_exit,
            enable_occupancy=p_cfg.enable_occupancy,
            enable_queue=p_cfg.enable_queue,
            enable_single_zone=p_cfg.enable_single_zone,
            enable_multi_zone=p_cfg.enable_multi_zone,
            enable_heatmap=p_cfg.enable_heatmap,
            render_annotations=(
                p_cfg.render_annotations or p_cfg.save_annotated_video or p_cfg.save_heatmap
            ),
        )

        exporter = SessionExporter(
            session_id=session.session_id,
            outputs_root=session.outputs_root,
        )
        video_writer: AnnotatedVideoWriter | None = None
        annotated_video_path: Path | None = None
        start_wall = time.monotonic()

        with session._lock:
            session.status = "running"
            session.started_at = _utc_now_iso()
            session.finished_at = None
            session.processed_frames = 0
            session.frames_read = 0
            session.error_message = None

        try:
            session.source.open()
            metadata = session.source.get_metadata()
            with session._lock:
                session.source_info = metadata
                session.total_frames = None if metadata.is_live else metadata.frame_count

            if p_cfg.save_annotated_video:
                annotated_video_path = exporter.session_dir / "annotated.mp4"
                effective_fps = (metadata.fps / float(p_cfg.frame_stride)) if metadata.fps > 0 else 30.0
                video_writer = AnnotatedVideoWriter(
                    output_path=annotated_video_path,
                    fps=effective_fps,
                    preferred_codecs=p_cfg.preferred_video_codecs,
                )

            while not session._stop_requested.is_set():
                if p_cfg.max_frames is not None and session.processed_frames >= p_cfg.max_frames:
                    break

                packet = session.source.read()
                if packet is None:
                    break

                with session._lock:
                    session.frames_read += 1

                if (packet.frame_info.frame_index - 1) % p_cfg.frame_stride != 0:
                    continue

                processed_ref = resize_preserving_aspect_ratio(packet.frame, a_cfg.processing_size)
                result = pipeline.process_frame(
                    frame=packet.frame,
                    frame_index=packet.frame_info.frame_index,
                    timestamp_sec=packet.frame_info.timestamp_sec,
                    source_fps=packet.frame_info.source_fps,
                )
                exporter.record_frame(result, reference_frame=processed_ref)

                if video_writer is not None and result.annotated_frame is not None:
                    video_writer.write(result.annotated_frame)

                elapsed = max(1e-6, time.monotonic() - start_wall)
                with session._lock:
                    session.processed_frames += 1
                    session.processing_fps = session.processed_frames / elapsed

                if on_frame is not None:
                    on_frame(result)

            with session._lock:
                if session._cancel_requested.is_set():
                    session.status = "cancelled"
                elif session._stop_requested.is_set():
                    session.status = "stopped"
                else:
                    session.status = "completed"

        except Exception as exc:
            safe_err = sanitize_error_message(str(exc))
            logger.exception("Session %s failed: %s", session.session_id, safe_err)
            with session._lock:
                session.status = "failed"
                session.error_message = safe_err
        finally:
            if video_writer is not None:
                video_writer.close()
            try:
                session.source.release()
            except Exception as release_exc:
                logger.warning("Error releasing source for session %s: %s", session.session_id, release_exc)

            elapsed = max(1e-6, time.monotonic() - start_wall)
            with session._lock:
                session.finished_at = _utc_now_iso()
                if session.processed_frames > 0:
                    session.processing_fps = session.processed_frames / elapsed
                final_status = session.status
                metadata_snap = session.source_info
                total_frames_snap = session.total_frames
                processed_snap = session.processed_frames
                fps_snap = session.processing_fps
                started_snap = session.started_at
                finished_snap = session.finished_at
                err_snap = session.error_message

            try:
                outputs = exporter.export(
                    status=final_status,
                    started_at=started_snap,
                    finished_at=finished_snap,
                    processed_frames=processed_snap,
                    total_frames=total_frames_snap,
                    processing_fps=fps_snap,
                    metadata=metadata_snap,
                    processing_config=p_cfg,
                    heatmap_generator=pipeline.heatmap_generator,
                    annotated_video_path=(
                        annotated_video_path
                        if (video_writer is not None and video_writer.frames_written > 0)
                        else None
                    ),
                    video_codec=video_writer.codec_used if video_writer is not None else None,
                    browser_compatible_video=(
                        video_writer.browser_compatible if video_writer is not None else False
                    ),
                    error_message=err_snap,
                )
                with session._lock:
                    session.outputs = outputs
            except Exception as export_exc:
                logger.warning("Export failed for session %s: %s", session.session_id, export_exc)
            finally:
                session._done_event.set()
