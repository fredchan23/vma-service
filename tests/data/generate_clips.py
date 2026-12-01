"""Render every clip in clips.yaml in each candidate codec, and write expected.json + manifest.

Runs inside the test-tools container (see scripts/gen-clips.sh); ffmpeg comes from the image.
Frames are drawn in NumPy and FFmpeg only encodes them. The ffmpeg version is printed on every
run. Regenerating is a deliberate act: the committed clips are the test input, and tests never
call this tool.

  python tests/data/generate_clips.py           write clips, expected.json, manifest.json
  python tests/data/generate_clips.py --perf    write only the 30 s 720p performance clip into
                                                tests/data/perf/ and record it in manifest.json
  python tests/data/generate_clips.py --verify  regenerate the lossless clips in a temp dir and
                                                compare decoded-frame hashes with manifest.json;
                                                a difference is a warning, not a failure
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import expected  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent
CLIPS_DIR = DATA_DIR / "clips"
BAD_DIR = DATA_DIR / "bad"
BACKGROUND = 30
BOX_COLOUR = 255

# name -> (file extension, ffmpeg encoder arguments). One thread and bitexact flags keep the
# output bytes identical from run to run on one ffmpeg build.
# h264-lossless is 4:4:4 at qp 0: no chroma subsampling and no quantisation, so the decoded
# pixels equal the NumPy frames whatever the ffmpeg version. The other two are lossy.
BITEXACT = ["-fflags", "+bitexact", "-flags:v", "+bitexact", "-threads", "1"]
CODECS: dict[str, tuple[str, list[str]]] = {
    "mjpeg": ("avi", ["-c:v", "mjpeg", "-q:v", "1", "-pix_fmt", "yuvj420p"]),
    "h264-lossless": ("mp4", ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p"]),
    "h264-crf23": ("mp4", ["-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p"]),
}
LOSSLESS = {"h264-lossless"}
NEEDS_EVEN_SIZE = {"h264-crf23"}  # yuv420p; 4:4:4 has no such limit


def render_frames(clip: dict) -> list[np.ndarray]:
    """Flat background, one high-contrast box per visible segment, moving every frame."""
    box = clip["box"]
    y = (clip["height"] - box["h"]) // 2
    frames = []
    for index in range(clip["frames"]):
        frame = np.full((clip["height"], clip["width"], 3), BACKGROUND, dtype=np.uint8)
        for seg in clip["segments"]:
            if seg["first"] <= index <= seg["last"]:
                moving = seg.get("moving", True)
                x = expected.BOX_X0 + (box["speed"] * (index - seg["first"]) if moving else 0)
                frame[y : y + box["h"], x : x + box["w"]] = BOX_COLOUR
        frames.append(frame)
    return frames


def encode(clip: dict, frames: list[np.ndarray], codec: str, out: Path) -> None:
    _, codec_args = CODECS[codec]
    fps = str(clip["fps"])
    size = f"{clip['width']}x{clip['height']}"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", size, "-framerate", fps, "-i", "-",
        *codec_args, "-r", fps, *BITEXACT, str(out),
    ]  # fmt: skip
    subprocess.run(cmd, input=b"".join(f.tobytes() for f in frames), check=True)


def decode(path: Path) -> tuple[list[np.ndarray], float]:
    """Decode with OpenCV, as the SUT will."""
    cap = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return frames, fps


def frames_digest(frames: list[np.ndarray]) -> str:
    """SHA-256 over the raw pixels of every frame: the file-format-independent identity."""
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(frame.tobytes())
    return digest.hexdigest()


def probe(path: Path) -> dict:
    frames, fps = decode(path)
    return {
        "decoded_frames": len(frames),
        "decoded_fps": round(fps, 6),
        "frames_sha256": frames_digest(frames),
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_expected(clips: list[dict]) -> dict:
    result = {}
    for clip in clips:
        result[clip["id"]] = {
            "width": clip["width"],
            "height": clip["height"],
            "fps": str(clip["fps"]),
            "frames": clip["frames"],
            "events": {
                level: [vars(e) for e in expected.expected_events(clip, level)]
                for level in expected.SENSITIVITIES
            },
        }
    return result


def generate(out_dir: Path, clips: list[dict], only_lossless: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "ffmpeg": Path("/opt/ffmpeg-version.txt").read_text(encoding="utf-8").strip(),
        "opencv": cv2.__version__,
        "clips": {},
    }
    for clip in clips:
        frames = render_frames(clip)
        odd = clip["width"] % 2 or clip["height"] % 2
        for codec, (ext, _) in CODECS.items():
            if only_lossless and codec not in LOSSLESS:
                continue
            name = f"{clip['id']}__{codec}.{ext}"
            if odd and codec in NEEDS_EVEN_SIZE:
                manifest["clips"][name] = {"skipped": "yuv420p H.264 needs even dimensions"}
                continue
            path = out_dir / name
            encode(clip, frames, codec, path)
            info = {
                "lossless": codec in LOSSLESS,
                "sha256": sha256(path),
                "bytes": path.stat().st_size,
                **probe(path),
            }
            if info["decoded_frames"] != clip["frames"]:
                raise SystemExit(f"{name}: decoded {info['decoded_frames']} of {clip['frames']}")
            manifest["clips"][name] = info
    return manifest


PERF_DIR = DATA_DIR / "perf"
PERF_CLIP = {
    "name": "realtime_720p_30s.mp4",
    "width": 1280,
    "height": 720,
    "fps": 30,
    "frames": 900,
}
# Frame ranges (inclusive) in which the box moves; the rest is still background.
PERF_MOTION = [(30, 220), (400, 560), (700, 850)]


def generate_perf_clip(out_dir: Path) -> dict:
    """A 30 s, 720p, 30 fps lossy H.264 clip for the real-time check.

    Frames are streamed to ffmpeg one at a time: 900 frames at 720p would be 2.4 GB in memory.
    The content is not a ground-truth clip (no oracle expectations); only its size and length
    matter, so it never appears in expected.json or the tier table.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    clip = PERF_CLIP
    path = out_dir / clip["name"]
    size = f"{clip['width']}x{clip['height']}"
    fps = str(clip["fps"])
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", size, "-framerate", fps, "-i", "-",
        *CODECS["h264-crf23"][1], "-r", fps, *BITEXACT, str(path),
    ]  # fmt: skip
    box, y = 80, (clip["height"] - 80) // 2
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for index in range(clip["frames"]):
            frame = np.full((clip["height"], clip["width"], 3), BACKGROUND, dtype=np.uint8)
            for first, last in PERF_MOTION:
                if first <= index <= last:
                    x = 100 + 4 * (index - first)
                    frame[y : y + box, x : x + box] = BOX_COLOUR
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    if proc.returncode:
        raise SystemExit(f"ffmpeg failed with exit code {proc.returncode}")
    info = {"sha256": sha256(path), "bytes": path.stat().st_size, **probe(path)}
    if info["decoded_frames"] != clip["frames"]:
        raise SystemExit(f"{clip['name']}: decoded {info['decoded_frames']} of {clip['frames']}")
    return {clip["name"]: {**{k: clip[k] for k in ("width", "height", "fps")}, **info}}


