"""Analytics service HTTP routes: job upload and status (REQ-API-01, 02)."""

import logging
from pathlib import Path, PurePath
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile

from app import jobs_repo, runner, store_client
from app.errors import error_response
from app.models import SENSITIVITIES, EventPage, JobCreated, JobStatus
from app.settings import get_settings
from app.video import MediaRejected, probe_media

log = logging.getLogger("analytics-service")
router = APIRouter(prefix="/v1")

# Largest value Postgres accepts for OFFSET (bigint). Anything above it is a client error;
# without this cap it reached the database and came back as a bogus 503.
MAX_OFFSET = 2**63 - 1

MAX_FILENAME_LENGTH = 255


def database_unavailable(exc: psycopg.Error, action: str, job_id: UUID | None = None):
    log.error(
        "database error while %s",
        action,
        extra={"job_id": str(job_id) if job_id else None, "error": str(exc)},
    )
    return error_response(503, "DATABASE_UNAVAILABLE", "Database is unavailable.")


def safe_filename(name: str | None) -> str:
    """Keep only the final path component of the client-supplied name."""
    base = PurePath((name or "upload").replace("\\", "/")).name or "upload"
    return base[:MAX_FILENAME_LENGTH]


class UploadTooLarge(Exception):
    pass


def save_upload(file: UploadFile, job_id: UUID) -> tuple[Path, int]:
    """Stream the upload to a temp file in chunks, refusing it once it passes the size limit.

    Returns the path and the number of bytes written. On UploadTooLarge nothing is left on disk.
    """
    limit = get_settings().max_upload_bytes
    directory = Path(get_settings().upload_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{job_id}{Path(safe_filename(file.filename)).suffix.lower()[:10]}"
    written = 0
    try:
        with target.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise UploadTooLarge
                out.write(chunk)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target, written


async def raw_sensitivity(request: Request) -> str | None:
    """The sensitivity form value exactly as sent, or None if the field is absent.

    FastAPI drops empty form values before they reach a parameter, so an empty string would
    silently become the default. Starlette has already parsed and cached the form, so reading
    it again here is free.
    """
    form = await request.form()
    value = form.get("sensitivity")
    return value if isinstance(value, str) else None


@router.post("/jobs", status_code=202, response_model=JobCreated)
def create_job(
    file: Annotated[UploadFile, File()],
    sent_sensitivity: Annotated[str | None, Depends(raw_sensitivity)],
    # Declared only so OpenAPI documents the field; the value is read through raw_sensitivity.
    sensitivity: Annotated[
        str | None, Form(description="low, medium or high (default medium)")
    ] = None,
):
    """Accept a video upload and queue a motion-analysis job."""
    chosen = "medium" if sent_sensitivity is None else sent_sensitivity
    if chosen not in SENSITIVITIES:
        return error_response(
            422,
            "VALIDATION_ERROR",
            f"sensitivity: must be one of {', '.join(SENSITIVITIES)}",
        )
    job_id = uuid4()
    filename = safe_filename(file.filename)
    try:
        path, size = save_upload(file, job_id)
    except UploadTooLarge:
        return error_response(
            413,
            "FILE_TOO_LARGE",
            f"The upload exceeds the limit of {get_settings().max_upload_mb} MB.",
        )
    if size == 0:
        path.unlink(missing_ok=True)
        return error_response(400, "EMPTY_FILE", "The uploaded file is empty.")
    try:
        probe_media(path)
    except MediaRejected as rejected:
        path.unlink(missing_ok=True)
        return error_response(400, rejected.code, str(rejected))
    try:
        jobs_repo.create_job(job_id, filename, chosen)
    except psycopg.Error as exc:
        path.unlink(missing_ok=True)
        return database_unavailable(exc, "creating job", job_id)
    log.info(
        "job queued",
        extra={"job_id": str(job_id), "upload_name": filename, "sensitivity": chosen},
    )
    runner.submit(job_id, path, chosen)
    return JobCreated(job_id=job_id, status="queued")


@router.get("/jobs/{job_id}", response_model=JobStatus)
def get_job(job_id: UUID):
    """Return a job's status and progress."""
    try:
        job = jobs_repo.get_job(job_id)
    except psycopg.Error as exc:
        return database_unavailable(exc, "reading job", job_id)
    if job is None:
        return error_response(404, "JOB_NOT_FOUND", f"No job {job_id}.")
    return job


@router.get("/jobs/{job_id}/events", response_model=EventPage)
def get_job_events(
    job_id: UUID,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
):
    """List a finished job's events ordered by start_frame."""
    try:
        job = jobs_repo.get_job(job_id)
    except psycopg.Error as exc:
        return database_unavailable(exc, "reading job", job_id)
    if job is None:
        return error_response(404, "JOB_NOT_FOUND", f"No job {job_id}.")
    if job.status != "done":
        return error_response(
            409, "JOB_NOT_DONE", f"Job {job_id} is {job.status}; events exist once it is done."
        )
    try:
        page = store_client.list_events(job_id, limit, offset)
    except store_client.StoreUnavailable as exc:
        log.error("event store unavailable", extra={"job_id": str(job_id), "error": str(exc)})
        return error_response(503, "STORE_UNAVAILABLE", "Event store is unavailable.")
    return page
