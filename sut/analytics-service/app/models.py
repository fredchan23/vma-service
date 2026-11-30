"""Request and response bodies for the analytics service (REQ-API-01..03)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

SENSITIVITIES = ("low", "medium", "high")
Sensitivity = Literal["low", "medium", "high"]
JobState = Literal["queued", "processing", "done", "failed"]


class JobCreated(BaseModel):
    job_id: UUID
    status: JobState


class JobStatus(BaseModel):
    job_id: UUID
    status: JobState
    sensitivity: Sensitivity
    frames_processed: int
    failure_code: str | None = None
    fps: float | None = None
    width: int | None = None
    height: int | None = None


class BBox(BaseModel):
    x: int
    y: int
    w: int
    h: int


class Event(BaseModel):
    event_id: UUID
    job_id: UUID
    event_type: Literal["motion"]
    start_frame: int
    end_frame: int
    start_ms: int
    end_ms: int
    bbox: BBox


class EventPage(BaseModel):
    job_id: UUID
    events: list[Event]
    total: int
    limit: int
    offset: int
