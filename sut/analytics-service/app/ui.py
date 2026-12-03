"""Routes for the upload page (GET /ui) and results page (GET /ui/jobs/{job_id}).

REQ-UI-01 to 05. HTML is in ui_html.
"""

import logging
from uuid import UUID

import psycopg
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app import jobs_repo, store_client
from app.ui_html import render_job, render_message, render_upload

log = logging.getLogger("analytics-service")
router = APIRouter()

# One page of events is all the page shows; the API pages through the rest.
EVENT_LIMIT = 500


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def upload_page() -> HTMLResponse:
    """Form that uploads a clip to the API and moves on to its results page (REQ-UI-04)."""
    return HTMLResponse(render_upload())


@router.get("/ui/jobs/{job_id}", response_class=HTMLResponse, include_in_schema=False)
def job_page(job_id: str) -> HTMLResponse:
    """Status and events for one job, as HTML (REQ-UI-01 to 03)."""
    not_found = HTMLResponse(
        render_message("Job not found", f"There is no job {job_id}.", "not-found"),
        status_code=404,
    )
    try:
        parsed = UUID(job_id)
    except ValueError:
        return not_found
    try:
        job = jobs_repo.get_job(parsed)
    except psycopg.Error as exc:
        log.error("database error rendering page", extra={"job_id": job_id, "error": str(exc)})
        return HTMLResponse(
            render_message("Unavailable", "The database is unavailable.", "unavailable"), 503
        )
    if job is None:
        return not_found
    if job.status != "done":
        try:
            frame_count = jobs_repo.get_frame_count(parsed)
        except psycopg.Error:
            frame_count = None  # the bar falls back to indeterminate; status is still right
        return HTMLResponse(render_job(job, frame_count=frame_count))
    try:
        result = store_client.list_events(parsed, EVENT_LIMIT, 0)
    except store_client.StoreUnavailable as exc:
        log.error("event store unavailable", extra={"job_id": job_id, "error": str(exc)})
        return HTMLResponse(
            render_message("Unavailable", "The event store is unavailable.", "unavailable"), 503
        )
    return HTMLResponse(render_job(job, result["events"], result["total"]))
