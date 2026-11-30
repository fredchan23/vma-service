"""Three-way agreement: API output, rows in store.events and expected.json (REQ-STORE-04).

Connects as the read-only role. Also checks that the analytics.jobs row matches the clip.
"""

import pytest
from helpers import (
    EXPECTED,
    assert_events_match,
    expected_events,
    happy_cases,
    tolerance_for,
)

CASES = happy_cases()
IDS = [f"{name}-{level}" for name, level in CASES]

EVENT_COLUMNS = (
    "event_id, event_type, start_frame, end_frame, start_ms, end_ms, bbox_x, bbox_y, bbox_w, bbox_h"
)


def event_rows(db, job_id: str) -> list[dict]:
    rows = db.execute(
        f"SELECT {EVENT_COLUMNS} FROM store.events WHERE job_id = %s "
        "ORDER BY start_frame, event_id",
        (job_id,),
    ).fetchall()
    keys = EVENT_COLUMNS.replace(" ", "").split(",")
    return [dict(zip(keys, row, strict=True)) for row in rows]


@pytest.mark.req("REQ-STORE-04")
@pytest.mark.parametrize(("clip", "sensitivity"), CASES, ids=IDS)
def test_api_database_and_expected_json_agree(db, run_clip, clip, sensitivity):
    result = run_clip(clip, sensitivity)
    assert result["job"]["status"] == "done", result["job"]
    rows = event_rows(db, result["job_id"])
    api = result["events"]

    # database rows == API output, field for field
    assert len(rows) == len(api)
    for row, event in zip(rows, api, strict=True):
        assert str(row["event_id"]) == event["event_id"]
        assert row["event_type"] == event["event_type"] == "motion"
        for key in ("start_frame", "end_frame", "start_ms", "end_ms"):
            assert row[key] == event[key], key
        assert (row["bbox_x"], row["bbox_y"], row["bbox_w"], row["bbox_h"]) == (
            event["bbox"]["x"],
            event["bbox"]["y"],
            event["bbox"]["w"],
            event["bbox"]["h"],
        )

    # ... and both match the oracle's expectation
    assert_events_match(rows, expected_events(clip, sensitivity), tolerance_for(clip))


@pytest.mark.req("REQ-API-02")
@pytest.mark.parametrize(("clip", "sensitivity"), CASES, ids=IDS)
def test_jobs_row_matches_the_clip(db, run_clip, clip, sensitivity):
    result = run_clip(clip, sensitivity)
    row = db.execute(
        "SELECT filename, status, sensitivity, fps, width, height, frames_processed, "
        "failure_code, finished_at IS NOT NULL FROM analytics.jobs WHERE id = %s",
        (result["job_id"],),
    ).fetchone()
    info = EXPECTED[clip.split("__")[0]]
    num, _, den = info["fps"].partition("/")

    filename, status, stored_sensitivity, fps, width, height, frames, failure, finished = row
    assert filename == clip
    assert (status, stored_sensitivity, failure) == ("done", sensitivity, None)
    assert (width, height, frames) == (info["width"], info["height"], info["frames"])
    assert fps == pytest.approx(float(num) / float(den or 1), abs=1e-3)
    assert finished


@pytest.mark.req("REQ-STORE-04")
@pytest.mark.parametrize(("clip", "sensitivity"), CASES[:6], ids=IDS[:6])
def test_every_event_belongs_to_exactly_one_job_and_ids_are_unique(db, run_clip, clip, sensitivity):
    job_id = run_clip(clip, sensitivity)["job_id"]
    ids = [r["event_id"] for r in event_rows(db, job_id)]
    assert len(ids) == len(set(ids))
    other = db.execute(
        "SELECT count(*) FROM store.events WHERE event_id = ANY(%s) AND job_id <> %s",
        (ids, job_id),
    ).fetchone()[0]
    assert other == 0
