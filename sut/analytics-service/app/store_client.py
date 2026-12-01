"""Client for the event store (REQ-STORE-01, 02, 04 and REQ-ERR-07).

POST /v1/events is retried with exponential backoff. Every attempt resends the same event ids,
and the store ignores ids it already has (REQ-STORE-02), so a retry after a half-delivered batch
cannot create duplicates.
"""

import logging
import time
from collections.abc import Callable
from uuid import UUID, uuid4

import httpx

from app import faults
from app.detector import Event
from app.settings import get_settings

log = logging.getLogger("analytics-service.store")


class StoreUnavailable(Exception):
    """The event store could not be reached, or kept failing, after every retry."""


class StoreRejected(Exception):
    """The event store refused the batch (a 4xx). Retrying cannot help, so it is not retried."""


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


def backoff_schedule(retries: int | None = None, base_s: float | None = None) -> list[float]:
    """Seconds to wait before each retry: base, 2 * base, 4 * base, ... (default 1, 2, 4)."""
    settings = get_settings()
    retries = settings.store_retries if retries is None else retries
    base_s = settings.store_backoff_base_s if base_s is None else base_s
    return [base_s * 2**n for n in range(retries)]


def _send(url: str, body: dict, timeout: float) -> httpx.Response:
    return httpx.post(url, json=body, timeout=timeout)


def post_events(
    job_id: UUID,
    events: list[dict],
    *,
    send: Callable[[str, dict, float], httpx.Response] = _send,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Send every event of a job in one request, retrying on connection errors and 5xx.

    Raises StoreUnavailable once the retries are used up, StoreRejected on a 4xx.
    """
    settings = get_settings()
    url = f"{settings.store_url}/v1/events"
    body = {"job_id": str(job_id), "events": events}
    delays = backoff_schedule()
    attempts = len(delays) + 1
    extra = {"job_id": str(job_id)}

    for attempt in range(1, attempts + 1):
        if attempt > 1 and faults.enabled("retry-new-event-ids"):  # planted defect, REQ-FLT-02
            body = {**body, "events": [{**e, "event_id": str(uuid4())} for e in events]}
        try:
            response = send(url, body, settings.store_timeout_s)
        except httpx.HTTPError as exc:
            reason = f"event store unreachable: {exc!r}"
        else:
            if response.status_code == 201:
                return
            if response.status_code < 500:
                raise StoreRejected(f"event store answered {response.status_code}: {response.text}")
            reason = f"event store answered {response.status_code}"

        if attempt == attempts:
            log.error(
                "store post failed on attempt %d of %d, giving up",
                attempt,
                attempts,
                extra={**extra, "error": reason},
            )
            raise StoreUnavailable(f"{reason} (gave up after {attempts} attempts)")
        delay = delays[attempt - 1]
        log.warning(
            "store post failed on attempt %d of %d, retrying in %.2fs",
            attempt,
            attempts,
            delay,
            extra={**extra, "error": reason},
        )
        sleep(delay)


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
