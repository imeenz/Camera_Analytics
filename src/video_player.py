"""Basic OpenCV video preprocessing demo guarded against import-time execution."""

from __future__ import annotations

import time

import cv2

from .config.settings import PathConfig
from .utils.logging_config import get_logger

logger = get_logger(__name__)


def run_demo(video_path: str | None = None) -> None:
    """Display original, grayscale, blurred, and edge-detected frames for a sample video."""
    resolved = video_path or str(PathConfig().default_video)
    cap = cv2.VideoCapture(resolved)
    if not cap.isOpened():
        logger.error("Could not open video: %s", resolved)
        return

    prev_time = 0.0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                logger.info("Video ended.")
                break

            resized = cv2.resize(frame, (1000, 600))
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
            blurred = cv2.GaussianBlur(gray, (7, 7), 0)
            edges = cv2.Canny(blurred, 50, 150)

            current_time = time.time()
            fps = 1.0 / (current_time - prev_time) if prev_time != 0.0 else 0.0
            prev_time = current_time

            cv2.putText(
                resized,
                f"FPS: {int(fps)}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                1,
                (0, 255, 0),
                2,
            )

            cv2.imshow("Original Video", resized)
            cv2.imshow("Grayscale", gray)
            cv2.imshow("Blurred", blurred)
            cv2.imshow("Edges", edges)

            if cv2.waitKey(25) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    run_demo()
