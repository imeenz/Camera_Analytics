"""Unit tests for QueueAnalyzer."""

from __future__ import annotations

from src.analytics.queue_detection import QueueAnalyzer
from src.config.settings import QueueConfig, ZoneConfig
from tests.helpers import make_tracking_result


def _default_queue_analyzer(grace_period_sec: float = 1.5, min_wait_sec: float = 0.0) -> QueueAnalyzer:
    zone = ZoneConfig(name="queue", zone_type="rect", points=((200.0, 100.0), (500.0, 300.0)))
    return QueueAnalyzer(QueueConfig(zone=zone, grace_period_sec=grace_period_sec, min_wait_sec=min_wait_sec))


def test_queue_evicts_when_empty_frames_follow() -> None:
    analyzer = _default_queue_analyzer(grace_period_sec=1.0)

    # Track 1 enters at t=1.0, stays at t=3.0, disappears at t=3.5 -> still in grace period.
    r1 = analyzer.update(make_tracking_result(1, [(1, 300, 200)], timestamp_sec=1.0))
    assert r1.queue_size == 1
    assert r1.avg_wait_sec is None

    r2 = analyzer.update(make_tracking_result(2, [(1, 305, 205)], timestamp_sec=3.0))
    assert r2.queue_size == 1

    r3 = analyzer.update(make_tracking_result(3, [], timestamp_sec=3.5))
    assert r3.queue_size == 1
    assert r3.completed_count == 0

    # Empty frame at t=4.5 (1.5s missing > 1.0s grace) MUST evict Track 1 instead of freezing.
    r4 = analyzer.update(make_tracking_result(4, [], timestamp_sec=4.5))
    assert r4.queue_size == 0
    assert r4.completed_count == 1
    assert r4.avg_wait_sec == 2.0  # 3.0 - 1.0 (excludes grace period)
    assert r4.newly_completed_waits_sec == [2.0]


def test_brief_occlusion_preserves_entry_time() -> None:
    analyzer = _default_queue_analyzer(grace_period_sec=1.5)

    analyzer.update(make_tracking_result(1, [(5, 300, 200)], timestamp_sec=10.0))
    # Occluded for 1.0s (within 1.5s grace period)
    occ = analyzer.update(make_tracking_result(2, [], timestamp_sec=11.0))
    assert occ.queue_size == 1

    # Reappears at t=11.2 -> entry_time_sec=10.0 must be preserved.
    reappear = analyzer.update(make_tracking_result(3, [(5, 310, 200)], timestamp_sec=11.2))
    assert reappear.queue_size == 1
    assert reappear.completed_count == 0

    # Leaves permanently after t=15.0 (last seen in zone at t=11.2 -> missing=3.8 > 1.5)
    # Wait: update at t=14.0 inside zone first so wait is 4.0s, then leave at t=16.0.
    analyzer.update(make_tracking_result(4, [(5, 310, 200)], timestamp_sec=14.0))
    left = analyzer.update(make_tracking_result(5, [(5, 50, 50)], timestamp_sec=16.0))
    assert left.queue_size == 0
    assert left.completed_count == 1
    assert left.avg_wait_sec == 4.0


def test_multiple_people_and_min_wait_filter() -> None:
    analyzer = _default_queue_analyzer(grace_period_sec=0.5, min_wait_sec=1.0)

    # Track 1 waits 3.0s; Track 2 passes through in 0.2s (< min_wait_sec=1.0).
    analyzer.update(make_tracking_result(1, [(1, 300, 200), (2, 250, 200)], timestamp_sec=0.0))
    analyzer.update(make_tracking_result(2, [(1, 300, 200), (2, 260, 200)], timestamp_sec=0.2))
    analyzer.update(make_tracking_result(3, [(1, 300, 200)], timestamp_sec=1.0))  # Track 2 missing 0.8s > 0.5s
    analyzer.update(make_tracking_result(4, [(1, 300, 200)], timestamp_sec=3.0))
    res = analyzer.update(make_tracking_result(5, [], timestamp_sec=4.0))

    assert res.queue_size == 0
    assert res.completed_count == 1
    assert res.avg_wait_sec == 3.0