def dump(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def verify(clips: list[dict]) -> int:
    """Drift check: warn (never fail) if lossless clips no longer regenerate to the same pixels."""
    committed = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        fresh = generate(Path(tmp), clips, only_lossless=True)
    warnings = []
    if fresh["ffmpeg"] != committed["ffmpeg"]:
        warnings.append(f"ffmpeg changed: {committed['ffmpeg']!r} -> {fresh['ffmpeg']!r}")
    for name, info in sorted(fresh["clips"].items()):
        old = committed["clips"].get(name, {})
        if info.get("frames_sha256") != old.get("frames_sha256"):
            warnings.append(f"{name}: decoded frames differ from the manifest")
    for warning in warnings:
        print(f"WARNING: {warning}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=Clip generator drift::{warning}")
    if warnings:
        print(
            "WARNING: the generator environment changed. The committed clips are still the "
            "test input and still valid; regenerate deliberately with scripts/gen-clips.sh "
            "only if you want the new output."
        )
    else:
        print(f"verify: {len(fresh['clips'])} lossless clips regenerate to identical frames")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--perf", action="store_true")
    args = parser.parse_args()

    version = Path("/opt/ffmpeg-version.txt").read_text(encoding="utf-8").strip()
    print(f"generator: {version}; OpenCV {cv2.__version__}")

    if args.perf:
        manifest_path = DATA_DIR / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["perf_clips"] = generate_perf_clip(PERF_DIR)
        manifest_path.write_text(dump(manifest), encoding="utf-8", newline="\n")
        print(f"wrote {PERF_DIR / PERF_CLIP['name']}")
        return 0

    clips = expected.load_clips()
    bad = {c["id"]: p for c in clips if (p := expected.geometry_problems(c))}
    if bad:
        raise SystemExit(f"clip geometry problems: {bad}")

    if args.verify:
        return verify(clips)

    expected_json = dump(build_expected(clips))
    (DATA_DIR / "expected.json").write_text(expected_json, encoding="utf-8", newline="\n")
    manifest = generate(CLIPS_DIR, clips)
    import generate_bad_inputs  # imported late: it imports this module

    manifest["bad_inputs"] = generate_bad_inputs.generate(BAD_DIR)
    (DATA_DIR / "manifest.json").write_text(dump(manifest), encoding="utf-8", newline="\n")
    print(
        f"wrote {len(manifest['clips'])} clip entries to {CLIPS_DIR} "
        f"and {len(manifest['bad_inputs'])} bad inputs to {BAD_DIR}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
