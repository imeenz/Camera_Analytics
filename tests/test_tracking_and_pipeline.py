"""Unit tests for ModelManager, isolated PeopleTracker sessions, and AnalyticsPipeline."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from src.config.settings import AnalyticsConfig, DetectorConfig, LineConfig, TrackerConfig
from src.core.model_manager import ModelManager
from src.core.pipeline import AnalyticsPipeline
from src.detection.person_detection import PersonDetector
from src.tracking.people_tracking import PeopleTracker
from tests.helpers import MockYOLOModel, make_detection_result


def test_people_tracker_sessions_are_isolated() -> None:
    tracker_a = PeopleTracker(TrackerConfig())
    tracker_b = PeopleTracker(TrackerConfig())

    # Frame 1 in Session A creates track_id=1.
    res_a1 = tracker_a.update(make_detection_result(1, [(100, 180)]))
    assert res_a1.track_ids == [1]

    # Initializing/updating Session B MUST NOT reset Session A's ID counter or collide.
    res_b1 = tracker_b.update(make_detection_result(1, [(400, 180)]))
    assert res_b1.track_ids == [1]

    # Session A adds a second distinct person on frame 2 & 3 -> should get ID 2 (not 1!).
    tracker_a.update(make_detection_result(2, [(100, 180), (250, 180)]))
    res_a3 = tracker_a.update(make_detection_result(3, [(100, 180), (250, 180)]))
    assert sorted(res_a3.track_ids) == [1, 2]

    # Session B continues independently with only its own track.
    res_b2 = tracker_b.update(make_detection_result(2, [(402, 180)]))
    assert res_b2.track_ids == [1]


def test_model_manager_caches_weights_and_validates_missing_path() -> None:
    manager = ModelManager()
    with pytest.raises(FileNotFoundError):
        manager.get_model("nonexistent_weights_xyz.pt")

    m1 = manager.get_model("yolov8n.pt")
    m2 = manager.get_model("yolov8n.pt")
    assert m1 is m2
    assert len(manager.loaded_models) == 1


def test_pipeline_single_pass_with_mock_detector_and_cwd_independence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Run from an unrelated temp CWD to prove CWD independence.
    monkeypatch.chdir(tmp_path)

    # Person moves smoothly left -> right across x=320 with overlapping boxes so ByteTrack associates ID 1.
    scripted = [
        [(260, 140, 320, 220, 0.90)],  # frame 1: cx=290
        [(280, 140, 340, 220, 0.90)],  # frame 2: cx=310
        [(305, 140, 365, 220, 0.90)],  # frame 3: cx=335 (crosses 320 + hysteresis 5 -> enter)
        [(330, 140, 390, 220, 0.90)],  # frame 4: cx=360
        [],                            # frame 5: empty
    ]
    mock_yolo = MockYOLOModel(scripted)
    detector = PersonDetector(DetectorConfig(), model=mock_yolo)

    config = AnalyticsConfig(
        counting_line=LineConfig(x1=320, y1=0, x2=320, y2=360, hysteresis_px=5.0),
        occupancy_smoothing_window=1,
    )
    pipeline = AnalyticsPipeline(
        config=config,
        detector=detector,
        render_annotations=True,
    )

    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    outputs = [
        pipeline.process_frame(frame, frame_index=i + 1, timestamp_sec=(i + 1) / 30.0)
        for i in range(5)
    ]

    # Detector ran exactly ONCE per frame even with all 5 analytics modules active.
    assert mock_yolo.call_count == 5
    assert outputs[2].entry_exit is not None
    assert outputs[2].entry_exit.entered_total == 1
    assert outputs[3].occupancy is not None
    assert outputs[3].occupancy.occupancy == 1
    assert outputs[3].queue is not None
    assert outputs[3].queue.queue_size == 1
    assert outputs[3].multi_zone is not None
    assert outputs[3].multi_zone.zone_counts["shopping"] == 1
    assert outputs[4].occupancy is not None
    assert outputs[4].occupancy.occupancy == 0
    assert os.getcwd() == str(tmp_path)
