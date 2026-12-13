"""Zone geometry utilities and configurable single-zone analytics."""

from __future__ import annotations

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, PathConfig, TrackerConfig, ZoneConfig
from ..core.schemas import DetectionResult, FrameInfo, TrackingResult, ZoneResult
from ..detection.person_detection import PersonDetector
from ..tracking.people_tracking import PeopleTracker
from ..utils.logging_config import get_logger

logger = get_logger(__name__)


def resolve_zone_points(
    zone: ZoneConfig,
    width: int,
    height: int,
) -> list[tuple[float, float]]:
    """Convert zone coordinates into pixel coordinates for the given frame size."""
    if zone.normalized:
        return [(px * width, py * height) for px, py in zone.points]
    return [(float(px), float(py)) for px, py in zone.points]


def point_in_zone(
    px: float,
    py: float,
    zone: ZoneConfig,
    width: int,
    height: int,
) -> bool:
    """Return True if pixel point (px, py) lies inside (or on boundary of) zone."""
    pts = resolve_zone_points(zone, width, height)
    if zone.zone_type == "rect":
        (x1, y1), (x2, y2) = pts[0], pts[1]
        min_x, max_x = min(x1, x2), max(x1, x2)
        min_y, max_y = min(y1, y2), max(y1, y2)
        return min_x <= px <= max_x and min_y <= py <= max_y

    contour = np.asarray(pts, dtype=np.float32).reshape((-1, 1, 2))
    return cv2.pointPolygonTest(contour, (float(px), float(py)), False) >= 0


class ZoneAnalyzer:
    """Evaluates person occupancy inside a single configurable rectangular/polygon zone."""

    def __init__(self, zone: ZoneConfig | None = None) -> None:
        self.zone = zone or ZoneConfig(
            name="Checkout Zone",
            zone_type="rect",
            points=((220.0, 120.0), (500.0, 320.0)),
            normalized=False,
        )

    def update(self, input_result: TrackingResult | DetectionResult) -> ZoneResult:
        """Count people currently inside the configured zone."""
        info = input_result.frame_info
        inside_ids: list[int] = []
        count = 0

        if isinstance(input_result, TrackingResult):
            for track in input_result.tracks:
                px, py = track.bbox.reference_point(self.zone.point_mode)
                if point_in_zone(px, py, self.zone, info.width, info.height):
                    count += 1
                    inside_ids.append(track.track_id)
        else:
            for det in input_result.detections:
                px, py = det.bbox.reference_point(self.zone.point_mode)
                if point_in_zone(px, py, self.zone, info.width, info.height):
                    count += 1

        return ZoneResult(
            frame_info=info,
            zone_name=self.zone.name,
            count=count,
            track_ids=inside_ids,
        )

    def draw(
        self,
        frame: np.ndarray,
        result: ZoneResult,
        input_result: TrackingResult | DetectionResult | None = None,
    ) -> np.ndarray:
        """Render the zone boundary, person markers, and zone count onto a copy of frame."""
        annotated = frame.copy()
        h, w = annotated.shape[:2]
        pts = resolve_zone_points(self.zone, w, h)

        if self.zone.zone_type == "rect":
            (x1, y1), (x2, y2) = pts[0], pts[1]
            cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (255, 0, 0), 3)
            label_pos = (int(min(x1, x2)), max(20, int(min(y1, y2)) - 10))
        else:
            poly = np.asarray(pts, dtype=np.int32).reshape((-1, 1, 2))
            cv2.polylines(annotated, [poly], isClosed=True, color=(255, 0, 0), thickness=3)
            label_pos = (int(pts[0][0]), max(20, int(pts[0][1]) - 10))

        if input_result is not None:
            items = (
                input_result.tracks
                if isinstance(input_result, TrackingResult)
                else input_result.detections
            )
            for item in items:
                px, py = item.bbox.reference_point(self.zone.point_mode)
                inside = point_in_zone(px, py, self.zone, w, h)
                color = (0, 255, 0) if inside else (0, 0, 255)
                cv2.circle(annotated, (int(px), int(py)), 6, color, -1)

        cv2.putText(
            annotated,
            self.zone.name,
            label_pos,
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 0, 0),
            2,
        )
        cv2.putText(
            annotated,
            f"People In Zone: {result.count}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (0, 255, 0),
            2,
        )
        return annotated


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving zone_analytics.py behavior."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.20))
    tracker = PeopleTracker(TrackerConfig())
    analyzer = ZoneAnalyzer()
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
            tracks = tracker.update(detections, frame=resized)
            zone_res = analyzer.update(tracks)
            annotated = tracker.draw_tracks(resized, tracks)
            annotated = analyzer.draw(annotated, zone_res, tracks)
            cv2.imshow("Zone Analytics", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
