"""Shared test helper builders and mock models (no GUI or YOLO weights required)."""

from __future__ import annotations

from typing import Iterable

import numpy as np

from src.core.schemas import (
    BoundingBox,
    Detection,
    DetectionResult,
    FrameInfo,
    TrackedPerson,
    TrackingResult,
)


def make_frame_info(
    frame_index: int = 1,
    timestamp_sec: float | None = None,
    width: int = 640,
    height: int = 360,
    fps: float = 30.0,
) -> FrameInfo:
    ts = (frame_index / fps) if timestamp_sec is None else timestamp_sec
    return FrameInfo(
        frame_index=frame_index,
        timestamp_sec=ts,
        width=width,
        height=height,
        source_fps=fps,
    )


def make_box_at_center(cx: float, cy: float, w: float = 40.0, h: float = 80.0) -> BoundingBox:
    return BoundingBox(
        x1=cx - w / 2.0,
        y1=cy - h / 2.0,
        x2=cx + w / 2.0,
        y2=cy + h / 2.0,
    )


def make_tracking_result(
    frame_index: int,
    tracks_spec: Iterable[tuple[int, float, float]],
    timestamp_sec: float | None = None,
    width: int = 640,
    height: int = 360,
) -> TrackingResult:
    info = make_frame_info(
        frame_index=frame_index,
        timestamp_sec=timestamp_sec,
        width=width,
        height=height,
    )
    tracks = [
        TrackedPerson(
            track_id=tid,
            bbox=make_box_at_center(cx, cy),
            confidence=0.9,
        )
        for tid, cx, cy in tracks_spec
    ]
    return TrackingResult(frame_info=info, tracks=tracks)


def make_detection_result(
    frame_index: int,
    centers: Iterable[tuple[float, float]],
    timestamp_sec: float | None = None,
    width: int = 640,
    height: int = 360,
) -> DetectionResult:
    info = make_frame_info(
        frame_index=frame_index,
        timestamp_sec=timestamp_sec,
        width=width,
        height=height,
    )
    detections = [
        Detection(bbox=make_box_at_center(cx, cy), confidence=0.85)
        for cx, cy in centers
    ]
    return DetectionResult(frame_info=info, detections=detections)


class _FakeTensor:
    def __init__(self, arr: np.ndarray) -> None:
        self._arr = arr

    def cpu(self) -> _FakeTensor:
        return self

    def numpy(self) -> np.ndarray:
        return self._arr


class _FakeBoxes:
    def __init__(self, xyxy: np.ndarray, conf: np.ndarray, cls: np.ndarray) -> None:
        self.xyxy = _FakeTensor(xyxy)
        self.conf = _FakeTensor(conf)
        self.cls = _FakeTensor(cls)

    def __len__(self) -> int:
        return len(self.conf._arr)


class _FakeYOLOResult:
    def __init__(self, boxes: _FakeBoxes) -> None:
        self.boxes = boxes
        self.names = {0: "person"}


class MockYOLOModel:
    """Mock Ultralytics YOLO callable returning scripted per-frame detections."""

    def __init__(self, scripted_boxes: list[list[tuple[float, float, float, float, float]]]) -> None:
        self.scripted_boxes = scripted_boxes
        self.call_count = 0

    def __call__(self, frame: np.ndarray, **kwargs) -> list[_FakeYOLOResult]:
        idx = min(self.call_count, len(self.scripted_boxes) - 1) if self.scripted_boxes else 0
        self.call_count += 1
        items = self.scripted_boxes[idx] if self.scripted_boxes else []
        if not items:
            boxes = _FakeBoxes(
                xyxy=np.empty((0, 4), dtype=np.float32),
                conf=np.empty((0,), dtype=np.float32),
                cls=np.empty((0,), dtype=np.float32),
            )
        else:
            arr = np.asarray(items, dtype=np.float32)
            boxes = _FakeBoxes(
                xyxy=arr[:, :4],
                conf=arr[:, 4],
                cls=np.zeros((len(arr),), dtype=np.float32),
            )
        return [_FakeYOLOResult(boxes)]
