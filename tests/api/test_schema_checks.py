"""Two schema checks on the seam between the services (REQ-STORE-01, REQ-API-03).

Each service publishes its contract at /openapi.json. These tests take that published schema, not a
copy kept in the tests, and validate real traffic against it, so a drift between what one service
sends and what the other accepts shows up as a schema failure. The scope stays at two checks.
"""

import copy
import uuid

import httpx
import pytest
from helpers import upload, wait_for_job
from jsonschema import Draft202012Validator, FormatChecker

CLIP = "gap_greater_than_4__h264-lossless.mp4"  # two events


def validator(client: httpx.Client, schema_name: str) -> Draft202012Validator:
    """A validator for one named schema of the service's OpenAPI document."""
    spec = client.get("/openapi.json").json()
    root = {"$ref": f"#/components/schemas/{schema_name}", "components": spec["components"]}
    return Draft202012Validator(root, format_checker=FormatChecker())


def assert_valid_and_not_vacuous(check: Draft202012Validator, body: dict, broken: dict) -> None:
    """`body` passes, and a deliberately broken copy fails, so the check can actually fail."""
    errors = [e.message for e in check.iter_errors(body)]
    assert not errors, errors
    assert not check.is_valid(broken), "the schema accepted a broken body; the check is vacuous"


@pytest.mark.req("REQ-STORE-01")
def test_events_the_analytics_service_returns_form_a_valid_batch_for_the_event_store(
    analytics, store
):
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"
    events = analytics.get(f"/v1/jobs/{job_id}/events").json()["events"]
    assert len(events) == 2  # precondition

    # What the analytics service posts: its own events, minus the job_id each response carries.
    new_job = str(uuid.uuid4())
    batch = {
        "job_id": new_job,
        "events": [{k: v for k, v in e.items() if k != "job_id"} for e in events],
    }
    broken = copy.deepcopy(batch)
    broken["events"][0]["bbox"]["w"] = "wide"
    assert_valid_and_not_vacuous(validator(store, "EventBatch"), batch, broken)

    response = store.post("/v1/events", json=batch)

    assert response.status_code == 201
    accepted = response.json()
    assert_valid_and_not_vacuous(
        validator(store, "BatchAccepted"), accepted, {**accepted, "received": "2"}
    )
    assert accepted["received"] == 2


@pytest.mark.req("REQ-API-03")
def test_events_response_matches_the_published_schema_on_both_sides_of_the_seam(analytics, store):
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"

    from_analytics = analytics.get(f"/v1/jobs/{job_id}/events").json()
    from_store = store.get("/v1/events", params={"job_id": job_id}).json()

    broken = copy.deepcopy(from_analytics)
    del broken["events"][0]["bbox"]
    assert_valid_and_not_vacuous(validator(analytics, "EventPage"), from_analytics, broken)
    broken = copy.deepcopy(from_store)
    broken["events"][0]["event_type"] = "sound"
    assert_valid_and_not_vacuous(validator(store, "EventPage"), from_store, broken)
    # The seam: what the public API shows is exactly what the store holds.
    assert from_analytics["events"] == from_store["events"]
