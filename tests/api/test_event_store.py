"""Event store endpoints, tested directly on port 8001 (REQ-STORE-01..04, REQ-API-04)."""

import uuid

import pytest


def make_event(start: int = 10, end: int = 30, **overrides) -> dict:
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": "motion",
        "start_frame": start,
        "end_frame": end,
        "start_ms": start * 40,
        "end_ms": end * 40,
        "bbox": {"x": 10, "y": 20, "w": 60, "h": 200},
    }
    event.update(overrides)
    return event


def post(store, job_id, events):
    return store.post("/v1/events", json={"job_id": str(job_id), "events": events})


def count_rows(db, job_id) -> int:
    return db.execute("SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)).fetchone()[
        0
    ]


# ----------------------------------------------------------------------------- REQ-STORE-01


@pytest.mark.req("REQ-STORE-01")
def test_valid_batch_is_stored_and_returned_with_every_field(store, db):
    job_id = uuid.uuid4()
    events = [make_event(10, 30), make_event(50, 60)]

    response = post(store, job_id, events)

    assert response.status_code == 201
    assert count_rows(db, job_id) == 2
    body = store.get("/v1/events", params={"job_id": str(job_id)}).json()
    assert body["events"] == [{**e, "job_id": str(job_id)} for e in events]


@pytest.mark.req("REQ-STORE-01")
@pytest.mark.parametrize(
    ("name", "event"),
    [
        ("start after end", make_event(30, 10)),
        ("start_ms after end_ms", make_event(10, 30, start_ms=900, end_ms=100)),
        ("negative start_frame", make_event(-1, 5)),
        ("negative start_ms", make_event(10, 30, start_ms=-1)),
        ("event_type not motion", make_event(event_type="intrusion")),
        ("zero bbox width", make_event(bbox={"x": 0, "y": 0, "w": 0, "h": 10})),
        ("zero bbox height", make_event(bbox={"x": 0, "y": 0, "w": 10, "h": 0})),
        ("bbox missing key", make_event(bbox={"x": 0, "y": 0, "w": 10})),
        ("bad event_id", make_event(event_id="not-a-uuid")),
        ("string frame", make_event(start_frame="ten")),
        ("float frame", make_event(start_frame=1.5)),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_invalid_event_is_rejected_with_422_and_nothing_is_stored(store, db, name, event):
    job_id = uuid.uuid4()
    response = post(store, job_id, [event])
    assert response.status_code == 422, name
    assert count_rows(db, job_id) == 0


@pytest.mark.req("REQ-STORE-01")
def test_start_equal_to_end_is_valid(store):
    assert post(store, uuid.uuid4(), [make_event(7, 7)]).status_code == 201


@pytest.mark.req("REQ-STORE-01")
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"job_id": str(uuid.uuid4())},
        {"events": [make_event()]},
        {"job_id": "nope", "events": [make_event()]},
        {"job_id": str(uuid.uuid4()), "events": []},
        {"job_id": str(uuid.uuid4()), "events": "x"},
    ],
    ids=["empty", "no events", "no job_id", "bad job_id", "empty events", "events not a list"],
)
def test_invalid_batch_body_is_rejected_with_422(store, body):
    assert store.post("/v1/events", json=body).status_code == 422


@pytest.mark.req("REQ-STORE-01")
def test_non_json_body_is_rejected_with_422(store):
    response = store.post("/v1/events", content=b"not json", headers={"content-type": "text/plain"})
    assert response.status_code == 422


@pytest.mark.req("REQ-API-04")
def test_validation_errors_use_the_single_error_body(store):
    body = post(store, uuid.uuid4(), [make_event(30, 10)]).json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == "VALIDATION_ERROR"


# ----------------------------------------------------------------------------- REQ-STORE-02


@pytest.mark.req("REQ-STORE-02")
def test_repeated_batch_returns_201_and_leaves_the_row_count_unchanged(store, db):
    job_id = uuid.uuid4()
    events = [make_event(10, 30), make_event(50, 60)]

    first = post(store, job_id, events)
    second = post(store, job_id, events)
    third = post(store, job_id, events)

    assert (first.status_code, second.status_code, third.status_code) == (201, 201, 201)
    assert count_rows(db, job_id) == 2
    listed = store.get("/v1/events", params={"job_id": str(job_id)}).json()
    assert len(listed["events"]) == 2


