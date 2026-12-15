"""Queue analytics with video-timestamp wait times and occlusion grace periods."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, PathConfig, QueueConfig, TrackerConfig
from ..core.schemas import FrameInfo, QueueResult, TrackingResult
from ..detection.person_detection import PersonDetector
from ..tracking.people_tracking import PeopleTracker
from ..utils.logging_config import get_logger
from ..utils.update_metrics import update_queue
from .zone_analytics import point_in_zone, resolve_zone_points

logger = get_logger(__name__)


@dataclass
class _QueueMember:
    entry_time_sec: float
    last_seen_in_zone_sec: float


class QueueAnalyzer:
    """Tracks queue membership and wait times inside a configurable queue zone.

    Fixes over the legacy script:
      - Uses video timestamps (`FrameInfo.timestamp_sec`) rather than `time.time()`.
      - Evaluates member eviction on every frame, including frames with 0 detections.
      - Applies a configurable `grace_period_sec` so brief occlusions or 1-frame
        tracker drops do not prematurely evict members or reset their entry time.
      - Caps stored completed wait times with a bounded deque.
    """

    def __init__(self, config: QueueConfig | None = None) -> None:
        self.config = config or QueueConfig()
        self._members: dict[int, _QueueMember] = {}
        self._completed_waits: deque[float] = deque(maxlen=self.config.max_completed_waits)
        self._total_completed_count: int = 0

    def reset(self) -> None:
        """Clear active queue members and wait-time history."""
        self._members.clear()
        self._completed_waits.clear()
        self._total_completed_count = 0

    def update(self, tracking_result: TrackingResult) -> QueueResult:
        """Update queue state for one frame using shared tracking results."""
        info = tracking_result.frame_info
        ts = info.timestamp_sec
        zone = self.config.zone
        current_zone_ids: set[int] = set()

        for track in tracking_result.tracks:
            px, py = track.bbox.reference_point(zone.point_mode)
            if point_in_zone(px, py, zone, info.width, info.height):
                current_zone_ids.add(track.track_id)
                member = self._members.get(track.track_id)
                if member is None:
                    self._members[track.track_id] = _QueueMember(
                        entry_time_sec=ts,
                        last_seen_in_zone_sec=ts,
                    )
                else:
                    member.last_seen_in_zone_sec = ts

        # Always evaluate eviction even when no people are detected in the frame.
        newly_completed: list[float] = []
        leaving_ids: list[int] = []

        for track_id, member in self._members.items():
            if track_id in current_zone_ids:
                continue
            missing_duration = ts - member.last_seen_in_zone_sec
            if missing_duration > self.config.grace_period_sec:
                wait_time = max(0.0, member.last_seen_in_zone_sec - member.entry_time_sec)
                if wait_time >= self.config.min_wait_sec:
                    self._completed_waits.append(wait_time)
                    self._total_completed_count += 1
                    newly_completed.append(wait_time)
                leaving_ids.append(track_id)

        for track_id in leaving_ids:
            del self._members[track_id]

        avg_wait = (
            sum(self._completed_waits) / len(self._completed_waits)
            if self._completed_waits
            else None
        )

        return QueueResult(
            frame_info=info,
            queue_size=len(self._members),
            avg_wait_sec=avg_wait,
            completed_count=self._total_completed_count,
            active_track_ids=sorted(self._members.keys()),
            newly_completed_waits_sec=newly_completed,
        )

    def persist(self, result: QueueResult, output_dir: str | None = None) -> None:
        """Persist current queue size and average wait time to queue.csv."""
        update_queue(result.queue_size, round(result.avg_wait_sec, 1) if result.avg_wait_sec is not None else 0.0, output_dir=output_dir)

    def draw(
        self,
        frame: np.ndarray,
        result: QueueResult,
        tracking_result: TrackingResult | None = None,
    ) -> np.ndarray:
        """Draw queue zone, member markers, queue size, and average wait time."""
        annotated = frame.copy()
        h, w = annotated.shape[:2]
        zone = self.config.zone
        pts = resolve_zone_points(zone, w, h)

        if zone.zone_type == "rect":
            (x1, y1), (x2, y2) = pts[0], pts[1]
            cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (255, 0, 0), 3)
        else:
            poly = np.asarray(pts, dtype=np.int32).reshape((-1, 1, 2))
            cv2.polylines(annotated, [poly], isClosed=True, color=(255, 0, 0), thickness=3)

        if tracking_result is not None:
            for track in tracking_result.tracks:
                px, py = track.bbox.reference_point(zone.point_mode)
                inside = point_in_zone(px, py, zone, w, h)
                color = (0, 255, 0) if inside else (0, 0, 255)
                cv2.circle(annotated, (int(px), int(py)), 6, color, -1)

        cv2.putText(
            annotated,
            f"Queue Size: {result.queue_size}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2,
        )
        cv2.putText(
            annotated,
            f"Avg Wait: {result.avg_wait_sec:.1f}s" if result.avg_wait_sec is not None else "Avg Wait: —",
            (20, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 255),
            2,
        )
        return annotated


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving queue_detection.py behavior."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.20))
    tracker = PeopleTracker(TrackerConfig())
    analyzer = QueueAnalyzer(QueueConfig())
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
            q_result = analyzer.update(tracks)
            annotated = tracker.draw_tracks(resized, tracks)
            annotated = analyzer.draw(annotated, q_result, tracks)
            cv2.imshow("Queue Detection", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
