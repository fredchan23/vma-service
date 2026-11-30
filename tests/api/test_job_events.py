"""GET /v1/jobs/{id}/events on the analytics service (REQ-API-03, REQ-API-05)."""

import uuid

import psycopg
import pytest
from helpers import upload, wait_for_job


@pytest.fixture
def make_job(db_url_for):
    """Insert a job row with a chosen status, as the analytics role, without running anything."""

    def make(status: str) -> str:
        job_id = str(uuid.uuid4())
        with psycopg.connect(db_url_for("analytics_rw", "analytics_rw_dev")) as conn:
            conn.execute(
                "INSERT INTO analytics.jobs (id, filename, status, sensitivity, failure_code) "
                "VALUES (%s, 'seed.avi', %s, 'medium', %s)",
                (job_id, status, "SEEDED" if status == "failed" else None),
            )
        return job_id

    return make


def seed_events(store, job_id: str, count: int) -> None:
    events = [
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "motion",
            "start_frame": i * 10,
            "end_frame": i * 10 + 5,
            "start_ms": i * 400,
            "end_ms": i * 400 + 200,
            "bbox": {"x": i, "y": 2, "w": 30, "h": 40},
        }
        for i in range(count)
    ]
    assert store.post("/v1/events", json={"job_id": job_id, "events": events}).status_code == 201


def get_events(analytics, job_id: str, **params):
    return analytics.get(f"/v1/jobs/{job_id}/events", params=params)


# ----------------------------------------------------------------------------- REQ-API-03


@pytest.mark.req("REQ-API-03")
def test_events_of_a_real_job_match_what_the_event_store_holds(analytics, store):
    job_id = upload(analytics, "gap_greater_than_4__h264-lossless.mp4").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"

    response = get_events(analytics, job_id)

    assert response.status_code == 200
    body = response.json()
    assert body["job_id"] == job_id
    assert len(body["events"]) == 2
    from_store = store.get("/v1/events", params={"job_id": job_id}).json()["events"]
    assert body["events"] == from_store
    assert [e["start_frame"] for e in body["events"]] == sorted(
        e["start_frame"] for e in body["events"]
    )


@pytest.mark.req("REQ-API-03")
def test_each_event_has_the_documented_fields(analytics, store, make_job):
    job_id = make_job("done")
    seed_events(store, job_id, 1)
    (event,) = get_events(analytics, job_id).json()["events"]
    assert set(event) == {
        "event_id",
        "job_id",
        "event_type",
        "start_frame",
        "end_frame",
        "start_ms",
        "end_ms",
        "bbox",
    }
    assert event["event_type"] == "motion"
    assert set(event["bbox"]) == {"x", "y", "w", "h"}
    assert str(uuid.UUID(event["event_id"])) == event["event_id"]


@pytest.mark.req("REQ-API-03")
def test_done_job_with_no_events_returns_an_empty_list(analytics, make_job):
    response = get_events(analytics, make_job("done"))
    assert response.status_code == 200
    assert response.json()["events"] == []
    assert response.json()["total"] == 0


@pytest.mark.req("REQ-API-03")
def test_paging_by_limit_and_offset_in_start_frame_order(analytics, store, make_job):
    job_id = make_job("done")
    seed_events(store, job_id, 7)

    def starts(**params):
        response = get_events(analytics, job_id, **params)
        assert response.status_code == 200
        return [e["start_frame"] for e in response.json()["events"]]

    assert starts(limit=3) == [0, 10, 20]
    assert starts(limit=3, offset=3) == [30, 40, 50]
    assert starts(limit=3, offset=6) == [60]
    assert starts(limit=3, offset=7) == []
    assert starts(limit=3, offset=100) == []
    assert starts() == [0, 10, 20, 30, 40, 50, 60]
    body = get_events(analytics, job_id, limit=3, offset=3).json()
    assert (body["total"], body["limit"], body["offset"]) == (7, 3, 3)


@pytest.mark.req("REQ-API-03")
def test_default_limit_is_50(analytics, store, make_job):
    job_id = make_job("done")
    seed_events(store, job_id, 60)
    body = get_events(analytics, job_id).json()
    assert len(body["events"]) == 50
    assert (body["limit"], body["offset"], body["total"]) == (50, 0, 60)


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize("limit", [1, 500])
def test_limit_boundaries_are_accepted(analytics, make_job, limit):
    assert get_events(analytics, make_job("done"), limit=limit).status_code == 200


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 501}, {"limit": -1}, {"limit": "x"}, {"offset": -1}, {"offset": "x"}],
    ids=["limit 0", "limit 501", "limit -1", "limit text", "offset -1", "offset text"],
)
def test_bad_paging_parameters_are_rejected_with_422(analytics, make_job, params):
    response = get_events(analytics, make_job("done"), **params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("REQ-API-03")
def test_unknown_job_returns_404(analytics):
    response = get_events(analytics, str(uuid.uuid4()))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "JOB_NOT_FOUND"


@pytest.mark.req("REQ-API-03")
def test_malformed_job_id_returns_422(analytics):
    response = get_events(analytics, "not-a-uuid")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize("status", ["queued", "processing", "failed"])
def test_job_that_is_not_done_returns_409_job_not_done(analytics, store, make_job, status):
    job_id = make_job(status)
    seed_events(store, job_id, 1)  # even with events in the store, only a done job exposes them
    response = get_events(analytics, job_id)
    assert response.status_code == 409
    assert response.json() == {
        "error": {"code": "JOB_NOT_DONE", "message": response.json()["error"]["message"]}
    }


# ----------------------------------------------------------------------------- REQ-API-05


@pytest.mark.req("REQ-API-05")
@pytest.mark.parametrize("service", ["analytics", "store"])
def test_docs_and_openapi_are_served_on_both_services(request, service):
    client = request.getfixturevalue(service)
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "text/html" in docs.headers["content-type"]
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert spec.json()["openapi"].startswith("3.")
    assert spec.json()["paths"]


@pytest.mark.req("REQ-API-05")
def test_openapi_describes_the_public_endpoints(analytics, store):
    analytics_paths = set(analytics.get("/openapi.json").json()["paths"])
    assert {"/v1/jobs", "/v1/jobs/{job_id}", "/v1/jobs/{job_id}/events"} <= analytics_paths
    store_paths = set(store.get("/openapi.json").json()["paths"])
    assert "/v1/events" in store_paths
