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


def mark_processing(job_id: UUID) -> None:
    with _connect() as conn:
        conn.execute("UPDATE analytics.jobs SET status = 'processing' WHERE id = %s", (job_id,))


def set_media_info(job_id: UUID, fps: float, width: int, height: int, frame_count: int) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE analytics.jobs SET fps = %s, width = %s, height = %s, frame_count = %s "
            "WHERE id = %s",
            (fps, width, height, frame_count, job_id),
        )


def get_frame_count(job_id: UUID) -> int | None:
    """Frames the container header claims, for the progress bar; None until the job starts.

    Kept out of JobStatus so the public API response does not change (REQ-UI-05).
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT frame_count FROM analytics.jobs WHERE id = %s", (job_id,)
        ).fetchone()
    return row[0] if row else None


def update_progress(job_id: UUID, frames_processed: int) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE analytics.jobs SET frames_processed = %s WHERE id = %s",
            (frames_processed, job_id),
        )


def mark_done(job_id: UUID, frames_processed: int) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE analytics.jobs SET status = 'done', frames_processed = %s, "
            "finished_at = now() WHERE id = %s",
            (frames_processed, job_id),
        )


def mark_failed(job_id: UUID, failure_code: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE analytics.jobs SET status = 'failed', failure_code = %s, "
            "finished_at = now() WHERE id = %s",
            (failure_code, job_id),
        )


def sweep_interrupted() -> int:
    """Fail every job a previous run left `queued` or `processing`; returns how many (REQ-ERR-08).

    Both states belong to a process that no longer exists: a processing job was running there, and
    a queued job waits in an in-memory queue that did not survive. Finished jobs are never touched,
    so the sweep is safe to repeat.
    """
    with _connect() as conn:
        cursor = conn.execute(
            "UPDATE analytics.jobs SET status = 'failed', failure_code = 'INTERRUPTED', "
            "finished_at = now() WHERE status IN ('queued', 'processing')"
        )
        return cursor.rowcount
