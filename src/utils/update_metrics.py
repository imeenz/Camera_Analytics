"""Atomic, CWD-independent CSV and snapshot persistence helpers."""

from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ..config.settings import PathConfig, resolve_project_path


def _resolve_output_dir(output_dir: Path | str | None = None) -> Path:
    target = PathConfig().analytics_dir if output_dir is None else resolve_project_path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _atomic_write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise
    return path


def update_occupancy(occupancy: int, output_dir: Path | str | None = None) -> Path:
    """Atomically write current occupancy count to occupancy.csv."""
    target = _resolve_output_dir(output_dir) / "occupancy.csv"
    return _atomic_write_csv(target, ["occupancy"], [[int(occupancy)]])


def append_occupancy_history(
    video_time_sec: float,
    occupancy: int,
    timestamp_label: str | None = None,
    output_dir: Path | str | None = None,
) -> Path:
    """Append an occupancy change record to occupancy_history.csv with guaranteed headers."""
    target = _resolve_output_dir(output_dir) / "occupancy_history.csv"
    label = timestamp_label if timestamp_label is not None else f"{video_time_sec:.2f}s"
    needs_header = (not target.exists()) or (target.stat().st_size == 0)

    with target.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if needs_header:
            writer.writerow(["timestamp", "video_time_sec", "occupancy"])
        writer.writerow([label, round(float(video_time_sec), 3), int(occupancy)])
    return target


def update_queue(
    queue_size: int,
    avg_wait: float,
    output_dir: Path | str | None = None,
) -> Path:
    """Atomically write current queue size and average wait time to queue.csv."""
    target = _resolve_output_dir(output_dir) / "queue.csv"
    return _atomic_write_csv(
        target,
        ["queue_size", "avg_wait"],
        [[int(queue_size), round(float(avg_wait), 2)]],
    )


def update_zones(
    zone_counts: dict[str, int],
    output_dir: Path | str | None = None,
) -> Path:
    """Atomically write current zone occupancy counts to zones.csv."""
    target = _resolve_output_dir(output_dir) / "zones.csv"
    headers = list(zone_counts.keys())
    values = [int(zone_counts[name]) for name in headers]
    return _atomic_write_csv(target, headers, [values] if headers else [])


def save_annotated_image(
    filename: str,
    frame: np.ndarray,
    output_dir: Path | str | None = None,
) -> Path:
    """Atomically write an annotated image (e.g. live_camera.jpg or latest_heatmap.jpg)."""
    target_dir = _resolve_output_dir(output_dir)
    target = target_dir / filename
    ext = target.suffix or ".jpg"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}_", suffix=ext, dir=str(target_dir))
    os.close(fd)
    try:
        success = cv2.imwrite(tmp_name, frame)
        if not success:
            raise OSError(f"Failed to encode image to {target}")
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise
    return target
