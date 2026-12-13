"""CLI entry point for running unified Camera Analytics sessions across all sources."""

from __future__ import annotations

import argparse

import cv2

from src.config.settings import (
    AnalyticsConfig,
    DetectorConfig,
    PathConfig,
    ProcessingConfig,
    RTSPConfig,
    WebcamConfig,
)
from src.core.session_manager import ProcessingSessionManager
from src.sources.source_factory import create_video_source
from src.utils.logging_config import get_logger

logger = get_logger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Camera Analytics Unified Processing CLI")
    parser.add_argument(
        "--source-type",
        default="sample",
        choices=("file", "sample", "webcam", "rtsp"),
        help="Video source type (default: sample)",
    )
    parser.add_argument(
        "--source",
        "--video",
        dest="source",
        default=str(PathConfig().default_video),
        help="Video file path, webcam index (e.g. 0), or RTSP URL",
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
        "--frame-stride",
        type=int,
        default=1,
        help="Process every Nth frame (default: 1)",
    )
    parser.add_argument(
        "--session-id",
        default=None,
        help="Optional explicit session ID for output artifacts",
    )
    parser.add_argument(
        "--rtsp-transport",
        default="tcp",
        choices=("tcp", "udp"),
        help="RTSP transport protocol (default: tcp)",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Display annotated OpenCV preview window while processing",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Disable saving video/heatmap/JSON/CSV outputs",
    )
    args = parser.parse_args()

    if args.source_type == "webcam":
        video_source = create_video_source(
            "webcam",
            args.source,
            webcam_config=WebcamConfig(device_index=int(args.source)),
        )
    elif args.source_type == "rtsp":
        video_source = create_video_source(
            "rtsp",
            args.source,
            rtsp_config=RTSPConfig(url=args.source, transport=args.rtsp_transport),
        )
    else:
        video_source = create_video_source(args.source_type, args.source)

    analytics_cfg = AnalyticsConfig(detector=DetectorConfig(model_name=args.model))
    processing_cfg = ProcessingConfig(
        frame_stride=args.frame_stride,
        max_frames=args.max_frames,
        save_annotated_video=not args.no_export,
        save_heatmap=not args.no_export,
        save_json_summary=not args.no_export,
        save_csv_exports=not args.no_export,
    )

    manager = ProcessingSessionManager()
    session = manager.create_session(
        source=video_source,
        analytics_config=analytics_cfg,
        processing_config=processing_cfg,
        session_id=args.session_id,
    )

    def _on_frame(res) -> None:
        if args.show and res.annotated_frame is not None:
            cv2.imshow("Camera Analytics", res.annotated_frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                manager.stop_session(session.session_id)

    try:
        manager.run_session(session.session_id, on_frame=_on_frame if args.show else None)
    finally:
        if args.show:
            cv2.destroyAllWindows()

    snap = session.snapshot()
    logger.info(
        "Session %s finished | status=%s | frames=%d | fps=%.2f | outputs=%s",
        snap.session_id,
        snap.status,
        snap.processed_frames,
        snap.processing_fps,
        snap.outputs.session_dir if snap.outputs else None,
    )
    if snap.status == "failed":
        logger.error("Session error: %s", snap.error_message)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
