"""Video reader on the committed ground-truth clips (REQ-DET-08, REQ-OPS-06, REQ-ERR-02/06)."""

import json
import sys
from pathlib import Path

import cv2
import pytest

from app.video import VideoOpenError, VideoReader

DATA = Path(__file__).resolve().parents[1] / "data"
sys.path.insert(0, str(DATA))

import expected  # noqa: E402

pytestmark = pytest.mark.clips

CLIPS = {c["id"]: c for c in expected.load_clips()}
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))["clips"]
# Uncompressed AVI is gitignored (large), so it exists only after gen-clips.sh has run.
ENTRIES = [name for name, info in MANIFEST.items() if "skipped" not in info]


def clip_path(name: str) -> Path:
    path = DATA / "clips" / name
    if not path.exists():
        pytest.skip(f"{name} not generated here (run scripts/gen-clips.sh)")
    return path


@pytest.mark.req("REQ-OPS-06")
@pytest.mark.parametrize("name", ENTRIES)
def test_reads_every_clip_reporting_properties_as_opencv_does(name):
    clip = CLIPS[name.split("__")[0]]
    with VideoReader(clip_path(name)) as reader:
        assert (reader.width, reader.height) == (clip["width"], clip["height"])
        assert reader.fps == pytest.approx(float(expected.parse_fps(clip["fps"])), abs=1e-3)
        assert reader.frame_count == clip["frames"]


@pytest.mark.req("REQ-OPS-06")
@pytest.mark.parametrize("name", ENTRIES)
def test_yields_exactly_the_frames_present_as_bgr_arrays(name):
    clip = CLIPS[name.split("__")[0]]
    with VideoReader(clip_path(name)) as reader:
        frames = list(reader.frames())
        assert len(frames) == clip["frames"] == reader.frames_read == reader.frame_count
    assert all(f.shape == (clip["height"], clip["width"], 3) and f.dtype == "uint8" for f in frames)


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize("name", ["single_box__mjpeg.avi", "single_box__h264-lossless.mp4"])
def test_frames_come_in_order_with_the_box_where_the_clip_definition_says(name):
    first, last = (
        CLIPS["single_box"]["segments"][0]["first"],
        CLIPS["single_box"]["segments"][0]["last"],
    )
    with VideoReader(clip_path(name)) as reader:
        brightest = [int(f.max()) for f in reader.frames()]
    assert all(b < 60 for b in brightest[:first])  # empty background
    assert all(b > 200 for b in brightest[first : last + 1])  # box visible
    assert all(b < 60 for b in brightest[last + 1 :])


@pytest.mark.req("REQ-DET-08")
def test_decoding_is_repeatable():
    path = clip_path("single_box__h264-crf23.mp4")
    runs = []
    for _ in range(2):
        with VideoReader(path) as reader:
            runs.append([f.tobytes() for f in reader.frames()])
    assert runs[0] == runs[1]


@pytest.mark.req("REQ-DET-08")
def test_opencv_threads_are_fixed_to_one():
    assert cv2.getNumThreads() == 1


@pytest.mark.req("REQ-ERR-02")
def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(VideoOpenError):
        VideoReader(tmp_path / "nope.mp4")


@pytest.mark.req("REQ-ERR-01")
def test_zero_byte_file_is_rejected(tmp_path):
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(VideoOpenError):
        VideoReader(empty)


@pytest.mark.req("REQ-ERR-02")
def test_not_a_video_is_rejected(tmp_path):
    text = tmp_path / "notes.mp4"
    text.write_text("this is not a video\n" * 100, encoding="utf-8")
    with pytest.raises(VideoOpenError):
        VideoReader(text)


@pytest.mark.req("REQ-ERR-06")
def test_truncated_avi_reports_fewer_frames_read_than_the_header_claims(tmp_path):
    source = clip_path("single_box__mjpeg.avi").read_bytes()
    cut = tmp_path / "cut.avi"
    cut.write_bytes(source[: len(source) // 2])
    try:
        reader = VideoReader(cut)
    except VideoOpenError:
        pytest.skip(
            "OpenCV refuses this truncated AVI at open; the service maps that to INVALID_MEDIA"
        )
    with reader:
        list(reader.frames())
        assert reader.frames_read < reader.frame_count
