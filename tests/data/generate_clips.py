"""Render every clip in clips.yaml in each candidate codec, and write expected.json + manifest.

Runs inside the test-tools container (see scripts/gen-clips.sh); ffmpeg comes from the image.
  python tests/data/generate_clips.py           write clips, expected.json, manifest.json
  python tests/data/generate_clips.py --check   regenerate in a temp dir and compare with the
                                                committed manifest.json and expected.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
BACKGROUND = 30
BOX_COLOUR = 255

# name -> (file extension, ffmpeg encoder arguments). One thread and bitexact flags keep the
# output bytes identical from run to run.
BITEXACT = ["-fflags", "+bitexact", "-flags:v", "+bitexact", "-threads", "1"]
CODECS: dict[str, tuple[str, list[str]]] = {
    "mjpeg": ("avi", ["-c:v", "mjpeg", "-q:v", "1", "-pix_fmt", "yuvj420p"]),
    "raw": ("avi", ["-c:v", "rawvideo", "-pix_fmt", "bgr24"]),
    "h264-lossless": ("mp4", ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p"]),
    "h264-crf23": ("mp4", ["-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p"]),
}
NEEDS_EVEN_SIZE = {"h264-lossless", "h264-crf23"}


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


def probe(path: Path) -> dict:
    """Decode with OpenCV, as the SUT will, and report what it sees."""
    cap = cv2.VideoCapture(str(path))
    count = 0
    while cap.read()[0]:
        count += 1
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return {"decoded_frames": count, "decoded_fps": round(fps, 6)}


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


def generate(out_dir: Path, clips: list[dict]) -> dict:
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
            name = f"{clip['id']}__{codec}.{ext}"
            if odd and codec in NEEDS_EVEN_SIZE:
                manifest["clips"][name] = {"skipped": "yuv420p H.264 needs even dimensions"}
                continue
            path = out_dir / name
            encode(clip, frames, codec, path)
            info = {"sha256": sha256(path), "bytes": path.stat().st_size, **probe(path)}
            if info["decoded_frames"] != clip["frames"]:
                raise SystemExit(f"{name}: decoded {info['decoded_frames']} of {clip['frames']}")
            manifest["clips"][name] = info
    return manifest


def dump(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    clips = expected.load_clips()
    bad = {c["id"]: p for c in clips if (p := expected.geometry_problems(c))}
    if bad:
        raise SystemExit(f"clip geometry problems: {bad}")

    expected_json = dump(build_expected(clips))
    if not args.check:
        (DATA_DIR / "expected.json").write_text(expected_json, encoding="utf-8", newline="\n")
        manifest = generate(CLIPS_DIR, clips)
        (DATA_DIR / "manifest.json").write_text(dump(manifest), encoding="utf-8", newline="\n")
        print(f"wrote {len(manifest['clips'])} clip entries to {CLIPS_DIR}")
        return 0

    problems = []
    if (DATA_DIR / "expected.json").read_text(encoding="utf-8") != expected_json:
        problems.append("expected.json differs from the oracle")
    committed = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        fresh = generate(Path(tmp), clips)
    for key in ("ffmpeg", "opencv"):
        if fresh[key] != committed[key]:
            problems.append(f"{key}: {committed[key]!r} -> {fresh[key]!r}")
    for name in sorted(set(fresh["clips"]) | set(committed["clips"])):
        if fresh["clips"].get(name) != committed["clips"].get(name):
            problems.append(f"{name}: differs from manifest")
    for problem in problems:
        print("check:", problem, file=sys.stderr)
    print("check: " + ("FAILED" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
