"""Upload validation: REQ-ERR-01..05 and 10 on POST /v1/jobs.

Order of checks: sensitivity (422), then size (413), then empty (400), then media probe (400).
Every rejection must leave no job row and no temp file behind.
"""

import http.client
import json

import httpx
import pytest
from helpers import CLIPS_DIR, REPO_ROOT, compose, upload, wait_for_job

BAD = REPO_ROOT / "tests" / "data" / "bad"
MANIFEST = json.loads((REPO_ROOT / "tests" / "data" / "manifest.json").read_text(encoding="utf-8"))
BAD_INPUTS = MANIFEST["bad_inputs"]
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # MAX_UPLOAD_MB default 50, read as MiB (see spec)


def names_of(kind: str) -> list[str]:
    return sorted(n for n, v in BAD_INPUTS.items() if v["kind"] == kind)


def send(analytics, name: str, content: bytes | None = None, sensitivity: str | None = None):
    data = {} if sensitivity is None else {"sensitivity": sensitivity}
    body = (BAD / name).read_bytes() if content is None else content
    files = {"file": (name, body, "application/octet-stream")}
    return analytics.post("/v1/jobs", files=files, data=data)


def job_count(db) -> int:
    return db.execute("SELECT count(*) FROM analytics.jobs").fetchone()[0]


def upload_dir_listing() -> set[str]:
    out = compose("exec", "-T", "analytics", "ls", "/tmp/vma-uploads").stdout
    return set(out.split())


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


def assert_rejected(analytics, db, name, status, code, **kw):
    """Send a file that must be refused; no job row and no new temp file may appear."""
    jobs_before, files_before = job_count(db), upload_dir_listing()
    response = send(analytics, name, **kw)
    assert_error(response, status, code)
    assert job_count(db) == jobs_before, "a job row was created for a rejected upload"
    assert upload_dir_listing() <= files_before, "a temp file was left behind"


# ----------------------------------------------------------------------------- REQ-ERR-01


@pytest.mark.req("REQ-ERR-01")
def test_zero_byte_file_is_rejected_with_empty_file(analytics, db):
    assert_rejected(analytics, db, "empty.mp4", 400, "EMPTY_FILE")


@pytest.mark.req("REQ-ERR-01")
def test_zero_byte_file_is_empty_whatever_its_extension(analytics, db):
    assert_rejected(analytics, db, "empty.avi", 400, "EMPTY_FILE", content=b"")


# ----------------------------------------------------------------------------- REQ-ERR-02


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize("name", names_of("not_a_video") + names_of("invalid"))
def test_non_video_or_corrupt_file_is_rejected_with_invalid_media(analytics, db, name):
    assert_rejected(analytics, db, name, 400, "INVALID_MEDIA")


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize("content", [b"\x00", b"\xff" * 100, b"RIFF", b"ftyp"])
def test_tiny_garbage_is_rejected_with_invalid_media(analytics, db, content):
    assert_rejected(analytics, db, "garbage.mp4", 400, "INVALID_MEDIA", content=content)


# ----------------------------------------------------------------------------- REQ-ERR-03


@pytest.mark.req("REQ-ERR-03")
@pytest.mark.parametrize("name", names_of("unsupported"))
def test_unsupported_container_or_codec_is_rejected(analytics, db, name):
    assert_rejected(analytics, db, name, 400, "UNSUPPORTED_FORMAT")


# ----------------------------------------------------------------------------- REQ-ERR-10


@pytest.mark.req("REQ-ERR-10")
@pytest.mark.parametrize("name", names_of("over_limit"))
def test_clip_beyond_1080p_or_60_seconds_is_rejected(analytics, db, name):
    assert_rejected(analytics, db, name, 400, "UNSUPPORTED_FORMAT")


@pytest.mark.req("REQ-ERR-10")
@pytest.mark.parametrize("name", names_of("ok_boundary"))
def test_clip_exactly_on_a_limit_is_accepted_and_processed(analytics, name):
    response = send(analytics, name)
    assert response.status_code == 202, response.text
    job = wait_for_job(analytics, response.json()["job_id"], timeout_s=60)
    assert job["status"] == "done"


# ----------------------------------------------------------------------------- REQ-ERR-04


@pytest.mark.req("REQ-ERR-04")
def test_file_one_byte_over_the_limit_is_rejected_with_413(analytics, db):
    over = b"\x00" * (MAX_UPLOAD_BYTES + 1)
    assert_rejected(analytics, db, "big.mp4", 413, "FILE_TOO_LARGE", content=over)


