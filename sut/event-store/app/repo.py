"""Event store persistence. Writes only store.events (REQ-STORE-05)."""

from uuid import UUID

import psycopg

from app.models import BBox, EventIn, EventOut

INSERT_SQL = """
INSERT INTO store.events
    (event_id, job_id, event_type, start_frame, end_frame, start_ms, end_ms,
     bbox_x, bbox_y, bbox_w, bbox_h)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO NOTHING
"""

SELECT_SQL = """
SELECT event_id, job_id, event_type, start_frame, end_frame, start_ms, end_ms,
       bbox_x, bbox_y, bbox_w, bbox_h
FROM store.events
WHERE job_id = %s
ORDER BY start_frame, event_id
LIMIT %s OFFSET %s
"""


def insert_events(database_url: str, timeout_s: int, job_id: UUID, events: list[EventIn]) -> None:
    """Insert every event in one transaction; events already stored are skipped (REQ-STORE-02)."""
    rows = [
        (
            e.event_id,
            job_id,
            e.event_type,
            e.start_frame,
            e.end_frame,
            e.start_ms,
            e.end_ms,
            e.bbox.x,
            e.bbox.y,
            e.bbox.w,
            e.bbox.h,
        )
        for e in events
    ]
    # `with connect()` commits on success and rolls back on any exception: all or nothing.
    with psycopg.connect(database_url, connect_timeout=timeout_s) as conn:
        conn.cursor().executemany(INSERT_SQL, rows)


def list_events(
    database_url: str, timeout_s: int, job_id: UUID, limit: int, offset: int
) -> tuple[list[EventOut], int]:
    with psycopg.connect(database_url, connect_timeout=timeout_s) as conn:
        total = conn.execute(
            "SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)
        ).fetchone()[0]
        rows = conn.execute(SELECT_SQL, (job_id, limit, offset)).fetchall()
    events = [
        EventOut(
            event_id=r[0],
            job_id=r[1],
            event_type=r[2],
            start_frame=r[3],
            end_frame=r[4],
            start_ms=r[5],
            end_ms=r[6],
            bbox=BBox(x=r[7], y=r[8], w=r[9], h=r[10]),
        )
        for r in rows
    ]
    return events, total
