"""Directional line-crossing entry/exit counter with hysteresis and bounded history."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, LineConfig, PathConfig, TrackerConfig
from ..core.schemas import CrossingEvent, EntryExitResult, FrameInfo, TrackingResult
from ..detection.person_detection import PersonDetector
from ..tracking.people_tracking import PeopleTracker
from ..utils.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class _TrackLineState:
    confirmed_side: Literal[-1, 1] | None
    last_seen_frame: int
    last_point: tuple[float, float]


class EntryExitCounter:
    """Counts directional crossings over a configurable line segment.

    For a vertical top-to-bottom line `(line_x, 0) -> (line_x, H)`:
      - Negative side (`-1`): left of line (`x < line_x`)
      - Positive side (`+1`): right of line (`x > line_x`)
      - `-1 -> +1` increments `entered`, `+1 -> -1` increments `exited`.

    Features:
      - Hysteresis deadband prevents jitter-induced double counts near the line.
      - Exact boundary positions (`dist == 0`) preserve the prior confirmed side
        so crossings are neither missed nor falsely triggered.
      - Tracks can cross repeatedly in alternating directions (enter then exit).
      - Stale track state is bounded by `history_ttl_frames` and `max_history`.
    """

    def __init__(self, config: LineConfig | None = None) -> None:
        self.config = config or LineConfig()
        self.entered: int = 0
        self.exited: int = 0
        self._states: dict[int, _TrackLineState] = {}

    def reset(self) -> None:
        """Reset counters and per-track history."""
        self.entered = 0
        self.exited = 0
        self._states.clear()

    def _resolve_line_endpoints(self, width: int, height: int) -> tuple[float, float, float, float]:
        if self.config.normalized:
            return (
                self.config.x1 * width,
                self.config.y1 * height,
                self.config.x2 * width,
                self.config.y2 * height,
            )
        return (self.config.x1, self.config.y1, self.config.x2, self.config.y2)

    @staticmethod
    def _signed_distance_and_projection(
        px: float,
        py: float,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
    ) -> tuple[float, float]:
        """Compute signed perpendicular distance and normalized segment projection t."""
        dx = x2 - x1
        dy = y2 - y1
        length_sq = dx * dx + dy * dy
        if length_sq <= 1e-12:
            raise ValueError("Counting line endpoints must be distinct.")
        length = math.sqrt(length_sq)
        # Positive on right side of directed vector (x1,y1)->(x2,y2) in image coords (y down).
        signed_dist = (dy * (px - x1) - dx * (py - y1)) / length
        proj_t = ((px - x1) * dx + (py - y1) * dy) / length_sq
        return signed_dist, proj_t

    def _classify_side(self, signed_dist: float) -> Literal[-1, 1] | None:
        hysteresis = max(0.0, self.config.hysteresis_px)
        if hysteresis == 0.0:
            if signed_dist < 0.0:
                return -1
            if signed_dist > 0.0:
                return 1
            return None
        if signed_dist < -hysteresis:
            return -1
        if signed_dist > hysteresis:
            return 1
        return None

    def _prune_history(self, current_frame: int) -> None:
        ttl = self.config.history_ttl_frames
        if ttl > 0:
            expired = [
                tid
                for tid, state in self._states.items()
                if (current_frame - state.last_seen_frame) > ttl
            ]
            for tid in expired:
                del self._states[tid]

        max_hist = self.config.max_history
        if max_hist > 0 and len(self._states) > max_hist:
            overflow = len(self._states) - max_hist
            oldest_ids = sorted(self._states, key=lambda tid: self._states[tid].last_seen_frame)[:overflow]
            for tid in oldest_ids:
                del self._states[tid]

    def update(self, tracking_result: TrackingResult) -> EntryExitResult:
        """Process tracked people for one frame and return updated entry/exit counts."""
        info = tracking_result.frame_info
        x1, y1, x2, y2 = self._resolve_line_endpoints(info.width, info.height)
        new_events: list[CrossingEvent] = []

        for track in tracking_result.tracks:
            px, py = track.bbox.center
            signed_dist, proj_t = self._signed_distance_and_projection(px, py, x1, y1, x2, y2)
            observed_side = self._classify_side(signed_dist)

            state = self._states.get(track.track_id)
            if state is None:
                self._states[track.track_id] = _TrackLineState(
                    confirmed_side=observed_side,
                    last_seen_frame=info.frame_index,
                    last_point=(px, py),
                )
                continue

            prev_px, prev_py = state.last_point
            state.last_seen_frame = info.frame_index
            state.last_point = (px, py)

            if observed_side is None:
                # Inside deadband or directly on boundary: preserve confirmed_side.
                continue

            if state.confirmed_side is None:
                state.confirmed_side = observed_side
                continue

            if observed_side != state.confirmed_side:
                within_segment = True
                if self.config.check_segment_bounds:
                    _, prev_t = self._signed_distance_and_projection(prev_px, prev_py, x1, y1, x2, y2)
                    within_segment = (0.0 <= proj_t <= 1.0) or (0.0 <= prev_t <= 1.0)

                if within_segment:
                    if state.confirmed_side == -1 and observed_side == 1:
                        self.entered += 1
                        new_events.append(
                            CrossingEvent(
                                track_id=track.track_id,
                                direction="enter",
                                timestamp_sec=info.timestamp_sec,
                                frame_index=info.frame_index,
                            )
                        )
                    elif state.confirmed_side == 1 and observed_side == -1:
                        self.exited += 1
                        new_events.append(
                            CrossingEvent(
                                track_id=track.track_id,
                                direction="exit",
                                timestamp_sec=info.timestamp_sec,
                                frame_index=info.frame_index,
                            )
                        )
                # Always update confirmed side once outside the opposite hysteresis boundary.
                state.confirmed_side = observed_side

        self._prune_history(info.frame_index)

        return EntryExitResult(
            frame_info=info,
            entered_total=self.entered,
            exited_total=self.exited,
            net_count=self.entered - self.exited,
            new_events=new_events,
        )

    @property
    def tracked_history_size(self) -> int:
        """Number of active track states retained in memory."""
        return len(self._states)

    def draw(self, frame: np.ndarray, result: EntryExitResult) -> np.ndarray:
        """Draw the counting line and entry/exit overlay onto a copy of frame."""
        annotated = frame.copy()
        h, w = annotated.shape[:2]
        lx1, ly1, lx2, ly2 = self._resolve_line_endpoints(w, h)
        cv2.line(annotated, (int(lx1), int(ly1)), (int(lx2), int(ly2)), (0, 255, 255), 3)
        cv2.putText(
            annotated,
            f"Entered: {result.entered_total}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2,
        )
        cv2.putText(
            annotated,
            f"Exited: {result.exited_total}",
            (20, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 0, 255),
            2,
        )
        return annotated


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving entry_exit_counter.py behavior."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.20))
    tracker = PeopleTracker(TrackerConfig())
    counter = EntryExitCounter(LineConfig())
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
            entry_exit = counter.update(tracks)
            annotated = tracker.draw_tracks(resized, tracks)
            annotated = counter.draw(annotated, entry_exit)
            cv2.imshow("Entry Exit Counter", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
