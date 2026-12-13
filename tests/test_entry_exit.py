"""Unit tests for EntryExitCounter."""

from __future__ import annotations

from src.config.settings import LineConfig
from src.tracking.entry_exit_counter import EntryExitCounter
from tests.helpers import make_tracking_result


def test_directional_enter_and_exit() -> None:
    counter = EntryExitCounter(LineConfig(x1=320, y1=0, x2=320, y2=360, hysteresis_px=5.0))

    # Track 1 moves left -> right (enter); Track 2 moves right -> left (exit).
    r1 = counter.update(make_tracking_result(1, [(1, 290, 180), (2, 350, 180)]))
    assert (r1.entered_total, r1.exited_total) == (0, 0)

    r2 = counter.update(make_tracking_result(2, [(1, 340, 180), (2, 300, 180)]))
    assert r2.entered_total == 1
    assert r2.exited_total == 1
    assert r2.net_count == 0
    assert {(e.track_id, e.direction) for e in r2.new_events} == {(1, "enter"), (2, "exit")}


def test_repeated_crossings_by_same_track_id() -> None:
    counter = EntryExitCounter(LineConfig(x1=320, y1=0, x2=320, y2=360, hysteresis_px=5.0))

    # Enter -> Exit -> Re-enter
    positions = [280, 350, 280, 350]
    results = [counter.update(make_tracking_result(i + 1, [(7, x, 180)])) for i, x in enumerate(positions)]

    assert results[-1].entered_total == 2
    assert results[-1].exited_total == 1
    assert results[-1].net_count == 1


def test_boundary_equality_does_not_drop_or_double_count() -> None:
    counter = EntryExitCounter(LineConfig(x1=320, y1=0, x2=320, y2=360, hysteresis_px=0.0))

    # Case 1: Starts on exact line (320), moves right -> should NOT count unknown origin crossing,
    # then moves back left -> should count 1 exit.
    counter.update(make_tracking_result(1, [(10, 320, 180)]))
    r2 = counter.update(make_tracking_result(2, [(10, 340, 180)]))
    assert (r2.entered_total, r2.exited_total) == (0, 0)
    r3 = counter.update(make_tracking_result(3, [(10, 300, 180)]))
    assert (r3.entered_total, r3.exited_total) == (0, 1)

    # Case 2: Track starts left (300), pauses exactly on boundary (320), continues right (340).
    counter.reset()
    counter.update(make_tracking_result(1, [(20, 300, 180)]))
    r_mid = counter.update(make_tracking_result(2, [(20, 320, 180)]))
    assert (r_mid.entered_total, r_mid.exited_total) == (0, 0)
    r_end = counter.update(make_tracking_result(3, [(20, 340, 180)]))
    assert (r_end.entered_total, r_end.exited_total) == (1, 0)


def test_hysteresis_suppresses_jitter_near_line() -> None:
    counter = EntryExitCounter(LineConfig(x1=320, y1=0, x2=320, y2=360, hysteresis_px=10.0))

    # Enters once from 290 -> 340, then jitters between 315 and 325 (inside [310, 330]).
    counter.update(make_tracking_result(1, [(1, 290, 180)]))
    counter.update(make_tracking_result(2, [(1, 340, 180)]))
    for idx, x in enumerate([325, 315, 322, 318, 325], start=3):
        res = counter.update(make_tracking_result(idx, [(1, x, 180)]))
        assert res.entered_total == 1
        assert res.exited_total == 0


def test_bounded_history_eviction() -> None:
    counter = EntryExitCounter(
        LineConfig(x1=320, y1=0, x2=320, y2=360, history_ttl_frames=3, max_history=4)
    )

    # Insert 6 tracks on frame 1 -> max_history caps at 4.
    counter.update(make_tracking_result(1, [(i, 250, 180) for i in range(1, 7)]))
    assert counter.tracked_history_size == 4

    # Advance to frame 10 with no tracks -> TTL=3 evicts all stale states.
    counter.update(make_tracking_result(10, []))
    assert counter.tracked_history_size == 0


def test_normalized_line_scales_with_resolution() -> None:
    counter = EntryExitCounter(
        LineConfig(x1=0.5, y1=0.0, x2=0.5, y2=1.0, normalized=True, hysteresis_px=5.0)
    )
    counter.update(make_tracking_result(1, [(1, 600, 360)], width=1280, height=720))
    res = counter.update(make_tracking_result(2, [(1, 680, 360)], width=1280, height=720))
    assert res.entered_total == 1
