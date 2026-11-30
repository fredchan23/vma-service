"""Boundary values: paging limits, offsets, sensitivity near-misses and odd ids (REQ-API-03,
REQ-STORE-03, REQ-ERR-05).

A job with 501 events sits one past the largest page (500), so every paging boundary has real
data on both sides of it.
"""

import uuid

import psycopg
import pytest
from helpers import upload

TOTAL = 501
MAX_BIGINT = 2**63 - 1


def seed_events_payload(count: int) -> list[dict]:
    return [
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "motion",
            "start_frame": i * 3,
            "end_frame": i * 3 + 1,
            "start_ms": i * 120,
            "end_ms": i * 120 + 40,
            "bbox": {"x": 1, "y": 2, "w": 3, "h": 4},
        }
        for i in range(count)
    ]


@pytest.fixture(scope="module")
def big_job(store, db_url_for) -> str:
    """A done job holding 501 events (one more than the biggest page)."""
    job_id = str(uuid.uuid4())
    with psycopg.connect(db_url_for("analytics_rw", "analytics_rw_dev")) as conn:
        conn.execute(
            "INSERT INTO analytics.jobs (id, filename, status, sensitivity) "
            "VALUES (%s, 'seed.avi', 'done', 'medium')",
            (job_id,),
        )
    response = store.post(
        "/v1/events", json={"job_id": job_id, "events": seed_events_payload(TOTAL)}
    )
    assert response.status_code == 201
    return job_id


@pytest.fixture(params=["analytics", "store"])
def listing(request, analytics, store, big_job):
    """The same events listing through each service: a callable taking paging parameters."""
    if request.param == "analytics":
        return lambda **params: analytics.get(f"/v1/jobs/{big_job}/events", params=params)
    return lambda **params: store.get("/v1/events", params={"job_id": big_job, **params})


# ----------------------------------------------------------------------------- limit


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize(("limit", "count"), [(1, 1), (2, 2), (499, 499), (500, 500)])
def test_limit_returns_exactly_that_many_events(listing, limit, count):
    response = listing(limit=limit)
    assert response.status_code == 200
    body = response.json()
    assert len(body["events"]) == count
    assert body["total"] == TOTAL
    assert body["limit"] == limit


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize("limit", [0, -1, 501, 502, 1000, 2**31, "5.5", "abc", "", "1e2"])
def test_limit_outside_1_to_500_or_not_an_integer_is_422(listing, limit):
    response = listing(limit=limit)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("REQ-API-03")
def test_default_limit_is_fifty(listing):
    assert len(listing().json()["events"]) == 50


# ----------------------------------------------------------------------------- offset


@pytest.mark.req("REQ-API-03")
def test_offset_zero_starts_at_the_first_event(listing):
    events = listing(limit=1, offset=0).json()["events"]
    assert events[0]["start_frame"] == 0


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize(
    ("offset", "limit", "first_frame", "count"),
    [
        (499, 500, 499 * 3, 2),  # the last two events
        (500, 500, 500 * 3, 1),  # the 501st and last event
        (500, 1, 500 * 3, 1),
        (501, 500, None, 0),  # exactly past the end
        (502, 500, None, 0),
        (10_000, 500, None, 0),
    ],
)
def test_offset_at_and_beyond_the_end(listing, offset, limit, first_frame, count):
    response = listing(limit=limit, offset=offset)
    assert response.status_code == 200
    events = response.json()["events"]
    assert len(events) == count
    if first_frame is not None:
        assert events[0]["start_frame"] == first_frame


@pytest.mark.req("REQ-API-03")
def test_walking_the_pages_covers_every_event_once_in_order(listing):
    seen = []
    for offset in range(0, TOTAL + 1, 100):
        seen += [e["start_frame"] for e in listing(limit=100, offset=offset).json()["events"]]
    assert seen == [i * 3 for i in range(TOTAL)]


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize("offset", [-1, -100, "x", "1.5", ""])
def test_negative_or_non_integer_offset_is_422(listing, offset):
    assert listing(offset=offset).status_code == 422


@pytest.mark.req("REQ-API-03")
def test_largest_database_integer_as_offset_returns_an_empty_page(listing):
    response = listing(offset=MAX_BIGINT)
    assert response.status_code == 200
    assert response.json()["events"] == []


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize("offset", [MAX_BIGINT + 1, 2**64, 10**30])
def test_offset_beyond_the_database_range_is_a_client_error_not_an_outage(listing, offset):
    """Found by probing: these used to surface as 503 DATABASE_UNAVAILABLE (bigint overflow)."""
    response = listing(offset=offset)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# ----------------------------------------------------------------------------- sensitivity


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize(
    "sensitivity", ["Low", "LOW", "low ", "low,high", "medium\n", "null", "0", "high-", "hi", "all"]
)
def test_near_miss_sensitivity_values_are_rejected(analytics, sensitivity):
    response = upload(analytics, sensitivity=sensitivity)
    assert response.status_code == 422, sensitivity


# ----------------------------------------------------------------------------- ids


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize(
    "bad_id",
    [
        "1;DROP TABLE jobs",
        "a" * 5000,
        "%E2%82%AC",
        "g" * 32,
        "-",
        "0x1",
        "null",
        "../etc",
        "1" * 31,
    ],
    ids=lambda v: v[:20],
)
def test_malformed_ids_are_422_on_every_job_route(analytics, bad_id):
    for path in (f"/v1/jobs/{bad_id}", f"/v1/jobs/{bad_id}/events"):
        response = analytics.get(path)
        assert response.status_code in (404, 422), path  # "../etc" can collapse to another route
        if response.status_code == 422:
            assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize("bad_id", ["x", "1;DROP TABLE events", "g" * 32, ""])
def test_malformed_job_id_is_422_on_the_event_store(store, bad_id):
    assert store.get("/v1/events", params={"job_id": bad_id}).status_code == 422


@pytest.mark.req("REQ-ERR-05")
def test_nil_uuid_is_a_valid_id_for_a_job_that_does_not_exist(analytics):
    response = analytics.get(f"/v1/jobs/{uuid.UUID(int=0)}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "JOB_NOT_FOUND"


@pytest.mark.req("REQ-API-02")
def test_every_spelling_of_a_uuid_finds_the_same_job(analytics, big_job):
    """Observed behaviour: any form Python's UUID parser accepts resolves to the same job."""
    spellings = [big_job, big_job.upper(), big_job.replace("-", ""), f"urn:uuid:{big_job}"]
    for spelling in spellings:
        response = analytics.get(f"/v1/jobs/{spelling}")
        assert response.status_code == 200, spelling
        assert response.json()["job_id"] == big_job
