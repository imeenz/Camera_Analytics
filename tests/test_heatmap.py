"""Unit tests for HeatmapGenerator."""

from __future__ import annotations

import numpy as np

from src.analytics.heatmap import HeatmapGenerator
from src.config.settings import HeatmapConfig
from tests.helpers import make_detection_result


def test_heatmap_empty_frames_produce_no_blue_tint(blank_frame: np.ndarray) -> None:
    generator = HeatmapGenerator()
    res = generator.update(make_detection_result(1, []), frame=blank_frame)

    assert res.has_activity is False
    assert res.total_samples == 0
    assert res.max_intensity == 0.0
    assert res.overlay_frame is not None
    assert np.array_equal(res.overlay_frame, blank_frame)
    assert res.heatmap_color is not None
    assert res.heatmap_color.max() == 0


def test_heatmap_clamps_out_of_bounds_and_applies_gaussian_smoothing(blank_frame: np.ndarray) -> None:
    generator = HeatmapGenerator(HeatmapConfig(radius=10, blur_kernel_size=21, alpha=0.6))

    # Includes out-of-bounds detections to verify safe clamping.
    det = make_detection_result(
        1,
        [(-50, -50), (320, 180), (9999, 9999)],
        width=640,
        height=360,
    )
    res = generator.update(det, frame=blank_frame)

    assert res.has_activity is True
    assert res.total_samples == 3
    assert res.overlay_frame is not None
    # Unvisited far corner near (50, 300) remains untouched black.
    assert tuple(res.overlay_frame[300, 50]) == (0, 0, 0)
    # Hotspot center has strong non-zero response.
    assert int(res.overlay_frame[180, 320].sum()) > 0
    # Gaussian smoothing creates gradual decay outside radius=10 (e.g. at offset 15px).
    assert int(res.overlay_frame[180, 335].sum()) > 0