@pytest.mark.req("REQ-ERR-04")
def test_file_exactly_at_the_limit_passes_the_size_check(analytics, db):
    # Zeros are not a video, so the next check refuses it: 400 INVALID_MEDIA proves the size
    # check let it through (413 would mean the limit is off by one).
    at_limit = b"\x00" * MAX_UPLOAD_BYTES
    assert_rejected(analytics, db, "limit.mp4", 400, "INVALID_MEDIA", content=at_limit)


@pytest.mark.req("REQ-ERR-04")
def test_a_body_far_over_the_limit_is_cut_off_early_and_creates_no_job(analytics, db):
    """The server stops reading once the body is clearly too big and answers 413.

    A client still sending when the server closes the connection may see a reset before it can
    read the response (it does on Windows), so either outcome is acceptable; what matters is
    that no job appears and the service stays healthy.
    """
    before, files_before = job_count(db), upload_dir_listing()
    try:
        response = send(analytics, "huge.mp4", content=b"\x00" * (MAX_UPLOAD_BYTES * 2))
    except httpx.TransportError:
        pass  # connection closed by the server mid-upload
    else:
        assert_error(response, 413, "FILE_TOO_LARGE")
    assert job_count(db) == before
    assert upload_dir_listing() <= files_before
    assert analytics.get("/health").status_code == 200


@pytest.mark.req("REQ-ERR-04")
def test_declared_content_length_over_the_limit_is_refused_without_reading_the_body(
    analytics_url,
):
    """Send only the headers of a request that claims a huge body; the answer must still come.

    Done on a raw HTTP connection because HTTP client libraries refuse to send a Content-Length
    that does not match the body.
    """
    host, port = analytics_url.removeprefix("http://").split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=10)
    try:
        conn.putrequest("POST", "/v1/jobs")
        conn.putheader("Content-Type", "multipart/form-data; boundary=x")
        conn.putheader("Content-Length", str(MAX_UPLOAD_BYTES * 3))
        conn.endheaders()
        response = conn.getresponse()
        status, body = response.status, json.loads(response.read())
    finally:
        conn.close()
    assert status == 413
    assert body["error"]["code"] == "FILE_TOO_LARGE"


# ----------------------------------------------------------------------------- order of checks


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize("name", ["empty.mp4", "not_a_video.mp4", "unsupported_vp9.webm"])
def test_invalid_sensitivity_wins_over_every_file_problem(analytics, db, name):
    assert_rejected(analytics, db, name, 422, "VALIDATION_ERROR", sensitivity="extreme")


@pytest.mark.req("REQ-ERR-04")
def test_size_check_comes_before_the_media_probe(analytics, db):
    # An oversized non-video is 413, not 400 INVALID_MEDIA.
    assert_rejected(
        analytics, db, "big.mp4", 413, "FILE_TOO_LARGE", content=b"x" * (MAX_UPLOAD_BYTES + 1)
    )


@pytest.mark.req("REQ-ERR-01")
def test_empty_check_comes_before_the_media_probe(analytics, db):
    assert_rejected(analytics, db, "empty.mp4", 400, "EMPTY_FILE")


# ----------------------------------------------------------------------------- other inputs


@pytest.mark.req("REQ-ERR-02")
def test_media_is_judged_by_its_content_not_its_extension(analytics):
    clip = (CLIPS_DIR / "single_box__mjpeg.avi").read_bytes()
    response = send(analytics, "renamed.mp4", content=clip)
    assert response.status_code == 202, response.text


@pytest.mark.req("REQ-API-01")
def test_client_supplied_path_in_the_filename_is_reduced_to_its_last_component(analytics, db):
    clip = (CLIPS_DIR / "single_box__mjpeg.avi").read_bytes()
    response = send(analytics, "../../etc/evil name.avi", content=clip)
    assert response.status_code == 202, response.text
    stored = db.execute(
        "SELECT filename FROM analytics.jobs WHERE id = %s", (response.json()["job_id"],)
    ).fetchone()[0]
    assert stored == "evil name.avi"


@pytest.mark.req("REQ-ERR-02")
def test_non_multipart_request_is_rejected_with_422(analytics, db):
    before = job_count(db)
    response = analytics.post("/v1/jobs", json={"file": "nope"})
    assert response.status_code == 422
    assert job_count(db) == before


@pytest.mark.req("REQ-API-04")
def test_accepted_job_response_is_unchanged_by_validation(analytics):
    response = upload(analytics)
    assert response.status_code == 202
    assert set(response.json()) == {"job_id", "status"}
