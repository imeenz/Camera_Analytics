"""Spatial heatmap accumulation with Gaussian smoothing and empty-frame safety."""

from __future__ import annotations

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, HeatmapConfig, PathConfig
from ..core.schemas import DetectionResult, FrameInfo, HeatmapResult, TrackingResult
from ..detection.person_detection import PersonDetector
from ..utils.logging_config import get_logger
from ..utils.update_metrics import save_annotated_image

logger = get_logger(__name__)


class HeatmapGenerator:
    """Accumulates spatial person density and renders Gaussian-smoothed overlays."""

    def __init__(self, config: HeatmapConfig | None = None) -> None:
        self.config = config or HeatmapConfig()
        self._accumulator: np.ndarray | None = None
        self._total_samples: int = 0

    def reset(self) -> None:
        """Reset accumulated spatial density."""
        self._accumulator = None
        self._total_samples = 0

    def _ensure_canvas(self, width: int, height: int) -> np.ndarray:
        if width <= 0 or height <= 0:
            raise ValueError(f"Invalid heatmap frame dimensions: {width}x{height}")
        if self._accumulator is None:
            self._accumulator = np.zeros((height, width), dtype=np.float32)
        elif self._accumulator.shape != (height, width):
            self._accumulator = cv2.resize(
                self._accumulator,
                (width, height),
                interpolation=cv2.INTER_LINEAR,
            )
        return self._accumulator

    def _kernel_size(self) -> int:
        k = max(3, int(self.config.blur_kernel_size))
        return k if k % 2 == 1 else k + 1

    def update(
        self,
        input_result: DetectionResult | TrackingResult,
        frame: np.ndarray | None = None,
    ) -> HeatmapResult:
        """Accumulate person positions for one frame and optionally render overlay."""
        info = input_result.frame_info
        canvas = self._ensure_canvas(info.width, info.height)

        if 0.0 < self.config.decay < 1.0:
            canvas *= float(self.config.decay)

        items = (
            input_result.tracks
            if isinstance(input_result, TrackingResult)
            else input_result.detections
        )

        for item in items:
            px, py = item.bbox.reference_point(self.config.point_mode)
            cx = int(np.clip(round(px), 0, info.width - 1))
            cy = int(np.clip(round(py), 0, info.height - 1))
            cv2.circle(canvas, (cx, cy), max(1, int(self.config.radius)), 1.0, -1)
            self._total_samples += 1

        max_intensity = float(canvas.max()) if canvas.size > 0 else 0.0
        has_activity = max_intensity > self.config.min_intensity_threshold and self._total_samples > 0

        overlay_frame: np.ndarray | None = None
        heatmap_color: np.ndarray | None = None

        if frame is not None or has_activity:
            overlay_frame, heatmap_color = self._render(frame, info.width, info.height, has_activity)

        return HeatmapResult(
            frame_info=info,
            has_activity=has_activity,
            max_intensity=max_intensity,
            total_samples=self._total_samples,
            overlay_frame=overlay_frame,
            heatmap_color=heatmap_color,
        )

    def _render(
        self,
        frame: np.ndarray | None,
        width: int,
        height: int,
        has_activity: bool,
    ) -> tuple[np.ndarray | None, np.ndarray]:
        if not has_activity or self._accumulator is None:
            empty_color = np.zeros((height, width, 3), dtype=np.uint8)
            return (frame.copy() if frame is not None else None), empty_color

        k = self._kernel_size()
        smoothed = cv2.GaussianBlur(self._accumulator, (k, k), self.config.blur_sigma)
        max_val = float(smoothed.max())
        if max_val <= self.config.min_intensity_threshold:
            empty_color = np.zeros((height, width, 3), dtype=np.uint8)
            return (frame.copy() if frame is not None else None), empty_color

        normalized = np.clip((smoothed / max_val) * 255.0, 0.0, 255.0).astype(np.uint8)
        heatmap_color = cv2.applyColorMap(normalized, cv2.COLORMAP_JET)

        if frame is None:
            return None, heatmap_color

        base = frame.copy()
        if base.shape[1] != width or base.shape[0] != height:
            base = cv2.resize(base, (width, height))

        # Blend only where activity exists so unvisited pixels remain untinted.
        weight = (normalized.astype(np.float32) / 255.0) * float(self.config.alpha)
        weight_3c = weight[:, :, None]
        blended = (
            base.astype(np.float32) * (1.0 - weight_3c)
            + heatmap_color.astype(np.float32) * weight_3c
        )
        overlay = np.clip(blended, 0.0, 255.0).astype(np.uint8)
        return overlay, heatmap_color

    def render_overlay(self, frame: np.ndarray) -> np.ndarray:
        """Render the current heatmap state onto a copy of frame."""
        h, w = frame.shape[:2]
        self._ensure_canvas(w, h)
        has_activity = (
            self._accumulator is not None
            and float(self._accumulator.max()) > self.config.min_intensity_threshold
            and self._total_samples > 0
        )
        overlay, _ = self._render(frame, w, h, has_activity)
        assert overlay is not None
        return overlay

    @property
    def raw_map(self) -> np.ndarray | None:
        """Return a copy of the current float32 accumulator grid."""
        return None if self._accumulator is None else self._accumulator.copy()

    def persist(self, result: HeatmapResult, output_dir: str | None = None) -> None:
        """Persist latest heatmap overlay image when available."""
        if result.overlay_frame is not None:
            save_annotated_image("latest_heatmap.jpg", result.overlay_frame, output_dir=output_dir)


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo preserving heatmap.py behavior with Gaussian smoothing."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.20))
    generator = HeatmapGenerator()
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_index = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frame_index += 1
            resized = cv2.resize(frame, DEFAULT_PROCESSING_SIZE)
            info = FrameInfo(
                frame_index=frame_index,
                timestamp_sec=frame_index / fps,
                width=resized.shape[1],
                height=resized.shape[0],
                source_fps=fps,
            )
            detections = detector.detect(resized, info)
            hm_result = generator.update(detections, frame=resized)
            if hm_result.overlay_frame is not None:
                cv2.imshow("Customer Heatmap", hm_result.overlay_frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
