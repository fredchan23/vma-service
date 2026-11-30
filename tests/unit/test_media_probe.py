"""probe_media: the upload gatekeeper, tested directly on the committed files (REQ-ERR-02/03/10)."""

import json
from pathlib import Path

import pytest

from app.video import MediaRejected, VideoReader, probe_media, sniff_container

DATA = Path(__file__).resolve().parents[1] / "data"
BAD = DATA / "bad"
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))

pytestmark = pytest.mark.clips

REJECTED_AS = {
    "empty": "INVALID_MEDIA",  # the route checks for an empty file before probing
    "not_a_video": "INVALID_MEDIA",
    "invalid": "INVALID_MEDIA",
    "unsupported": "UNSUPPORTED_FORMAT",
    "over_limit": "UNSUPPORTED_FORMAT",
}
ACCEPTED_KINDS = {"ok_boundary", "truncated"}  # a truncated file fails later, as a job
BAD_INPUTS = MANIFEST["bad_inputs"]


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize(
    "name", [n for n, v in sorted(BAD_INPUTS.items()) if v["kind"] in REJECTED_AS]
)
def test_rejected_files_get_the_documented_code(name):
    with pytest.raises(MediaRejected) as raised:
        probe_media(BAD / name)
    assert raised.value.code == REJECTED_AS[BAD_INPUTS[name]["kind"]]
    assert str(raised.value)


@pytest.mark.req("REQ-ERR-10")
@pytest.mark.parametrize(
    "name", [n for n, v in sorted(BAD_INPUTS.items()) if v["kind"] in ACCEPTED_KINDS]
)
def test_boundary_and_truncated_files_pass_the_probe(name):
    probe_media(BAD / name)


@pytest.mark.req("REQ-OPS-06")
@pytest.mark.parametrize("name", sorted(n for n, i in MANIFEST["clips"].items() if "sha256" in i))
def test_every_supported_ground_truth_clip_passes_the_probe(name):
    probe_media(DATA / "clips" / name)


@pytest.mark.req("REQ-ERR-02")
def test_missing_file_is_not_a_media_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        probe_media(tmp_path / "nope.mp4")


@pytest.mark.req("REQ-ERR-03")
@pytest.mark.parametrize(
    ("head", "container"),
    [
        (b"RIFF\x00\x00\x00\x00AVI LIST", "avi"),
        (b"\x00\x00\x00\x20ftypisom", "mp4"),
        (b"\x00\x00\x00\x14ftypqt  ", "mov"),
        (bytes([0x1A, 0x45, 0xDF, 0xA3]) + b"\x00" * 8, "matroska"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "unknown"),
        (b"", "unknown"),
        (b"plain text", "unknown"),
    ],
)
def test_container_is_sniffed_from_magic_bytes(head, container):
    assert sniff_container(head) == container


@pytest.mark.req("REQ-DET-08")
@pytest.mark.parametrize(
    ("name", "fourcc"),
    [("single_box__mjpeg.avi", "MJPG"), ("single_box__h264-crf23.mp4", "h264")],
)
def test_reader_reports_the_codec_opencv_sees(name, fourcc):
    with VideoReader(DATA / "clips" / name) as reader:
        assert reader.fourcc == fourcc


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize(
    "head",
    [b"\x00\x00\x00\x20ftypisom", b"RIFF\x00\x00\x00\x00AVI "],
    ids=["mp4 signature", "avi signature"],
)
def test_valid_signature_followed_by_garbage_is_invalid_media(tmp_path, head):
    path = tmp_path / "signature_only.bin"
    path.write_bytes(head + b"\xde\xad\xbe\xef" * 64)
    with pytest.raises(MediaRejected) as raised:
        probe_media(path)
    assert raised.value.code == "INVALID_MEDIA"
