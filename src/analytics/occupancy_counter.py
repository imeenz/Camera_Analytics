"""Occupancy analytics with temporal smoothing, proper CSV headers, and frame annotation."""

from __future__ import annotations

from collections import deque
import statistics

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, PathConfig
from ..core.schemas import DetectionResult, FrameInfo, OccupancyResult, TrackingResult
from ..detection.person_detection import PersonDetector
from ..utils.logging_config import get_logger
from ..utils.update_metrics import (
    append_occupancy_history,
    save_annotated_image,
    update_occupancy,
)

logger = get_logger(__name__)


class OccupancyAnalyzer:
    """Computes smoothed frame occupancy and change-driven history records."""

    def __init__(self, smoothing_window: int = 3) -> None:
        if smoothing_window < 1:
            raise ValueError("smoothing_window must be >= 1.")
        self.smoothing_window = smoothing_window
        self._window: deque[int] = deque(maxlen=smoothing_window)
        self._last_occupancy: int | None = None

    def reset(self) -> None:
        """Reset smoothing window and change-detection state."""
        self._window.clear()
        self._last_occupancy = None

    def update(self, input_result: DetectionResult | TrackingResult) -> OccupancyResult:
        """Compute raw and smoothed occupancy from shared detections or tracks."""
        if isinstance(input_result, TrackingResult):
            # Deduplicate by track_id defensively.
            raw_count = len({track.track_id for track in input_result.tracks})
        else:
            raw_count = input_result.count

        self._window.append(raw_count)
        if self.smoothing_window == 1 or len(self._window) == 1:
            occupancy = raw_count
        else:
            occupancy = int(round(statistics.median(self._window)))

        changed = occupancy != self._last_occupancy
        self._last_occupancy = occupancy

        return OccupancyResult(
            frame_info=input_result.frame_info,
            raw_count=raw_count,
            occupancy=occupancy,
            changed=changed,
        )

    @staticmethod
    def draw(frame: np.ndarray, result: OccupancyResult) -> np.ndarray:
        """Draw occupancy counter overlay onto a copy of frame."""
        annotated = frame.copy()
        cv2.putText(
            annotated,
            f"Occupancy: {result.occupancy}",
            (20, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (0, 255, 0),
            2,
        )
        return annotated

    def persist(
        self,
        result: OccupancyResult,
        annotated_frame: np.ndarray | None = None,
        output_dir: str | None = None,
    ) -> None:
        """Persist current occupancy CSV, historical CSV on change, and annotated image."""
        update_occupancy(result.occupancy, output_dir=output_dir)
        if result.changed:
            append_occupancy_history(
                video_time_sec=result.frame_info.timestamp_sec,
                occupancy=result.occupancy,
                output_dir=output_dir,
            )
        if annotated_frame is not None:
            # Ensure saved image carries the occupancy overlay if caller passed raw frame.
            save_annotated_image("live_camera.jpg", annotated_frame, output_dir=output_dir)


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving occupancy_counter.py behavior with fixed CSV/image output."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.25))
    analyzer = OccupancyAnalyzer(smoothing_window=3)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_index = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                logger.info("Video ended.")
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
            occ_result = analyzer.update(detections)
            annotated = detector.draw_detections(resized, detections)
            annotated = analyzer.draw(annotated, occ_result)
            analyzer.persist(occ_result, annotated_frame=annotated)

            cv2.imshow("Occupancy Counter", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
