"""The upload page and live progress in a real browser (REQ-UI-04, REQ-UI-05).

The browser does the upload itself; the API is only used to cross-check. Elements are found by
`data-testid`. The progress test slows the analytics container with PER_FRAME_DELAY_MS, then
restores the default one.
"""

import re

import pytest
from helpers import CLIPS_DIR, REPO_ROOT, compose
from playwright.sync_api import Page, expect

CLIP = CLIPS_DIR / "gap_greater_than_4__h264-lossless.mp4"  # two events at medium
BAD = REPO_ROOT / "tests" / "data" / "bad"
JOB_URL = re.compile(r"/ui/jobs/[0-9a-f-]{36}$")


@pytest.mark.req("REQ-UI-04")
def test_upload_through_the_page_ends_on_the_results_page(page: Page, analytics, analytics_url):
    page.goto(f"{analytics_url}/ui")
    page.get_by_test_id("file").set_input_files(CLIP)
    page.get_by_test_id("sensitivity").select_option("medium")

    page.get_by_test_id("submit").click()

    expect(page).to_have_url(JOB_URL)
    expect(page.get_by_test_id("status")).to_have_text("done", timeout=30_000)
    expect(page.get_by_test_id("event-count")).to_have_text("2")
    job_id = page.url.rsplit("/", 1)[1]
    assert analytics.get(f"/v1/jobs/{job_id}").json()["status"] == "done"


@pytest.mark.req("REQ-UI-04")
@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("empty.mp4", "EMPTY_FILE"),
        ("not_a_video.mp4", "INVALID_MEDIA"),
        ("unsupported_vp9.webm", "UNSUPPORTED_FORMAT"),
    ],
)
def test_rejected_upload_stays_on_the_page_and_shows_the_api_error(
    page: Page, analytics_url, name, code
):
    page.goto(f"{analytics_url}/ui")
    page.get_by_test_id("file").set_input_files(BAD / name)

    page.get_by_test_id("submit").click()

    expect(page.get_by_test_id("upload-error")).to_contain_text(code)
    expect(page).to_have_url(f"{analytics_url}/ui")
    expect(page.get_by_test_id("submit")).to_be_enabled()


@pytest.mark.req("REQ-UI-04")
def test_submitting_without_a_file_shows_a_validation_error(page: Page, analytics_url):
    page.goto(f"{analytics_url}/ui")

    page.get_by_test_id("submit").click()

    expect(page.get_by_test_id("upload-error")).to_be_visible()
    expect(page).to_have_url(f"{analytics_url}/ui")


@pytest.fixture
def slow_analytics():
    compose(
        "up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics",
        env={"PER_FRAME_DELAY_MS": "100"},
    )  # fmt: skip
    yield
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics")


@pytest.mark.req("REQ-UI-05")
def test_progress_bar_advances_then_gives_way_to_the_results(
    page: Page, analytics_url, slow_analytics
):
    page.goto(f"{analytics_url}/ui")
    page.get_by_test_id("file").set_input_files(CLIPS_DIR / "single_box__h264-lossless.mp4")
    page.get_by_test_id("submit").click()
    expect(page).to_have_url(JOB_URL)

    bar = page.get_by_test_id("progress")
    text = page.get_by_test_id("progress-text")
    expect(text).to_have_text(re.compile(r"^\d+ of 60 frames$"), timeout=15_000)
    first = int(bar.get_attribute("value"))
    expect(bar).not_to_have_attribute("value", str(first), timeout=15_000)  # page refreshes itself
    assert int(bar.get_attribute("max")) == 60

    expect(page.get_by_test_id("status")).to_have_text("done", timeout=30_000)
    expect(page.get_by_test_id("progress")).to_have_count(0)
    expect(page.get_by_test_id("upload-another")).to_be_visible()
