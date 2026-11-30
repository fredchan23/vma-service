"""Event store client retries (REQ-ERR-07): schedule, what is retried, idempotent resends.

The client takes injectable `send` and `sleep` functions, so the schedule is checked exactly and
instantly, without waiting 1 + 2 + 4 seconds.
"""

import httpx
import pytest

from app.settings import get_settings
from app.store_client import StoreRejected, StoreUnavailable, backoff_schedule, post_events

JOB = "11111111-1111-1111-1111-111111111111"
EVENTS = [{"event_id": "e1"}, {"event_id": "e2"}]


@pytest.fixture(autouse=True)
def settings_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    for name in ("STORE_RETRIES", "STORE_BACKOFF_BASE_S"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("POST", "http://store/v1/events"))


class Recorder:
    """A fake send(): plays back outcomes in order and records every call."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []
        self.sleeps: list[float] = []

    def send(self, url, body, timeout):
        self.calls.append({"url": url, "body": body, "timeout": timeout})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return response(outcome)

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def run(self):
        return post_events(JOB, EVENTS, send=self.send, sleep=self.sleep)


# ----------------------------------------------------------------------------- schedule


@pytest.mark.req("REQ-ERR-07")
def test_default_schedule_is_one_two_four_seconds():
    assert backoff_schedule() == [1.0, 2.0, 4.0]


@pytest.mark.req("REQ-ERR-07")
@pytest.mark.parametrize(
    ("retries", "base", "expected"),
    [
        (3, 1.0, [1.0, 2.0, 4.0]),
        (2, 0.5, [0.5, 1.0]),
        (1, 3.0, [3.0]),
        (0, 1.0, []),
        (5, 0.1, [0.1, 0.2, 0.4, 0.8, 1.6]),
    ],
)
def test_schedule_doubles_from_the_base_for_the_configured_retries(retries, base, expected):
    assert backoff_schedule(retries, base) == pytest.approx(expected)


@pytest.mark.req("REQ-OPS-02")
def test_retries_and_base_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("STORE_RETRIES", "2")
    monkeypatch.setenv("STORE_BACKOFF_BASE_S", "0.25")
    get_settings.cache_clear()
    assert backoff_schedule() == [0.25, 0.5]


# ----------------------------------------------------------------------------- attempts


@pytest.mark.req("REQ-ERR-07")
def test_success_on_the_first_try_never_sleeps():
    rec = Recorder(201)
    rec.run()
    assert len(rec.calls) == 1
    assert rec.sleeps == []


@pytest.mark.req("REQ-ERR-07")
def test_gives_up_after_three_retries_having_slept_one_two_four():
    rec = Recorder(*[httpx.ConnectError("refused")] * 4)
    with pytest.raises(StoreUnavailable):
        rec.run()
    assert len(rec.calls) == 4  # the first attempt plus three retries
    assert rec.sleeps == [1.0, 2.0, 4.0]
    assert sum(rec.sleeps) == 7.0


@pytest.mark.req("REQ-ERR-07")
def test_stops_retrying_as_soon_as_an_attempt_succeeds():
    rec = Recorder(httpx.ConnectError("refused"), httpx.ConnectError("refused"), 201)
    rec.run()
    assert len(rec.calls) == 3
    assert rec.sleeps == [1.0, 2.0]


@pytest.mark.req("REQ-ERR-07")
@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("slow"),
        httpx.ConnectTimeout("slow"),
        httpx.RemoteProtocolError("dropped"),
        500,
        502,
        503,
        504,
    ],
    ids=lambda f: f if isinstance(f, int) else type(f).__name__,
)
def test_connection_failures_and_server_errors_are_retried(failure):
    rec = Recorder(failure, 201)
    rec.run()
    assert len(rec.calls) == 2
    assert rec.sleeps == [1.0]


@pytest.mark.req("REQ-ERR-07")
@pytest.mark.parametrize("status", [400, 404, 409, 422])
def test_a_client_error_is_not_retried_and_is_reported_as_a_rejection(status):
    rec = Recorder(status, 201)
    with pytest.raises(StoreRejected):
        rec.run()
    assert len(rec.calls) == 1
    assert rec.sleeps == []


@pytest.mark.req("REQ-STORE-02")
def test_every_retry_resends_the_same_events_with_the_same_ids():
    rec = Recorder(httpx.ConnectError("refused"), 503, 201)
    rec.run()
    bodies = [call["body"] for call in rec.calls]
    assert bodies[0] == bodies[1] == bodies[2] == {"job_id": JOB, "events": EVENTS}


@pytest.mark.req("REQ-ERR-07")
def test_zero_retries_means_a_single_attempt(monkeypatch):
    monkeypatch.setenv("STORE_RETRIES", "0")
    get_settings.cache_clear()
    rec = Recorder(httpx.ConnectError("refused"))
    with pytest.raises(StoreUnavailable):
        rec.run()
    assert len(rec.calls) == 1
    assert rec.sleeps == []


@pytest.mark.req("REQ-ERR-07")
def test_posts_to_the_event_store_url_with_the_configured_timeout(monkeypatch):
    monkeypatch.setenv("STORE_URL", "http://store.example:9/")
    monkeypatch.setenv("STORE_TIMEOUT_S", "3")
    get_settings.cache_clear()
    rec = Recorder(201)
    rec.run()
    assert rec.calls[0]["url"] == "http://store.example:9/v1/events"
    assert rec.calls[0]["timeout"] == 3.0


@pytest.mark.req("REQ-ERR-07")
def test_the_unavailable_error_says_how_many_attempts_were_made():
    rec = Recorder(*[503] * 4)
    with pytest.raises(StoreUnavailable, match="4 attempts"):
        rec.run()
