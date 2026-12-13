"""Single-pass computer vision and analytics pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

from ..analytics.heatmap import HeatmapGenerator
from ..analytics.multi_zone import MultiZoneAnalyzer
from ..analytics.occupancy_counter import OccupancyAnalyzer
from ..analytics.queue_detection import QueueAnalyzer
from ..analytics.zone_analytics import ZoneAnalyzer
from ..config.settings import AnalyticsConfig, resolve_project_path
from ..detection.person_detection import PersonDetector
from ..tracking.entry_exit_counter import EntryExitCounter
from ..tracking.people_tracking import PeopleTracker
from ..utils.logging_config import get_logger
from .model_manager import ModelManager, get_default_model_manager
from .schemas import FrameAnalyticsResult, FrameInfo

logger = get_logger(__name__)


class AnalyticsPipeline:
    """Runs detection, ByteTrack tracking, and analytics once per frame.

    Each pipeline owns isolated tracker and analytics state while sharing
    stateless YOLO model weights via ModelManager.
    """

    def __init__(
        self,
        config: AnalyticsConfig | None = None,
        model_manager: ModelManager | None = None,
        detector: PersonDetector | None = None,
        tracker: PeopleTracker | None = None,
        enable_tracking: bool = True,
        enable_entry_exit: bool = True,
        enable_occupancy: bool = True,
        enable_queue: bool = True,
        enable_single_zone: bool = True,
        enable_multi_zone: bool = True,
        enable_heatmap: bool = True,
        render_annotations: bool = False,
    ) -> None:
        self.config = config or AnalyticsConfig()
        manager = model_manager or get_default_model_manager()

        self.detector = detector or PersonDetector(
            config=self.config.detector,
            model_manager=manager,
        )
        self.enable_tracking = enable_tracking or enable_entry_exit or enable_queue
        self.tracker = tracker or PeopleTracker(config=self.config.tracker)

        self.entry_exit_counter = EntryExitCounter(self.config.counting_line) if enable_entry_exit else None
        self.occupancy_analyzer = (
            OccupancyAnalyzer(smoothing_window=self.config.occupancy_smoothing_window)
            if enable_occupancy
            else None
        )
        self.queue_analyzer = QueueAnalyzer(self.config.queue) if enable_queue else None
        self.zone_analyzer = ZoneAnalyzer(self.config.single_zone) if enable_single_zone else None
        self.multi_zone_analyzer = MultiZoneAnalyzer(self.config.multi_zones) if enable_multi_zone else None
        self.heatmap_generator = HeatmapGenerator(self.config.heatmap) if enable_heatmap else None
        self.render_annotations = render_annotations

    def reset(self) -> None:
        """Reset all stateful tracking and analytics accumulators."""
        if self.tracker is not None:
            self.tracker.reset()
        if self.entry_exit_counter is not None:
            self.entry_exit_counter.reset()
        if self.occupancy_analyzer is not None:
            self.occupancy_analyzer.reset()
        if self.queue_analyzer is not None:
            self.queue_analyzer.reset()
        if self.heatmap_generator is not None:
            self.heatmap_generator.reset()

    def process_frame(
        self,
        frame: np.ndarray,
        frame_index: int,
        timestamp_sec: float,
        source_fps: float = 30.0,
    ) -> FrameAnalyticsResult:
        """Process a single BGR frame through detection, tracking, and enabled analytics."""
        if frame is None or frame.size == 0:
            raise ValueError("Cannot process an empty or None frame.")

        target_w, target_h = self.config.processing_size
        if frame.shape[1] != target_w or frame.shape[0] != target_h:
            processed = cv2.resize(frame, (target_w, target_h))
        else:
            processed = frame

        info = FrameInfo(
            frame_index=frame_index,
            timestamp_sec=float(timestamp_sec),
            width=processed.shape[1],
            height=processed.shape[0],
            source_fps=float(source_fps),
        )

        detections = self.detector.detect(processed, info)
        tracks = self.tracker.update(detections, frame=processed) if self.enable_tracking else None
        shared_input = tracks if tracks is not None else detections

        entry_exit_res = (
            self.entry_exit_counter.update(tracks)
            if (self.entry_exit_counter is not None and tracks is not None)
            else None
        )
        occupancy_res = (
            self.occupancy_analyzer.update(shared_input)
            if self.occupancy_analyzer is not None
            else None
        )
        queue_res = (
            self.queue_analyzer.update(tracks)
            if (self.queue_analyzer is not None and tracks is not None)
            else None
        )
        zone_res = (
            self.zone_analyzer.update(shared_input)
            if self.zone_analyzer is not None
            else None
        )
        multi_zone_res = (
            self.multi_zone_analyzer.update(shared_input)
            if self.multi_zone_analyzer is not None
            else None
        )
        heatmap_res = (
            self.heatmap_generator.update(
                shared_input,
                frame=processed if self.render_annotations else None,
            )
            if self.heatmap_generator is not None
            else None
        )

        annotated: np.ndarray | None = None
        if self.render_annotations:
            annotated = processed.copy()
            if heatmap_res is not None and heatmap_res.overlay_frame is not None:
                annotated = heatmap_res.overlay_frame
            if tracks is not None:
                annotated = self.tracker.draw_tracks(annotated, tracks)
            else:
                annotated = self.detector.draw_detections(annotated, detections)
            if entry_exit_res is not None and self.entry_exit_counter is not None:
                annotated = self.entry_exit_counter.draw(annotated, entry_exit_res)
            if queue_res is not None and self.queue_analyzer is not None:
                annotated = self.queue_analyzer.draw(annotated, queue_res, tracks)
            if occupancy_res is not None and self.occupancy_analyzer is not None:
                annotated = self.occupancy_analyzer.draw(annotated, occupancy_res)

        return FrameAnalyticsResult(
            frame_info=info,
            detections=detections,
            tracks=tracks,
            entry_exit=entry_exit_res,
            occupancy=occupancy_res,
            queue=queue_res,
            single_zone=zone_res,
            multi_zone=multi_zone_res,
            heatmap=heatmap_res,
            annotated_frame=annotated,
        )

    def iter_video_file(
        self,
        video_path: str | Path,
        max_frames: int | None = None,
        persist_metrics: bool = False,
        output_dir: str | Path | None = None,
    ) -> Iterator[FrameAnalyticsResult]:
        """Stream FrameAnalyticsResult objects for a video file without GUI windows."""
        resolved = resolve_project_path(video_path)
        cap = cv2.VideoCapture(str(resolved))
        if not cap.isOpened():
            raise FileNotFoundError(f"Could not open video file: {resolved}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_index = 0
        resolved_out = None if output_dir is None else str(output_dir)

        try:
            while True:
                if max_frames is not None and frame_index >= max_frames:
                    break
                ret, frame = cap.read()
                if not ret:
                    break

                frame_index += 1
                timestamp_sec = frame_index / fps
                result = self.process_frame(
                    frame=frame,
                    frame_index=frame_index,
                    timestamp_sec=timestamp_sec,
                    source_fps=fps,
                )

                if persist_metrics:
                    if result.occupancy is not None and self.occupancy_analyzer is not None:
                        self.occupancy_analyzer.persist(
                            result.occupancy,
                            annotated_frame=result.annotated_frame,
                            output_dir=resolved_out,
                        )
                    if result.queue is not None and self.queue_analyzer is not None:
                        self.queue_analyzer.persist(result.queue, output_dir=resolved_out)
                    if result.multi_zone is not None and self.multi_zone_analyzer is not None:
                        self.multi_zone_analyzer.persist(result.multi_zone, output_dir=resolved_out)
                    if result.heatmap is not None and self.heatmap_generator is not None:
                        self.heatmap_generator.persist(result.heatmap, output_dir=resolved_out)

                yield result
        finally:
            cap.release()
