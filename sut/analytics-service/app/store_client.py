"""Client for the event store's POST /v1/events (REQ-STORE-01, 04)."""

from uuid import UUID

import httpx

from app.detector import Event
from app.settings import get_settings


class StoreUnavailable(Exception):
    """The event store could not be reached or refused the batch."""


def event_payload(event_id: UUID, event: Event, start_ms: int, end_ms: int) -> dict:
    x, y, w, h = event.bbox
    return {
        "event_id": str(event_id),
        "event_type": "motion",
        "start_frame": event.start_frame,
        "end_frame": event.end_frame,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "bbox": {"x": x, "y": y, "w": w, "h": h},
    }


def post_events(job_id: UUID, events: list[dict]) -> None:
    """Send every event of a job in one request; raises StoreUnavailable on any failure."""
    settings = get_settings()
    try:
        response = httpx.post(
            f"{settings.store_url}/v1/events",
            json={"job_id": str(job_id), "events": events},
            timeout=settings.store_timeout_s,
        )
    except httpx.HTTPError as exc:
        raise StoreUnavailable(f"event store unreachable: {exc}") from exc
    if response.status_code != 201:
        raise StoreUnavailable(f"event store answered {response.status_code}: {response.text}")


def list_events(job_id: UUID, limit: int, offset: int) -> dict:
    """Fetch one page of a job's events from the event store; raises StoreUnavailable."""
    settings = get_settings()
    try:
        response = httpx.get(
            f"{settings.store_url}/v1/events",
            params={"job_id": str(job_id), "limit": limit, "offset": offset},
            timeout=settings.store_timeout_s,
        )
    except httpx.HTTPError as exc:
        raise StoreUnavailable(f"event store unreachable: {exc}") from exc
    if response.status_code != 200:
        raise StoreUnavailable(f"event store answered {response.status_code}: {response.text}")
    return response.json()
