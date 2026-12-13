"""Pytest fixtures for Camera Analytics tests."""

from __future__ import annotations

import numpy as np
import pytest


@pytest.fixture
def blank_frame() -> np.ndarray:
    return np.zeros((360, 640, 3), dtype=np.uint8)
