"""Jobs persistence. Writes only analytics.jobs (REQ-STORE-05)."""

from uuid import UUID

import psycopg

from app.models import JobStatus
from app.settings import get_settings

SELECT_JOB = """
SELECT id, status, sensitivity, frames_processed, failure_code, fps, width, height
FROM analytics.jobs WHERE id = %s
"""


def _connect() -> psycopg.Connection:
    settings = get_settings()
    return psycopg.connect(settings.database_url, connect_timeout=settings.db_connect_timeout_s)


def create_job(job_id: UUID, filename: str, sensitivity: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO analytics.jobs (id, filename, status, sensitivity) "
            "VALUES (%s, %s, 'queued', %s)",
            (job_id, filename, sensitivity),
        )


def get_job(job_id: UUID) -> JobStatus | None:
    with _connect() as conn:
        row = conn.execute(SELECT_JOB, (job_id,)).fetchone()
    if row is None:
        return None
    return JobStatus(
        job_id=row[0],
        status=row[1],
        sensitivity=row[2],
        frames_processed=row[3],
        failure_code=row[4],
        fps=row[5],
        width=row[6],
        height=row[7],
    )
