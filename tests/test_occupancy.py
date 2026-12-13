"""Unit tests for OccupancyAnalyzer and CSV/image persistence."""

from __future__ import annotations

import csv
from pathlib import Path

import cv2
import numpy as np

from src.analytics.occupancy_counter import OccupancyAnalyzer
from tests.helpers import make_detection_result, make_tracking_result


def test_occupancy_smoothing_filters_single_frame_flicker() -> None:
    analyzer = OccupancyAnalyzer(smoothing_window=3)

    r1 = analyzer.update(make_detection_result(1, [(100, 100), (200, 100)]))
    assert (r1.raw_count, r1.occupancy, r1.changed) == (2, 2, True)

    r2 = analyzer.update(make_detection_result(2, [(100, 100), (200, 100)]))
    assert (r2.raw_count, r2.occupancy, r2.changed) == (2, 2, False)

    # Single-frame drop to 0 in a window of [2, 2, 0] -> median stays 2.
    r3 = analyzer.update(make_detection_result(3, []))
    assert (r3.raw_count, r3.occupancy, r3.changed) == (0, 2, False)

    # Sustained change [2, 0, 0] -> median becomes 0.
    r4 = analyzer.update(make_detection_result(4, []))
    assert (r4.raw_count, r4.occupancy, r4.changed) == (0, 0, True)


def test_occupancy_supports_tracking_result_and_persists_headers_and_overlay(
    tmp_path: Path, blank_frame: np.ndarray
) -> None:
    analyzer = OccupancyAnalyzer(smoothing_window=1)
    tr = make_tracking_result(1, [(1, 100, 100), (2, 200, 200), (3, 300, 200)], timestamp_sec=2.5)
    res = analyzer.update(tr)
    assert res.occupancy == 3

    annotated = analyzer.draw(blank_frame, res)
    # Drawn frame must differ from blank frame because occupancy label was rendered.
    assert not np.array_equal(annotated, blank_frame)

    analyzer.persist(res, annotated_frame=annotated, output_dir=str(tmp_path))

    occ_csv = tmp_path / "occupancy.csv"
    hist_csv = tmp_path / "occupancy_history.csv"
    live_jpg = tmp_path / "live_camera.jpg"
    assert occ_csv.exists()
    assert hist_csv.exists()
    assert live_jpg.exists()

    with occ_csv.open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows == [["occupancy"], ["3"]]

    with hist_csv.open("r", encoding="utf-8") as f:
        hist_rows = list(csv.reader(f))
    assert hist_rows[0] == ["timestamp", "video_time_sec", "occupancy"]
    assert hist_rows[1] == ["2.50s", "2.5", "3"]

    saved_img = cv2.imread(str(live_jpg))
    assert saved_img is not None
    assert saved_img.max() > 0  # Label text was actually written into the saved image
