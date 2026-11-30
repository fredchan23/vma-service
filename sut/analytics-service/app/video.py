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
        code = int(self._capture.get(cv2.CAP_PROP_FOURCC))
        self.fourcc = "".join(chr((code >> (8 * i)) & 255) for i in range(4))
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


# ----------------------------------------------------------------------------- upload probe

MAX_LONG_SIDE = 1920
MAX_SHORT_SIDE = 1080
MAX_SECONDS = 60
SUPPORTED = {("mp4", "h264"), ("avi", "MJPG")}  # REQ-OPS-06: MP4 (H.264) and AVI (MJPEG)


class MediaRejected(Exception):
    """An upload that must be refused with a 400 and a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def sniff_container(head: bytes) -> str:
    """Container from the first bytes, ignoring the file name."""
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[4:8] == b"ftyp":
        return "mov" if head[8:12] == b"qt  " else "mp4"
    if head[:4] == bytes([0x1A, 0x45, 0xDF, 0xA3]):
        return "matroska"  # also WebM
    return "unknown"


def probe_media(path: Path) -> None:
    """Accept or refuse an uploaded file; raises MediaRejected (INVALID_MEDIA/UNSUPPORTED_FORMAT).

    OpenCV opens some corrupt files (an AVI with a zeroed RIFF header, an MP4 with a zeroed moov
    box), so a successful open proves little: the container is also sniffed from its magic bytes
    and the first frame must decode. Only the first frame is read, so a truncated file passes
    here and fails later as a job (REQ-ERR-06).
    """
    with path.open("rb") as handle:
        container = sniff_container(handle.read(12))
    if container == "unknown":
        raise MediaRejected("INVALID_MEDIA", "Not a recognisable video file.")
    try:
        reader = VideoReader(path)
    except VideoOpenError as exc:
        raise MediaRejected("INVALID_MEDIA", "The video cannot be opened.") from exc
    with reader:
        if (container, reader.fourcc) not in SUPPORTED:
            raise MediaRejected(
                "UNSUPPORTED_FORMAT",
                f"Unsupported container or codec ({container}/{reader.fourcc.strip()}); "
                "use MP4 (H.264) or AVI (MJPEG).",
            )
        if next(reader.frames(), None) is None or reader.frame_count <= 0:
            raise MediaRejected("INVALID_MEDIA", "The video has no decodable frames.")
        long_side, short_side = max(reader.width, reader.height), min(reader.width, reader.height)
        if long_side > MAX_LONG_SIDE or short_side > MAX_SHORT_SIDE:
            raise MediaRejected(
                "UNSUPPORTED_FORMAT",
                f"Resolution {reader.width}x{reader.height} exceeds 1080p.",
            )
        seconds = reader.frame_count / reader.fps
        if seconds > MAX_SECONDS:
            raise MediaRejected(
                "UNSUPPORTED_FORMAT", f"Duration {seconds:.1f} s exceeds {MAX_SECONDS} s."
            )
