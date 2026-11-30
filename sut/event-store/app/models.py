"""Request and response bodies for the event store (REQ-STORE-01..03)."""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class BBox(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: StrictInt
    y: StrictInt
    w: StrictInt = Field(gt=0)
    h: StrictInt = Field(gt=0)


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: Literal["motion"] = "motion"
    start_frame: StrictInt = Field(ge=0)
    end_frame: StrictInt
    start_ms: StrictInt = Field(ge=0)
    end_ms: StrictInt
    bbox: BBox

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.start_frame > self.end_frame:
            raise ValueError("start_frame must not be greater than end_frame")
        if self.start_ms > self.end_ms:
            raise ValueError("start_ms must not be greater than end_ms")
        return self


class EventBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: UUID
    events: list[EventIn] = Field(min_length=1, max_length=10_000)


class EventOut(EventIn):
    job_id: UUID


class BatchAccepted(BaseModel):
    job_id: UUID
    received: int


class EventPage(BaseModel):
    job_id: UUID
    events: list[EventOut]
    total: int
    limit: int
    offset: int
