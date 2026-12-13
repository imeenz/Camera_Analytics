"""Reusable YOLO person detector decoupled from video I/O and display."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from ..config.settings import DEFAULT_PROCESSING_SIZE, DetectorConfig, PathConfig
from ..core.model_manager import ModelManager, get_default_model_manager
from ..core.schemas import BoundingBox, Detection, DetectionResult, FrameInfo
from ..utils.logging_config import get_logger

logger = get_logger(__name__)


class PersonDetector:
    """Runs YOLO inference to detect people (class 0 by default) in a single frame."""

    def __init__(
        self,
        config: DetectorConfig | None = None,
        model_manager: ModelManager | None = None,
        model: Any | None = None,
    ) -> None:
        self.config = config or DetectorConfig()
        self._model_manager = model_manager or get_default_model_manager()
        self._injected_model = model

    @property
    def model(self) -> Any:
        """Lazily obtain the underlying YOLO model via ModelManager or injected mock."""
        if self._injected_model is not None:
            return self._injected_model
        return self._model_manager.get_model(
            model_name=self.config.model_name,
            device=self.config.device,
        )

    def detect(
        self,
        frame: np.ndarray,
        frame_info: FrameInfo | None = None,
    ) -> DetectionResult:
        """Run person detection on a BGR frame and return a DetectionResult."""
        if frame is None or frame.size == 0:
            raise ValueError("Input frame is empty or None.")

        height, width = frame.shape[:2]
        info = frame_info or FrameInfo(
            frame_index=0,
            timestamp_sec=0.0,
            width=width,
            height=height,
        )

        predict_kwargs: dict[str, Any] = {
            "classes": list(self.config.classes),
            "conf": self.config.conf_threshold,
            "verbose": False,
        }
        if self.config.imgsz is not None:
            predict_kwargs["imgsz"] = self.config.imgsz

        results = self.model(frame, **predict_kwargs)
        detections: list[Detection] = []

        if results:
            result0 = results[0]
            boxes = getattr(result0, "boxes", None)
            names = getattr(result0, "names", None) or {}
            if boxes is not None and len(boxes) > 0:
                xyxy_arr = boxes.xyxy.cpu().numpy()
                conf_arr = boxes.conf.cpu().numpy()
                cls_arr = boxes.cls.cpu().numpy().astype(int)

                for xyxy, conf, cls_id in zip(xyxy_arr, conf_arr, cls_arr):
                    x1, y1, x2, y2 = (float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3]))
                    class_name = str(names.get(int(cls_id), "person"))
                    detections.append(
                        Detection(
                            bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
                            confidence=float(conf),
                            class_id=int(cls_id),
                            class_name=class_name,
                        )
                    )

        return DetectionResult(frame_info=info, detections=detections)

    @staticmethod
    def draw_detections(frame: np.ndarray, result: DetectionResult) -> np.ndarray:
        """Draw detection bounding boxes and confidence labels onto a copy of frame."""
        annotated = frame.copy()
        for det in result.detections:
            x1, y1, x2, y2 = (
                int(det.bbox.x1),
                int(det.bbox.y1),
                int(det.bbox.x2),
                int(det.bbox.y2),
            )
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
            label = f"{det.class_name} {det.confidence:.2f}"
            cv2.putText(
                annotated,
                label,
                (x1, max(15, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2,
            )
        return annotated


def run_demo(video_path: str | None = None) -> None:
    """Interactive demo reproducing the original person_detection.py preview."""
    paths = PathConfig()
    resolved_video = video_path or str(paths.default_video)
    cap = cv2.VideoCapture(resolved_video)
    if not cap.isOpened():
        logger.error("Error opening video: %s", resolved_video)
        return

    detector = PersonDetector(DetectorConfig(model_name="yolov8n.pt", conf_threshold=0.25))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_index = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                logger.info("Video ended.")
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
            annotated = detector.draw_detections(resized, detections)
            cv2.imshow("People Detection", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
