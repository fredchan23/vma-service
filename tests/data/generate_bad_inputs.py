"""Generate the committed bad-input and boundary files in tests/data/bad/ (task 3.1).

Runs inside the test-tools container, called from generate_clips.py so one `gen-clips.sh` run
rebuilds everything. Every file gets a documented `kind`, and generation fails if what OpenCV
measures does not match the kind, so the manifest cannot describe a file that behaves otherwise.

Kinds: empty, not_a_video, invalid (does not open), truncated (opens, fewer frames than the
header claims), unsupported (opens, but not MP4/H.264 or AVI/MJPEG), over_limit (opens, but
beyond 1080p or 60 s), ok_boundary (opens, exactly at a limit and must be accepted).

Not generated here: an oversized upload. A file above MAX_UPLOAD_MB would bloat the repository,
so the API tests build one in memory when they need it.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import cv2
import generate_clips as g

MAX_SECONDS = 60
MAX_LONG_SIDE, MAX_SHORT_SIDE = 1920, 1080

MP4_H264 = ["-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p"]
AVI_MJPEG = ["-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj420p"]


def clip_def(width: int, height: int, fps: int | str, frames: int) -> dict:
    """A small clip with one box; content does not matter, only container, codec and size."""
    box_w = max(2, min(60, width // 4))
    return {
        "id": "bad",
        "width": width,
        "height": height,
        "fps": fps,
        "frames": frames,
        "segments": [{"first": 1, "last": max(1, frames - 2)}],
        "box": {"w": box_w, "h": max(2, height // 2), "speed": 2},
    }


def encode(clip: dict, args: list[str], out: Path) -> None:
    fps = str(clip["fps"])
    size = f"{clip['width']}x{clip['height']}"
    frames = g.render_frames(clip)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", size, "-framerate", fps, "-i", "-",
        *args, "-r", fps, *g.BITEXACT, str(out),
    ]  # fmt: skip
    subprocess.run(cmd, input=b"".join(f.tobytes() for f in frames), check=True)


def sniff_container(head: bytes) -> str:
    """Container from the first bytes, ignoring the file name."""
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[4:8] == b"ftyp":
        return "mov" if head[8:12] == b"qt  " else "mp4"
    if head[:4] == bytes([0x1A, 0x45, 0xDF, 0xA3]):
        return "matroska"  # also WebM
    return "unknown"


def measure(path: Path) -> dict:
    """What OpenCV (the SUT's decoder) sees in the file, plus the sniffed container."""
    container = sniff_container(path.read_bytes()[:12])
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return {"opens": False, "container": container}
    code = int(cap.get(cv2.CAP_PROP_FOURCC))
    info = {
        "opens": True,
        "container": container,
        "fourcc": "".join(chr((code >> (8 * i)) & 255) for i in range(4)),
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": round(cap.get(cv2.CAP_PROP_FPS), 6),
        "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
    }
    frames_read = 0
    while cap.read()[0]:
        frames_read += 1
    cap.release()
    info["frames_read"] = frames_read
    return info


def corrupt(data: bytes, start: int, length: int) -> bytes:
    """Overwrite `length` bytes from `start` (negative start counts from the end) with zeros."""
    start = start if start >= 0 else len(data) + start
    return data[:start] + b"\x00" * length + data[start + length :]


def check(kind: str, name: str, info: dict) -> None:
    opens = info["opens"]
    long_side = max(info.get("width", 0), info.get("height", 0))
    short_side = min(info.get("width", 0), info.get("height", 0))
    seconds = info["frame_count"] / info["fps"] if opens else 0
    within = long_side <= MAX_LONG_SIDE and short_side <= MAX_SHORT_SIDE and seconds <= MAX_SECONDS
    supported = opens and (info["container"], info["fourcc"]) in {("mp4", "h264"), ("avi", "MJPG")}
    expectations = {
        # OpenCV opens an AVI whose RIFF header is zeroed (so the container sniff matters) and
        # an MP4 whose moov box is zeroed (so decoding the first frame matters).
        "invalid": not opens or info["container"] == "unknown" or info["frames_read"] == 0,
        "truncated": supported and 0 < info["frames_read"] < info["frame_count"],
        "unsupported": opens and info["container"] != "unknown" and not supported,
        "over_limit": supported and not within,
        "ok_boundary": supported and within and info["frames_read"] == info["frame_count"] > 0,
    }
    if not expectations[kind]:
        raise SystemExit(f"{name}: kind {kind!r} does not match what OpenCV measured: {info}")


def build(out_dir: Path) -> dict[str, dict]:
    """Write every file to out_dir; returns {name: {kind, ...}} (without hashes)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    specs: dict[str, dict] = {}

    def add(name: str, kind: str, note: str, data: bytes | None = None) -> None:
        path = out_dir / name
        if data is not None:
            path.write_bytes(data)
        specs[name] = {"kind": kind, "note": note}

    def make(name: str, kind: str, note: str, clip: dict, args: list[str]) -> Path:
        path = out_dir / name
        encode(clip, args, path)
        specs[name] = {"kind": kind, "note": note}
        return path

    base = clip_def(320, 240, 25, 60)

    add("empty.mp4", "empty", "zero bytes", b"")
    add("not_a_video.mp4", "not_a_video", "plain text with a video extension",
        b"this is not a video\n" * 200)  # fmt: skip

    mp4 = out_dir / "_base.mp4"
    encode(base, MP4_H264, mp4)
    mp4_bytes = mp4.read_bytes()
    mp4.unlink()
    add("corrupt_header.mp4", "invalid", "first 64 bytes (the ftyp box) zeroed",
        corrupt(mp4_bytes, 0, 64))  # fmt: skip
    add("corrupt_moov.mp4", "invalid",
        "valid ftyp, but the trailing moov box is zeroed; OpenCV opens it, claims 60 frames "
        "and decodes none",
        corrupt(mp4_bytes, -400, 400))  # fmt: skip

    avi = out_dir / "_base.avi"
    encode(base, AVI_MJPEG, avi)
    avi_bytes = avi.read_bytes()
    avi.unlink()
    add("corrupt_header.avi", "invalid",
        "first 64 bytes (the RIFF header) zeroed; OpenCV still opens it but reports a nonsense "
        "frame count",
        corrupt(avi_bytes, 0, 64))  # fmt: skip
    add("truncated.avi", "truncated", "valid header, file cut at 50 percent",
        avi_bytes[: len(avi_bytes) // 2])  # fmt: skip

    fast = out_dir / "_faststart.mp4"
    encode(base, [*MP4_H264, "-movflags", "+faststart"], fast)
    fast_bytes = fast.read_bytes()
    fast.unlink()
    add("truncated.mp4", "truncated", "moov first (faststart), file cut at 50 percent",
        fast_bytes[: len(fast_bytes) // 2])  # fmt: skip

    make("unsupported_vp9.webm", "unsupported", "WebM container, VP9 codec",
         base, ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p"])  # fmt: skip
    make("unsupported_h264.mkv", "unsupported", "Matroska container, H.264 codec",
         base, MP4_H264)  # fmt: skip
    make("unsupported_mpeg4.avi", "unsupported", "AVI container, MPEG-4 part 2 codec",
         base, ["-c:v", "mpeg4"])  # fmt: skip
    make("unsupported_mjpeg.mp4", "unsupported", "MP4 container, MJPEG codec",
         base, ["-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj420p"])  # fmt: skip
    make("unsupported_h264.avi", "unsupported", "AVI container, H.264 codec",
         base, MP4_H264)  # fmt: skip

    make("over_2560x1440.mp4", "over_limit", "2560x1440, above 1080p",
         clip_def(2560, 1440, 25, 3), MP4_H264)  # fmt: skip
    make("over_width_1922x1080.mp4", "over_limit", "long side 1922 exceeds 1920",
         clip_def(1922, 1080, 25, 3), MP4_H264)  # fmt: skip
    make("over_height_1920x1082.mp4", "over_limit", "short side 1082 exceeds 1080",
         clip_def(1920, 1082, 25, 3), MP4_H264)  # fmt: skip
    make("over_61s.avi", "over_limit", "61 frames at 1 fps = 61 s",
         clip_def(320, 240, 1, 61), AVI_MJPEG)  # fmt: skip
    make("over_60_5s.avi", "over_limit", "121 frames at 2 fps = 60.5 s",
         clip_def(320, 240, 2, 121), AVI_MJPEG)  # fmt: skip

    make("ok_1920x1080.mp4", "ok_boundary", "exactly 1920x1080",
         clip_def(1920, 1080, 25, 3), MP4_H264)  # fmt: skip
    make("ok_portrait_1080x1920.mp4", "ok_boundary", "portrait, long side 1920 short side 1080",
         clip_def(1080, 1920, 25, 3), MP4_H264)  # fmt: skip
    make("ok_60s.avi", "ok_boundary", "60 frames at 1 fps = exactly 60 s",
         clip_def(320, 240, 1, 60), AVI_MJPEG)  # fmt: skip
    return specs


def generate(out_dir: Path) -> dict[str, dict]:
    """Build every bad input, verify it behaves as documented, return manifest entries."""
    specs = build(out_dir)
    manifest = {}
    for name, spec in sorted(specs.items()):
        path = out_dir / name
        info = measure(path)
        if spec["kind"] in ("empty", "not_a_video"):
            if info["opens"] or info["container"] != "unknown":
                raise SystemExit(f"{name}: expected an unrecognisable file, measured {info}")
        else:
            check(spec["kind"], name, info)
        manifest[name] = {
            **spec,
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "measured": info,
        }
    return manifest
