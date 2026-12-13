"""CLI entry point for running the unified Camera Analytics CV pipeline."""

from __future__ import annotations

import argparse

import cv2

from src.config.settings import AnalyticsConfig, DetectorConfig, PathConfig
from src.core.pipeline import AnalyticsPipeline
from src.utils.logging_config import get_logger

logger = get_logger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Camera Analytics CV Pipeline")
    parser.add_argument(
        "--video",
        default=str(PathConfig().default_video),
        help="Path to input video file (default: data/videos/store.mp4)",
    )
    parser.add_argument(
        "--model",
        default="yolov8n.pt",
        choices=("yolov8n.pt", "yolov8s.pt"),
        help="YOLO model weights to use (default: yolov8n.pt)",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional maximum number of frames to process",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Display annotated OpenCV window while processing",
    )
    parser.add_argument(
        "--persist",
        action="store_true",
        help="Persist CSV metrics and snapshot images to data/analytics/",
    )
    args = parser.parse_args()

    config = AnalyticsConfig(detector=DetectorConfig(model_name=args.model))
    pipeline = AnalyticsPipeline(
        config=config,
        render_annotations=args.show or args.persist,
    )

    last_result = None
    try:
        for result in pipeline.iter_video_file(
            video_path=args.video,
            max_frames=args.max_frames,
            persist_metrics=args.persist,
        ):
            last_result = result
            if args.show and result.annotated_frame is not None:
                cv2.imshow("Camera Analytics Pipeline", result.annotated_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        if args.show:
            cv2.destroyAllWindows()

    if last_result is not None:
        logger.info(
            "Processed %d frames | Occupancy=%s | Entered=%s | Exited=%s | Queue=%s",
            last_result.frame_info.frame_index,
            last_result.occupancy.occupancy if last_result.occupancy else "n/a",
            last_result.entry_exit.entered_total if last_result.entry_exit else "n/a",
            last_result.entry_exit.exited_total if last_result.entry_exit else "n/a",
            last_result.queue.queue_size if last_result.queue else "n/a",
        )
    else:
        logger.info("Camera Analytics System Ready (0 frames processed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
