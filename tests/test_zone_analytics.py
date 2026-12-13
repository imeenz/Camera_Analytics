"""Unit tests for ZoneAnalyzer and MultiZoneAnalyzer."""

from __future__ import annotations

import csv
from pathlib import Path

from src.analytics.multi_zone import MultiZoneAnalyzer
from src.analytics.zone_analytics import ZoneAnalyzer
from src.config.settings import ZoneConfig
from src.core.schemas import BoundingBox, FrameInfo, TrackedPerson, TrackingResult
from tests.helpers import make_detection_result, make_tracking_result


def test_single_zone_rect_and_polygon() -> None:
    rect_analyzer = ZoneAnalyzer(
        ZoneConfig(name="Checkout", zone_type="rect", points=((220.0, 120.0), (500.0, 320.0)))
    )
    tr = make_tracking_result(1, [(1, 300, 200), (2, 100, 100), (3, 220, 120)])
    res = rect_analyzer.update(tr)
    assert res.zone_name == "Checkout"
    assert res.count == 2
    assert res.track_ids == [1, 3]

    poly_analyzer = ZoneAnalyzer(
        ZoneConfig(
            name="Triangle",
            zone_type="polygon",
            points=((0.0, 0.0), (1.0, 0.0), (0.5, 1.0)),
            normalized=True,
        )
    )
    det_res = poly_analyzer.update(make_detection_result(1, [(320, 50), (20, 340)], width=640, height=360))
    assert det_res.count == 1


def test_foot_point_mode() -> None:
    zone = ZoneConfig(
        name="FloorMat",
        zone_type="rect",
        points=((100.0, 200.0), (300.0, 300.0)),
        point_mode="foot",
    )
    analyzer = ZoneAnalyzer(zone)
    # Center is (200, 190) (outside y>=200), but foot_point is (200, 250) (inside!).
    tr = TrackingResult(
        frame_info=FrameInfo(frame_index=1, timestamp_sec=0.1, width=640, height=360),
        tracks=[TrackedPerson(track_id=1, bbox=BoundingBox(180, 130, 220, 250), confidence=0.9)],
    )
    assert analyzer.update(tr).count == 1


def test_multi_zone_distribution_and_persistence(tmp_path: Path) -> None:
    analyzer = MultiZoneAnalyzer()

    # Default normalized 3-zone split at 640x360: entrance <200, shopping [200,450), checkout >=450.
    tr = make_tracking_result(
        1,
        [(1, 100, 180), (2, 300, 180), (3, 400, 180), (4, 550, 180)],
        width=640,
        height=360,
    )
    res = analyzer.update(tr)
    assert res.zone_counts == {"entrance": 1, "shopping": 2, "checkout": 1}
    assert res.zone_track_ids == {"entrance": [1], "shopping": [2, 3], "checkout": [4]}

    # Also scales identically to 1280x720.
    tr_hd = make_tracking_result(
        2,
        [(1, 200, 360), (2, 600, 360), (3, 1000, 360)],
        width=1280,
        height=720,
    )
    res_hd = analyzer.update(tr_hd)
    assert res_hd.zone_counts == {"entrance": 1, "shopping": 1, "checkout": 1}

    analyzer.persist(res, output_dir=str(tmp_path))
    with (tmp_path / "zones.csv").open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows == [["entrance", "shopping", "checkout"], ["1", "2", "1"]]
