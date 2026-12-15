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
from ..analytics.zone_analytics import ZoneAnalyzer, point_in_zone, resolve_zone_points
from ..config.settings import AnalyticsConfig, resolve_project_path
from ..detection.person_detection import PersonDetector
from ..tracking.entry_exit_counter import EntryExitCounter
from ..tracking.people_tracking import PeopleTracker
from ..utils.logging_config import get_logger
from .model_manager import ModelManager, get_default_model_manager
from .schemas import FrameAnalyticsResult, FrameInfo

logger = get_logger(__name__)


def resize_preserving_aspect_ratio(
    frame: np.ndarray,
    target_size: tuple[int, int] | None,
) -> np.ndarray:
    """Resize frame to fit within target_size (max_w, max_h) while preserving aspect ratio."""
    if target_size is None:
        return frame
    max_w, max_h = target_size
    if max_w <= 0 or max_h <= 0:
        return frame
    h, w = frame.shape[:2]
    if w <= max_w and h <= max_h and (w == max_w or h == max_h):
        return frame
    scale = min(max_w / float(w), max_h / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    if (new_w, new_h) == (w, h):
        return frame
    return cv2.resize(frame, (new_w, new_h))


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
        preserve_aspect_ratio: bool = True,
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
        self.preserve_aspect_ratio = preserve_aspect_ratio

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

    def _prepare_frame(self, frame: np.ndarray) -> np.ndarray:
        if self.preserve_aspect_ratio:
            return resize_preserving_aspect_ratio(frame, self.config.processing_size)
        target_w, target_h = self.config.processing_size
        if frame.shape[1] != target_w or frame.shape[0] != target_h:
            return cv2.resize(frame, (target_w, target_h))
        return frame

    def _render_combined_annotations(self, processed: np.ndarray, result: FrameAnalyticsResult) -> np.ndarray:
        annotated = (
            result.heatmap.overlay_frame.copy()
            if (result.heatmap is not None and result.heatmap.overlay_frame is not None)
            else processed.copy()
        )
        h, w = annotated.shape[:2]

        # Draw multi-zone boundaries subtly
        if self.multi_zone_analyzer is not None and result.multi_zone is not None:
            for zone in self.multi_zone_analyzer.zones:
                pts = resolve_zone_points(zone, w, h)
                if zone.zone_type == "rect":
                    (x1, y1), (x2, y2) = pts[0], pts[1]
                    cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (180, 180, 0), 1)
                else:
                    poly = np.asarray(pts, dtype=np.int32).reshape((-1, 1, 2))
                    cv2.polylines(annotated, [poly], isClosed=True, color=(180, 180, 0), thickness=1)

        # Draw single/queue zone geometry
        if self.queue_analyzer is not None:
            q_zone = self.queue_analyzer.config.zone
            q_pts = resolve_zone_points(q_zone, w, h)
            if q_zone.zone_type == "rect":
                cv2.rectangle(
                    annotated,
                    (int(q_pts[0][0]), int(q_pts[0][1])),
                    (int(q_pts[1][0]), int(q_pts[1][1])),
                    (255, 0, 0),
                    2,
                )

        # Draw counting line
        if self.entry_exit_counter is not None:
            lx1, ly1, lx2, ly2 = self.entry_exit_counter._resolve_line_endpoints(w, h)
            cv2.line(annotated, (int(lx1), int(ly1)), (int(lx2), int(ly2)), (0, 255, 255), 2)

        # Draw tracked IDs and boxes (or detections)
        if result.tracks is not None:
            annotated = self.tracker.draw_tracks(annotated, result.tracks)
            if self.queue_analyzer is not None:
                q_zone = self.queue_analyzer.config.zone
                for track in result.tracks.tracks:
                    px, py = track.bbox.reference_point(q_zone.point_mode)
                    inside = point_in_zone(px, py, q_zone, w, h)
                    cv2.circle(annotated, (int(px), int(py)), 4, (0, 255, 0) if inside else (0, 0, 255), -1)
        else:
            annotated = self.detector.draw_detections(annotated, result.detections)

        # Non-overlapping HUD lines
        hud_lines: list[tuple[str, tuple[int, int, int]]] = []
        if result.occupancy is not None:
            hud_lines.append((f"Occupancy: {result.occupancy.occupancy}", (0, 255, 0)))
        if result.entry_exit is not None:
            hud_lines.append(
                (f"In: {result.entry_exit.entered_total}  Out: {result.entry_exit.exited_total}", (0, 255, 255))
            )
        if result.queue is not None:
            hud_lines.append(
                (f"Queue: {result.queue.queue_size}  AvgWait: {result.queue.avg_wait_sec:.1f}s" if result.queue.avg_wait_sec is not None else f"Queue: {result.queue.queue_size}  AvgWait: —", (255, 200, 0))
            )
        if result.multi_zone is not None:
            zones_str = " ".join(f"{k[0].upper()}:{v}" for k, v in result.multi_zone.zone_counts.items())
            hud_lines.append((zones_str, (200, 255, 200)))

        for idx, (text, color) in enumerate(hud_lines):
            y_pos = 26 + idx * 24
            cv2.putText(annotated, text, (12, y_pos), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        return annotated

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

        processed = self._prepare_frame(frame)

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

        result = FrameAnalyticsResult(
            frame_info=info,
            detections=detections,
            tracks=tracks,
            entry_exit=entry_exit_res,
            occupancy=occupancy_res,
            queue=queue_res,
            single_zone=zone_res,
            multi_zone=multi_zone_res,
            heatmap=heatmap_res,
            annotated_frame=None,
        )

        if self.render_annotations:
            result.annotated_frame = self._render_combined_annotations(processed, result)

        return result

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
