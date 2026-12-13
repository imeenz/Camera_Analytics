"""Annotated video writer with codec fallback and optional H.264 browser transcoding."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from types import TracebackType
from typing import Sequence

import cv2
import numpy as np

from ..utils.logging_config import get_logger

logger = get_logger(__name__)

BROWSER_CODECS = frozenset({"avc1", "H264", "X264"})


def transcode_to_browser_h264(
    input_path: Path,
    output_path: Path | None = None,
) -> tuple[bool, str]:
    """Transcode a video to browser-compatible H.264 (yuv420p + faststart) if ffmpeg exists."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        return False, "ffmpeg binary not found on PATH; cannot transcode to browser H.264."

    target = output_path or input_path.with_name(f"{input_path.stem}_h264{input_path.suffix}")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_path),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(target),
    ]
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            return False, f"ffmpeg failed (exit {completed.returncode}): {completed.stderr.strip()}"
        if output_path is None:
            target.replace(input_path)
        return True, "Transcoded to H.264 (yuv420p + faststart)."
    except Exception as exc:
        return False, f"ffmpeg invocation error: {exc}"


class AnnotatedVideoWriter:
    """Safely writes annotated BGR frames to an MP4 file with codec fallback."""

    def __init__(
        self,
        output_path: Path | str,
        fps: float = 30.0,
        preferred_codecs: Sequence[str] = ("avc1", "mp4v"),
    ) -> None:
        self.output_path = Path(output_path)
        self.fps = fps if fps > 0.0 else 30.0
        self.preferred_codecs = tuple(preferred_codecs) or ("mp4v",)
        self._writer: cv2.VideoWriter | None = None
        self._frame_size: tuple[int, int] | None = None
        self.codec_used: str | None = None
        self.frames_written: int = 0

    @property
    def browser_compatible(self) -> bool:
        """Whether the selected codec is H.264-family (note: faststart requires ffmpeg)."""
        return self.codec_used in BROWSER_CODECS

    def _init_writer(self, width: int, height: int) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        for codec in self.preferred_codecs:
            if len(codec) != 4:
                continue
            fourcc = cv2.VideoWriter_fourcc(*codec)
            writer = cv2.VideoWriter(str(self.output_path), fourcc, self.fps, (width, height))
            if writer is not None and writer.isOpened():
                self._writer = writer
                self._frame_size = (width, height)
                self.codec_used = codec
                logger.info(
                    "Initialized AnnotatedVideoWriter '%s' (%dx%d @ %.2ffps, codec=%s)",
                    self.output_path.name,
                    width,
                    height,
                    self.fps,
                    codec,
                )
                return
            if writer is not None:
                writer.release()

        raise OSError(
            f"Failed to initialize VideoWriter for '{self.output_path}' with codecs {self.preferred_codecs}"
        )

    def write(self, frame: np.ndarray) -> None:
        """Write a single BGR frame, resizing only if dimensions change mid-stream."""
        if frame is None or frame.size == 0:
            return
        h, w = frame.shape[:2]
        if self._writer is None:
            self._init_writer(w, h)

        assert self._writer is not None and self._frame_size is not None
        target_w, target_h = self._frame_size
        out_frame = cv2.resize(frame, (target_w, target_h)) if (w, h) != (target_w, target_h) else frame
        self._writer.write(out_frame)
        self.frames_written += 1

    def close(self) -> None:
        """Release the underlying VideoWriter safely."""
        if self._writer is not None:
            try:
                self._writer.release()
            finally:
                self._writer = None

    def __enter__(self) -> AnnotatedVideoWriter:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()
