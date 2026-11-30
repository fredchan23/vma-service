"""Event store HTTP routes (REQ-STORE-01..04)."""

import logging
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app import repo
from app.errors import error_response
from app.models import BatchAccepted, EventBatch, EventPage
from app.settings import get_settings

log = logging.getLogger("event-store")
router = APIRouter(prefix="/v1")

# Largest value Postgres accepts for OFFSET (bigint). Anything above it is a client error;
# without this cap it reached the database and came back as a bogus 503.
MAX_OFFSET = 2**63 - 1


def database_unavailable(exc: psycopg.Error, job_id: UUID, action: str) -> JSONResponse:
    log.error(
        "database error while %s",
        action,
        extra={"job_id": str(job_id), "error": str(exc)},
    )
    return error_response(503, "DATABASE_UNAVAILABLE", "Database is unavailable.")


@router.post("/events", status_code=201, response_model=BatchAccepted)
def post_events(batch: EventBatch):
    """Store a batch of events for one job in a single transaction (idempotent on event_id)."""
    settings = get_settings()
    try:
        repo.insert_events(
            settings.database_url, settings.db_connect_timeout_s, batch.job_id, batch.events
        )
    except psycopg.Error as exc:
        return database_unavailable(exc, batch.job_id, "storing events")
    log.info(
        "stored event batch",
        extra={"job_id": str(batch.job_id), "received": len(batch.events)},
    )
    return BatchAccepted(job_id=batch.job_id, received=len(batch.events))


@router.get("/events", response_model=EventPage)
def get_events(
    job_id: UUID,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
):
    """List a job's events ordered by start_frame."""
    settings = get_settings()
    try:
        events, total = repo.list_events(
            settings.database_url, settings.db_connect_timeout_s, job_id, limit, offset
        )
    except psycopg.Error as exc:
        return database_unavailable(exc, job_id, "listing events")
    return EventPage(job_id=job_id, events=events, total=total, limit=limit, offset=offset)
