"""GET /ui/jobs/{id}: the server-rendered results page (REQ-UI-01 to 03).

Black box over HTTP, except one unit test that feeds the renderer a hostile value, because no
request can make the service store one.
"""

import re
import uuid
from html import unescape
from types import SimpleNamespace

import pytest
from helpers import REPO_ROOT, upload, wait_for_job

from app.ui_html import render_job

CLIP = "gap_greater_than_4__h264-lossless.mp4"  # two events
QUIET_CLIP = "detected_at_high_only__h264-lossless.mp4"  # no events at low
BAD = REPO_ROOT / "tests" / "data" / "bad"


def job(**fields) -> SimpleNamespace:
    """Stands in for the service's JobStatus model, which the test venv cannot import."""
    defaults = {"fps": None, "width": None, "height": None, "failure_code": None}
    return SimpleNamespace(**{**defaults, **fields})


def finished_job(analytics, clip: str, sensitivity: str, *, content: bytes | None = None) -> str:
    response = upload(analytics, clip, sensitivity, content=content)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    wait_for_job(analytics, job_id)
    return job_id


def text_of(html: str, testid: str) -> str:
    match = re.search(rf'data-testid="{testid}"[^>]*>([^<]*)<', html)
    assert match, f"no element data-testid={testid!r} in page"
    return unescape(match.group(1))


@pytest.mark.req("REQ-UI-01")
def test_done_job_page_lists_the_same_events_as_the_api(analytics):
    job_id = finished_job(analytics, CLIP, "medium")
    api_events = analytics.get(f"/v1/jobs/{job_id}/events").json()["events"]
    assert len(api_events) == 2  # precondition: the clip really has several events

    response = analytics.get(f"/ui/jobs/{job_id}")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert text_of(response.text, "status") == "done"
    assert text_of(response.text, "event-count") == "2"
    rows = re.findall(r'<tr data-testid="event-row">(.*?)</tr>', response.text)
    assert len(rows) == len(api_events)
    for row, event in zip(rows, api_events, strict=True):
        cells = re.findall(r"<td>(\d+)</td>", row)
        box = event["bbox"]
        assert cells[1:] == [
            str(v)
            for v in (
                event["start_frame"],
                event["end_frame"],
                event["start_ms"],
                event["end_ms"],
                box["x"],
                box["y"],
                box["w"],
                box["h"],
            )
        ]
    assert "refresh" not in response.text  # a finished job does not reload itself


@pytest.mark.req("REQ-UI-01")
def test_done_job_without_events_says_so_instead_of_an_empty_table(analytics):
    job_id = finished_job(analytics, QUIET_CLIP, "low")

    response = analytics.get(f"/ui/jobs/{job_id}")

    assert response.status_code == 200
    assert text_of(response.text, "status") == "done"
    assert 'data-testid="no-events"' in response.text
    assert 'data-testid="events"' not in response.text


@pytest.mark.req("REQ-UI-02")
def test_failed_job_page_shows_its_failure_code_and_no_events(analytics):
    name = "truncated.avi"
    job_id = finished_job(analytics, name, "high", content=(BAD / name).read_bytes())

    response = analytics.get(f"/ui/jobs/{job_id}")

    assert response.status_code == 200
    assert text_of(response.text, "status") == "failed"
    assert text_of(response.text, "failure-code") == "DECODE_ERROR"
    assert 'data-testid="events"' not in response.text
    assert 'data-testid="event-row"' not in response.text


@pytest.mark.req("REQ-UI-02")
def test_unfinished_job_page_refreshes_itself():
    page_job = job(
        job_id=uuid.uuid4(), status="processing", sensitivity="medium", frames_processed=12
    )

    html = render_job(page_job)

    assert 'http-equiv="refresh"' in html
    assert 'data-testid="in-progress"' in html
    assert 'data-testid="events"' not in html


@pytest.mark.req("REQ-UI-03")
@pytest.mark.parametrize("job_id", [str(uuid.uuid4()), "not-a-uuid", "123"])
def test_unknown_or_malformed_id_is_an_html_not_found_page(analytics, job_id):
    response = analytics.get(f"/ui/jobs/{job_id}")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert 'data-testid="not-found"' in response.text


@pytest.mark.req("REQ-UI-01")
def test_the_requested_id_is_escaped_in_the_not_found_page(analytics):
    response = analytics.get("/ui/jobs/%3Cimg%20src=x%20onerror=alert(1)%3E")

    assert response.status_code == 404
    assert "<img" not in response.text
    assert "&lt;img" in response.text


@pytest.mark.req("REQ-UI-01")
def test_stored_values_are_escaped_in_the_page():
    page_job = job(
        job_id=uuid.uuid4(),
        status="failed",
        sensitivity="medium",
        frames_processed=0,
        failure_code='<img src=x onerror="alert(1)">',
    )

    html = render_job(page_job)

    assert "<img" not in html
    assert "&lt;img" in html