@pytest.mark.req("REQ-STORE-02")
def test_retry_with_a_new_event_adds_only_the_new_one(store, db):
    job_id = uuid.uuid4()
    first = [make_event(10, 30)]
    post(store, job_id, first)
    post(store, job_id, [*first, make_event(50, 60)])
    assert count_rows(db, job_id) == 2


@pytest.mark.req("REQ-STORE-02")
def test_duplicate_event_id_inside_one_batch_is_stored_once(store, db):
    job_id = uuid.uuid4()
    event = make_event()
    assert post(store, job_id, [event, event]).status_code == 201
    assert count_rows(db, job_id) == 1


# ----------------------------------------------------------------------------- REQ-STORE-03


@pytest.mark.req("REQ-STORE-03")
def test_events_are_listed_for_their_job_only(store):
    job_a, job_b = uuid.uuid4(), uuid.uuid4()
    post(store, job_a, [make_event(1, 2)])
    post(store, job_b, [make_event(3, 4), make_event(5, 6)])

    a = store.get("/v1/events", params={"job_id": str(job_a)}).json()["events"]
    b = store.get("/v1/events", params={"job_id": str(job_b)}).json()["events"]

    assert [e["start_frame"] for e in a] == [1]
    assert [e["start_frame"] for e in b] == [3, 5]


@pytest.mark.req("REQ-STORE-03")
def test_unknown_job_lists_no_events(store):
    response = store.get("/v1/events", params={"job_id": str(uuid.uuid4())})
    assert response.status_code == 200
    assert response.json()["events"] == []


@pytest.mark.req("REQ-STORE-03")
def test_events_come_back_ordered_by_start_frame_whatever_the_insert_order(store):
    job_id = uuid.uuid4()
    post(store, job_id, [make_event(50, 60), make_event(5, 8), make_event(20, 25)])
    events = store.get("/v1/events", params={"job_id": str(job_id)}).json()["events"]
    assert [e["start_frame"] for e in events] == [5, 20, 50]


@pytest.mark.req("REQ-STORE-03")
def test_paging_with_limit_and_offset(store):
    job_id = uuid.uuid4()
    post(store, job_id, [make_event(i * 10, i * 10 + 5) for i in range(7)])

    def page(**params):
        response = store.get("/v1/events", params={"job_id": str(job_id), **params})
        assert response.status_code == 200
        return response.json()

    assert [e["start_frame"] for e in page(limit=3)["events"]] == [0, 10, 20]
    assert [e["start_frame"] for e in page(limit=3, offset=3)["events"]] == [30, 40, 50]
    assert [e["start_frame"] for e in page(limit=3, offset=6)["events"]] == [60]
    assert page(limit=3, offset=7)["events"] == []
    assert page(limit=3, offset=3)["total"] == 7
    assert len(page()["events"]) == 7  # default limit 50 covers all


@pytest.mark.req("REQ-STORE-03")
@pytest.mark.parametrize(
    "params",
    [
        {},
        {"job_id": "not-a-uuid"},
        {"job_id": "", "limit": 5},
        {"job_id": str(uuid.uuid4()), "limit": 0},
        {"job_id": str(uuid.uuid4()), "limit": 501},
        {"job_id": str(uuid.uuid4()), "limit": "x"},
        {"job_id": str(uuid.uuid4()), "offset": -1},
    ],
    ids=["missing job_id", "malformed", "empty", "limit 0", "limit 501", "limit text", "offset -1"],
)
def test_bad_list_parameters_are_rejected_with_422(store, params):
    response = store.get("/v1/events", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("REQ-STORE-03")
@pytest.mark.parametrize("limit", [1, 500])
def test_limit_boundaries_are_accepted(store, limit):
    response = store.get("/v1/events", params={"job_id": str(uuid.uuid4()), "limit": limit})
    assert response.status_code == 200


# ----------------------------------------------------------------------------- REQ-STORE-04


@pytest.mark.req("REQ-STORE-04")
def test_one_bad_event_rejects_the_whole_batch_and_stores_nothing(store, db):
    job_id = uuid.uuid4()
    batch = [make_event(10, 30), make_event(50, 60), make_event(90, 80)]  # last is invalid
    assert post(store, job_id, batch).status_code == 422
    assert count_rows(db, job_id) == 0
