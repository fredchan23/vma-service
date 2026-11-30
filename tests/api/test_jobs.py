"""Job upload and status on the analytics service (REQ-API-01, 02, 04 and REQ-ERR-05)."""

import uuid

import pytest
from helpers import upload

STATUSES = {"queued", "processing", "done", "failed"}


def assert_error_body(response, code: str) -> None:
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


# ----------------------------------------------------------------------------- REQ-API-01


@pytest.mark.req("REQ-API-01")
def test_upload_returns_202_with_a_uuid_job_id_and_queued_status(analytics):
    response = upload(analytics)
    assert response.status_code == 202
    body = response.json()
    assert set(body) == {"job_id", "status"}
    assert body["status"] == "queued"
    assert str(uuid.UUID(body["job_id"])) == body["job_id"]


@pytest.mark.req("REQ-API-01")
def test_sensitivity_defaults_to_medium(analytics):
    job_id = upload(analytics).json()["job_id"]
    assert analytics.get(f"/v1/jobs/{job_id}").json()["sensitivity"] == "medium"


@pytest.mark.req("REQ-API-01")
@pytest.mark.parametrize("sensitivity", ["low", "medium", "high"])
def test_each_valid_sensitivity_is_accepted_and_recorded(analytics, sensitivity):
    response = upload(analytics, sensitivity=sensitivity)
    assert response.status_code == 202
    job = analytics.get(f"/v1/jobs/{response.json()['job_id']}").json()
    assert job["sensitivity"] == sensitivity


@pytest.mark.req("REQ-API-01")
def test_every_upload_gets_its_own_job_id(analytics):
    ids = {upload(analytics).json()["job_id"] for _ in range(3)}
    assert len(ids) == 3


@pytest.mark.req("REQ-API-01")
def test_job_row_is_written_with_the_upload_name_and_sensitivity(analytics, db):
    job_id = upload(analytics, "single_box__mjpeg.avi", "high").json()["job_id"]
    row = db.execute(
        "SELECT filename, sensitivity FROM analytics.jobs WHERE id = %s", (job_id,)
    ).fetchone()
    assert row == ("single_box__mjpeg.avi", "high")


@pytest.mark.req("REQ-API-01")
def test_missing_file_field_is_rejected_with_422(analytics):
    response = analytics.post("/v1/jobs", data={"sensitivity": "low"})
    assert response.status_code == 422
    assert_error_body(response, "VALIDATION_ERROR")


# ----------------------------------------------------------------------------- REQ-ERR-05


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize("sensitivity", ["extreme", "", "HIGH", "Medium", " low", "1", "none"])
def test_invalid_sensitivity_is_rejected_with_422_and_creates_no_job(analytics, db, sensitivity):
    before = db.execute("SELECT count(*) FROM analytics.jobs").fetchone()[0]
    response = upload(analytics, sensitivity=sensitivity)
    assert response.status_code == 422
    assert_error_body(response, "VALIDATION_ERROR")
    assert db.execute("SELECT count(*) FROM analytics.jobs").fetchone()[0] == before


@pytest.mark.req("REQ-ERR-05")
@pytest.mark.parametrize("job_id", ["not-a-uuid", "123", "00000000-0000-0000-0000-00000000000g"])
def test_malformed_job_id_is_rejected_with_422(analytics, job_id):
    response = analytics.get(f"/v1/jobs/{job_id}")
    assert response.status_code == 422
    assert_error_body(response, "VALIDATION_ERROR")


# ----------------------------------------------------------------------------- REQ-API-02


@pytest.mark.req("REQ-API-02")
def test_status_of_a_new_job_has_the_documented_fields(analytics):
    job_id = upload(analytics).json()["job_id"]
    response = analytics.get(f"/v1/jobs/{job_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["job_id"] == job_id
    assert body["status"] in STATUSES
    assert isinstance(body["frames_processed"], int) and body["frames_processed"] >= 0
    assert "failure_code" in body
    if body["status"] != "failed":
        assert body["failure_code"] is None


@pytest.mark.req("REQ-API-02")
def test_unknown_job_id_returns_404_in_the_error_format(analytics):
    response = analytics.get(f"/v1/jobs/{uuid.uuid4()}")
    assert response.status_code == 404
    assert_error_body(response, "JOB_NOT_FOUND")


@pytest.mark.req("REQ-API-02")
def test_uppercase_uuid_finds_the_same_job(analytics):
    job_id = upload(analytics).json()["job_id"]
    assert analytics.get(f"/v1/jobs/{job_id.upper()}").status_code == 200


# ----------------------------------------------------------------------------- REQ-API-04


@pytest.mark.req("REQ-API-04")
def test_unknown_route_and_wrong_method_use_the_error_format(analytics):
    not_found = analytics.get("/v1/nope")
    assert not_found.status_code == 404
    assert_error_body(not_found, "NOT_FOUND")
    wrong_method = analytics.delete(f"/v1/jobs/{uuid.uuid4()}")
    assert wrong_method.status_code == 405
    assert_error_body(wrong_method, "METHOD_NOT_ALLOWED")
