"""Each service writes only its own table, enforced by Postgres roles (REQ-STORE-05)."""

import uuid

import psycopg
import pytest

ROLES = {
    "analytics_rw": "analytics_rw_dev",
    "store_rw": "store_rw_dev",
    "test_ro": "test_ro_dev",
}

INSERT_JOB = (
    "INSERT INTO analytics.jobs (id, filename, status, sensitivity) "
    "VALUES (%s, 'x.mp4', 'queued', 'medium')"
)
INSERT_EVENT = (
    "INSERT INTO store.events (event_id, job_id, start_frame, end_frame, start_ms, end_ms, "
    "bbox_x, bbox_y, bbox_w, bbox_h) VALUES (%s, %s, 1, 2, 40, 80, 0, 0, 10, 10)"
)


def attempt(db_url_for, role: str, sql: str, params: tuple) -> None:
    """Run one statement as `role` in its own transaction and commit it."""
    with psycopg.connect(db_url_for(role, ROLES[role])) as conn:
        conn.execute(sql, params)


@pytest.mark.req("REQ-STORE-05")
def test_analytics_role_can_write_jobs(db_url_for):
    attempt(db_url_for, "analytics_rw", INSERT_JOB, (uuid.uuid4(),))


@pytest.mark.req("REQ-STORE-05")
def test_store_role_can_write_events(db_url_for):
    attempt(db_url_for, "store_rw", INSERT_EVENT, (uuid.uuid4(), uuid.uuid4()))


@pytest.mark.req("REQ-STORE-05")
def test_store_role_cannot_write_jobs(db_url_for):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        attempt(db_url_for, "store_rw", INSERT_JOB, (uuid.uuid4(),))


@pytest.mark.req("REQ-STORE-05")
def test_analytics_role_cannot_write_events(db_url_for):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        attempt(db_url_for, "analytics_rw", INSERT_EVENT, (uuid.uuid4(), uuid.uuid4()))


@pytest.mark.req("REQ-STORE-05")
@pytest.mark.parametrize(
    ("sql", "params"),
    [
        (INSERT_JOB, (uuid.uuid4(),)),
        (INSERT_EVENT, (uuid.uuid4(), uuid.uuid4())),
        ("UPDATE analytics.jobs SET status = 'done'", ()),
        ("DELETE FROM store.events", ()),
    ],
    ids=["insert job", "insert event", "update job", "delete event"],
)
def test_read_only_role_cannot_write_either_table(db_url_for, sql, params):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        attempt(db_url_for, "test_ro", sql, params)


@pytest.mark.req("REQ-STORE-05")
def test_read_only_role_can_read_both_tables(db):
    db.execute("SELECT count(*) FROM analytics.jobs").fetchone()
    db.execute("SELECT count(*) FROM store.events").fetchone()


@pytest.mark.req("REQ-STORE-05")
def test_store_role_cannot_update_or_delete_events(db_url_for):
    """Events are insert-only: the idempotent insert never needs UPDATE or DELETE."""
    for sql in ("UPDATE store.events SET end_frame = end_frame", "DELETE FROM store.events"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            attempt(db_url_for, "store_rw", sql, ())
