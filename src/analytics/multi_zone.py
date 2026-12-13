"""Configurable multi-zone analytics decoupled from video display."""

from __future__ import annotations

from typing import Sequence

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, AnalyticsConfig, DetectorConfig, PathConfig, ZoneConfig
from ..core.schemas import DetectionResult, FrameInfo, MultiZoneResult, TrackingResult
from ..detection.person_detection import PersonDetector
from ..utils.logging_config import get_logger
from ..utils.update_metrics import update_zones
from .zone_analytics import point_in_zone, resolve_zone_points

logger = get_logger(__name__)


class MultiZoneAnalyzer:
    """Computes person distribution across multiple configurable zones."""

    def __init__(
        self,
        zones: Sequence[ZoneConfig] | None = None,
        allow_overlap: bool = False,
    ) -> None:
        default_zones = AnalyticsConfig().multi_zones
        self.zones: tuple[ZoneConfig, ...] = tuple(zones) if zones is not None else default_zones
        if not self.zones:
            raise ValueError("MultiZoneAnalyzer requires at least one ZoneConfig.")
        self.allow_overlap = allow_overlap

    def update(self, input_result: TrackingResult | DetectionResult) -> MultiZoneResult:
        """Compute per-zone counts and (when tracked) track IDs."""
        info = input_result.frame_info
        zone_counts: dict[str, int] = {zone.name: 0 for zone in self.zones}
        zone_track_ids: dict[str, list[int]] = {zone.name: [] for zone in self.zones}

        if isinstance(input_result, TrackingResult):
            for track in input_result.tracks:
                for zone in self.zones:
                    px, py = track.bbox.reference_point(zone.point_mode)
                    if point_in_zone(px, py, zone, info.width, info.height):
                        zone_counts[zone.name] += 1
                        zone_track_ids[zone.name].append(track.track_id)
                        if not self.allow_overlap:
                            break
        else:
            for det in input_result.detections:
                for zone in self.zones:
                    px, py = det.bbox.reference_point(zone.point_mode)
                    if point_in_zone(px, py, zone, info.width, info.height):
                        zone_counts[zone.name] += 1
                        if not self.allow_overlap:
                            break

        return MultiZoneResult(
            frame_info=info,
            zone_counts=zone_counts,
            zone_track_ids=zone_track_ids,
        )

    def persist(self, result: MultiZoneResult, output_dir: str | None = None) -> None:
        """Persist current zone counts to zones.csv."""
        update_zones(result.zone_counts, output_dir=output_dir)

    def draw(self, frame: np.ndarray, result: MultiZoneResult) -> np.ndarray:
        """Render configured zones and their counts onto a copy of frame."""
        annotated = frame.copy()
        h, w = annotated.shape[:2]

        for idx, zone in enumerate(self.zones):
            pts = resolve_zone_points(zone, w, h)
            if zone.zone_type == "rect":
                (x1, y1), (x2, y2) = pts[0], pts[1]
                cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 255), 2)
                tx = int(min(x1, x2)) + 10
                ty = max(30, int(min(y1, y2)) + 30)
            else:
                poly = np.asarray(pts, dtype=np.int32).reshape((-1, 1, 2))
                cv2.polylines(annotated, [poly], isClosed=True, color=(0, 255, 255), thickness=2)
                tx = int(pts[0][0]) + 10
                ty = max(30, int(pts[0][1]) + 30)

            count = result.zone_counts.get(zone.name, 0)
            cv2.putText(
                annotated,
                f"{zone.name}: {count}",
                (tx, ty + (idx * 0)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2,
            )
        return annotated


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving multi_zone.py behavior."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.25))
    analyzer = MultiZoneAnalyzer()
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_index = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frame_index += 1
            resized = cv2.resize(frame, DEFAULT_PROCESSING_SIZE)
            info = FrameInfo(
                frame_index=frame_index,
                timestamp_sec=frame_index / fps,
                width=resized.shape[1],
                height=resized.shape[0],
                source_fps=fps,
            )
            detections = detector.detect(resized, info)
            res = analyzer.update(detections)
            annotated = analyzer.draw(resized, res)
            cv2.imshow("Multi Zone Analytics", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
