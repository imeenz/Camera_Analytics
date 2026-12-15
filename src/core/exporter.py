"""Per-session artifact and analytics exporter (video, heatmap, JSON, CSV)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..analytics.heatmap import HeatmapGenerator
from ..config.settings import PathConfig, ProcessingConfig
from ..core.schemas import (
    FrameAnalyticsResult,
    SessionOutputs,
    SessionStatus,
    VideoMetadata,
)
from ..utils.logging_config import get_logger
from ..utils.security import sanitize_error_message

logger = get_logger(__name__)


class SessionExporter:
    """Collects lightweight per-frame analytics and exports session artifacts."""

    def __init__(
        self,
        session_id: str,
        outputs_root: Path | None = None,
    ) -> None:
        self.session_id = session_id
        root = outputs_root if outputs_root is not None else PathConfig().outputs_dir
        self.session_dir = root / session_id
        self.session_dir.mkdir(parents=True, exist_ok=True)

        self._timeseries_rows: list[dict[str, Any]] = []
        self._occupancy_changes: list[dict[str, Any]] = []
        self._occupancy_values: list[int] = []
        self._queue_size_sum = 0
        self._queue_sample_count = 0
        self._last_result: FrameAnalyticsResult | None = None
        self._last_reference_frame: np.ndarray | None = None

    def record_frame(
        self,
        result: FrameAnalyticsResult,
        reference_frame: np.ndarray | None = None,
    ) -> None:
        """Record scalar analytics for one processed frame without storing frame history."""
        self._last_result = result
        if reference_frame is not None:
            self._last_reference_frame = reference_frame

        occ = result.occupancy.occupancy if result.occupancy is not None else None
        raw_occ = result.occupancy.raw_count if result.occupancy is not None else None
        if occ is not None:
            self._occupancy_values.append(occ)
            if result.occupancy is not None and result.occupancy.changed:
                self._occupancy_changes.append(
                    {
                        "timestamp": f"{result.frame_info.timestamp_sec:.2f}s",
                        "video_time_sec": round(result.frame_info.timestamp_sec, 3),
                        "occupancy": occ,
                    }
                )
        if result.queue is not None:
            self._queue_size_sum += result.queue.queue_size
            self._queue_sample_count += 1

        row: dict[str, Any] = {
            "frame_index": result.frame_info.frame_index,
            "timestamp_sec": round(result.frame_info.timestamp_sec, 3),
            "detections": result.detections.count,
            "tracks": result.tracks.count if result.tracks is not None else 0,
            "raw_occupancy": raw_occ if raw_occ is not None else "",
            "occupancy": occ if occ is not None else "",
            "entered_total": result.entry_exit.entered_total if result.entry_exit is not None else "",
            "exited_total": result.entry_exit.exited_total if result.entry_exit is not None else "",
            "net_count": result.entry_exit.net_count if result.entry_exit is not None else "",
            "queue_size": result.queue.queue_size if result.queue is not None else "",
            "avg_wait_sec": round(result.queue.avg_wait_sec, 3) if result.queue is not None and result.queue.avg_wait_sec is not None else "",
            "single_zone_count": result.single_zone.count if result.single_zone is not None else "",
            "multi_zone_json": (
                json.dumps(result.multi_zone.zone_counts) if result.multi_zone is not None else ""
            ),
        }
        self._timeseries_rows.append(row)

    def _build_analytics_summary(self, heatmap_generator: HeatmapGenerator | None) -> dict[str, Any]:
        last = self._last_result
        occ_summary: dict[str, Any] = {}
        if self._occupancy_values:
            occ_summary = {
                "latest": self._occupancy_values[-1],
                "peak": max(self._occupancy_values),
                "average": round(sum(self._occupancy_values) / len(self._occupancy_values), 2),
                "min": min(self._occupancy_values),
            }

        entry_exit_summary: dict[str, Any] = {}
        if last is not None and last.entry_exit is not None:
            entry_exit_summary = {
                "entered_total": last.entry_exit.entered_total,
                "exited_total": last.entry_exit.exited_total,
                "net_count": last.entry_exit.net_count,
            }

        queue_summary: dict[str, Any] = {}
        if last is not None and last.queue is not None:
            queue_summary = {
                "final_queue_size": last.queue.queue_size,
                "average_queue_size": round(self._queue_size_sum / self._queue_sample_count, 3) if self._queue_sample_count else None,
                "avg_wait_sec": round(last.queue.avg_wait_sec, 3) if last.queue.avg_wait_sec is not None else None,
                "completed_count": last.queue.completed_count,
            }

        single_zone_summary: dict[str, Any] = {}
        if last is not None and last.single_zone is not None:
            single_zone_summary = {
                "zone_name": last.single_zone.zone_name,
                "final_count": last.single_zone.count,
            }

        multi_zone_summary: dict[str, Any] = {}
        if last is not None and last.multi_zone is not None:
            multi_zone_summary = dict(last.multi_zone.zone_counts)

        heatmap_summary: dict[str, Any] = {}
        if last is not None and last.heatmap is not None:
            heatmap_summary = {
                "has_activity": last.heatmap.has_activity,
                "total_samples": last.heatmap.total_samples,
                "max_intensity": round(last.heatmap.max_intensity, 3),
            }
        elif heatmap_generator is not None and heatmap_generator.raw_map is not None:
            raw = heatmap_generator.raw_map
            heatmap_summary = {
                "has_activity": float(raw.max()) > 0.0,
                "max_intensity": round(float(raw.max()), 3),
            }

        return {
            "current_people": (
                last.tracks.count if last.tracks is not None else last.detections.count
            ) if last is not None else None,
            "occupancy": occ_summary,
            "entry_exit": entry_exit_summary,
            "queue": queue_summary,
            "single_zone": single_zone_summary,
            "multi_zone": multi_zone_summary,
            "heatmap": heatmap_summary,
        }

    def export(
        self,
        *,
        status: SessionStatus,
        started_at: str | None,
        finished_at: str | None,
        processed_frames: int,
        total_frames: int | None,
        processing_fps: float,
        metadata: VideoMetadata | None,
        processing_config: ProcessingConfig,
        heatmap_generator: HeatmapGenerator | None = None,
        annotated_video_path: Path | None = None,
        video_codec: str | None = None,
        browser_compatible_video: bool = False,
        error_message: str | None = None,
    ) -> SessionOutputs:
        """Write final heatmap, CSVs, and structured JSON summary into session_dir."""
        outputs = SessionOutputs(
            session_dir=self.session_dir,
            annotated_video_path=annotated_video_path if (annotated_video_path and annotated_video_path.exists()) else None,
            video_codec=video_codec,
            browser_compatible_video=browser_compatible_video,
        )

        # 1. Final heatmap image
        if processing_config.save_heatmap and heatmap_generator is not None:
            base = self._last_reference_frame
            if base is None and metadata is not None:
                base = np.zeros((360, 640, 3), dtype=np.uint8)
            if base is not None:
                overlay = heatmap_generator.render_overlay(base)
                hm_path = self.session_dir / "heatmap.jpg"
                if cv2.imwrite(str(hm_path), overlay):
                    outputs.heatmap_image_path = hm_path

        # 2. CSV exports
        if processing_config.save_csv_exports:
            ts_path = self.session_dir / "metrics_timeseries.csv"
            headers = [
                "frame_index",
                "timestamp_sec",
                "detections",
                "tracks",
                "raw_occupancy",
                "occupancy",
                "entered_total",
                "exited_total",
                "net_count",
                "queue_size",
                "avg_wait_sec",
                "single_zone_count",
                "multi_zone_json",
            ]
            with ts_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=headers)
                writer.writeheader()
                writer.writerows(self._timeseries_rows)
            outputs.csv_paths["timeseries"] = ts_path

            occ_hist_path = self.session_dir / "occupancy_history.csv"
            with occ_hist_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["timestamp", "video_time_sec", "occupancy"])
                writer.writeheader()
                writer.writerows(self._occupancy_changes)
            outputs.csv_paths["occupancy_history"] = occ_hist_path

        # 3. Structured JSON summary (never exposes raw credentials)
        analytics_summary = self._build_analytics_summary(heatmap_generator)
        safe_error = sanitize_error_message(error_message) if error_message else None

        if processing_config.save_json_summary:
            summary_path = self.session_dir / "summary.json"
            payload = {
                "session_id": self.session_id,
                "status": status,
                "started_at": started_at,
                "finished_at": finished_at,
                "processed_frames": processed_frames,
                "total_frames": total_frames,
                "processing_fps": round(processing_fps, 2),
                "frame_stride": processing_config.frame_stride,
                "source": (
                    {
                        "source_type": metadata.source_type,
                        "display_source": metadata.display_source,
                        "width": metadata.width,
                        "height": metadata.height,
                        "fps": metadata.fps,
                        "frame_count": metadata.frame_count,
                        "duration_sec": metadata.duration_sec,
                        "is_live": metadata.is_live,
                    }
                    if metadata is not None
                    else None
                ),
                "analytics": analytics_summary,
                "outputs": {
                    "session_dir": str(outputs.session_dir),
                    "annotated_video": str(outputs.annotated_video_path) if outputs.annotated_video_path else None,
                    "heatmap_image": str(outputs.heatmap_image_path) if outputs.heatmap_image_path else None,
                    "csv_exports": {k: str(v) for k, v in outputs.csv_paths.items()},
                    "video_codec": outputs.video_codec,
                    "browser_compatible_video": outputs.browser_compatible_video,
                },
                "error": safe_error,
            }
            summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            outputs.summary_json_path = summary_path

        return outputs
