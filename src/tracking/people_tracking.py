"""Session-isolated ByteTrack people tracker decoupled from YOLO model loading."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
from ultralytics.trackers.byte_tracker import BYTETracker, STrack

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, PathConfig, TrackerConfig
from ..core.schemas import BoundingBox, DetectionResult, FrameInfo, TrackedPerson, TrackingResult
from ..detection.person_detection import PersonDetector
from ..utils.logging_config import get_logger

logger = get_logger(__name__)


class _DetectionResultsAdapter:
    """Minimal Results.boxes-compatible adapter consumed by Ultralytics BYTETracker."""

    def __init__(self, xywh: np.ndarray, conf: np.ndarray, cls: np.ndarray) -> None:
        self.xywh = xywh
        self.conf = conf
        self.cls = cls

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, mask: np.ndarray) -> _DetectionResultsAdapter:
        return _DetectionResultsAdapter(
            xywh=self.xywh[mask],
            conf=self.conf[mask],
            cls=self.cls[mask],
        )


def _create_isolated_strack_class() -> type[STrack]:
    """Create a session-scoped STrack subclass with an independent ID counter.

    Ultralytics BaseTrack stores `_count` on the BaseTrack class itself and
    calls `BaseTrack.reset_id()` during BYTETracker.__init__. Creating a fresh
    subclass per tracker instance ensures multiple concurrent sessions never
    overwrite or collide on track IDs.
    """

    class _SessionSTrack(STrack):
        _session_count: int = 0

        @staticmethod
        def next_id() -> int:
            _SessionSTrack._session_count += 1
            return _SessionSTrack._session_count

        @staticmethod
        def reset_id() -> None:
            _SessionSTrack._session_count = 0

    return _SessionSTrack


class _IsolatedBYTETracker(BYTETracker):
    """BYTETracker subclass bound to a session-private STrack class."""

    def __init__(self, args: SimpleNamespace) -> None:
        self.track_class = _create_isolated_strack_class()
        super().__init__(args)

    def reset_id(self) -> None:
        self.track_class.reset_id()


class PeopleTracker:
    """Tracks detected people across frames using an isolated ByteTrack instance."""

    def __init__(self, config: TrackerConfig | None = None) -> None:
        self.config = config or TrackerConfig()
        self._tracker = self._build_tracker()

    def _build_tracker(self) -> _IsolatedBYTETracker:
        args = SimpleNamespace(
            tracker_type=self.config.tracker_type,
            track_high_thresh=self.config.track_high_thresh,
            track_low_thresh=self.config.track_low_thresh,
            new_track_thresh=self.config.new_track_thresh,
            track_buffer=self.config.track_buffer,
            match_thresh=self.config.match_thresh,
            fuse_score=self.config.fuse_score,
        )
        return _IsolatedBYTETracker(args)

    def reset(self) -> None:
        """Reset all tracking state for a fresh sequence without affecting other instances."""
        self._tracker.reset()

    def update(
        self,
        detections: DetectionResult,
        frame: np.ndarray | None = None,
    ) -> TrackingResult:
        """Update ByteTrack state with detections from one frame and return TrackingResult."""
        xywh, conf, cls = detections.to_arrays()
        adapter = _DetectionResultsAdapter(xywh=xywh, conf=conf, cls=cls)
        tracked_array = self._tracker.update(adapter, img=frame)

        tracks: list[TrackedPerson] = []
        if tracked_array is not None and len(tracked_array) > 0:
            for row in tracked_array:
                # STrack.result format: [x1, y1, x2, y2, track_id, score, cls, idx]
                x1, y1, x2, y2, track_id, score, cls_id = row[:7]
                tracks.append(
                    TrackedPerson(
                        track_id=int(track_id),
                        bbox=BoundingBox(x1=float(x1), y1=float(y1), x2=float(x2), y2=float(y2)),
                        confidence=float(score),
                        class_id=int(cls_id),
                        class_name="person",
                    )
                )

        return TrackingResult(frame_info=detections.frame_info, tracks=tracks)

    @staticmethod
    def draw_tracks(frame: np.ndarray, result: TrackingResult) -> np.ndarray:
        """Draw tracked person bounding boxes and IDs onto a copy of frame."""
        annotated = frame.copy()
        for track in result.tracks:
            x1, y1, x2, y2 = (
                int(track.bbox.x1),
                int(track.bbox.y1),
                int(track.bbox.x2),
                int(track.bbox.y2),
            )
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 165, 0), 2)
            label = f"ID {track.track_id} ({track.confidence:.2f})"
            cv2.putText(
                annotated,
                label,
                (x1, max(15, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 165, 0),
                2,
            )
        return annotated


def run_demo(video_path: str | None = None, model_name: str = "yolov8n.pt") -> None:
    """Interactive demo preserving people_tracking.py behavior with explicit ByteTrack."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name=model_name, conf_threshold=0.25))
    tracker = PeopleTracker(TrackerConfig())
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
            annotated = tracker.draw_tracks(resized, tracks)
            cv2.imshow("People Tracking (ByteTrack)", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
