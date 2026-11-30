"""Thin OpenCV video reader: file in, properties and frames out. No detection logic.

Decoding goes through OpenCV's bundled FFmpeg, so the version pin in requirements.txt is part
of the determinism guarantee (REQ-DET-08).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import TracebackType

import cv2
import numpy as np

cv2.setNumThreads(1)


class VideoOpenError(Exception):
    """The file cannot be opened as a video (missing, empty, not a video, corrupt header)."""


class VideoReader:
    """Open a video file and iterate its frames as BGR arrays.

    `frame_count` is what the container header claims; `frames_read` is what was actually
    decoded so far. Comparing the two after reading to the end detects a truncated file
    (REQ-ERR-06); that decision belongs to the caller.
    """

    def __init__(self, path: str | Path) -> None:
        self._capture = cv2.VideoCapture(str(path))
        self.frames_read = 0
        if not self._capture.isOpened():
            self.close()
            raise VideoOpenError(f"cannot open {path} as a video")
        self.fps: float = self._capture.get(cv2.CAP_PROP_FPS)
        self.width = int(self._capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.frame_count = int(self._capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.fps <= 0 or self.width <= 0 or self.height <= 0:
            self.close()
            raise VideoOpenError(f"{path} reports fps={self.fps}, size={self.width}x{self.height}")

    def frames(self) -> Iterator[np.ndarray]:
        """Yield each decoded frame, in order, until the decoder has no more."""
        while True:
            ok, frame = self._capture.read()
            if not ok:
                return
            self.frames_read += 1
            yield frame

    def close(self) -> None:
        self._capture.release()

    def __enter__(self) -> VideoReader:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
