"""Background job runner: reader, detector and event store client, one job at a time per slot.

Concurrency is bounded by MAX_CONCURRENT_JOBS worker threads; jobs submitted beyond that wait
in the executor queue and stay `queued` until a worker picks them up.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np

from app import faults, jobs_repo, store_client
from app.detector import build_events, frame_to_ms, motion_frames
from app.metrics import METRICS
from app.presets import get_preset
from app.settings import get_settings
from app.video import VideoOpenError, VideoReader

log = logging.getLogger("analytics-service.runner")

PROGRESS_EVERY_FRAMES = 25  # progress write interval when there is no per-frame delay


class JobFailure(Exception):
    """A job that must end `failed` with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@lru_cache
def _executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(
        max_workers=get_settings().max_concurrent_jobs, thread_name_prefix="job"
    )


def submit(job_id: UUID, path: Path, sensitivity: str) -> None:
    """Queue a job for background processing."""
    METRICS.job("queued")
    _executor().submit(run_job, job_id, path, sensitivity)


def _frames_with_progress(
    reader: VideoReader, job_id: UUID, delay_s: float
) -> Iterator[np.ndarray]:
    """Yield frames, pacing them if asked and recording progress as they are consumed."""
    every = 1 if delay_s > 0 else PROGRESS_EVERY_FRAMES
    for frame in reader.frames():
        yield frame
        if delay_s > 0:
            time.sleep(delay_s)
        if reader.frames_read % every == 0:
            if faults.enabled("progress-not-updated"):  # planted defect, REQ-FLT-02
                continue
            jobs_repo.update_progress(job_id, reader.frames_read)


def run_job(job_id: UUID, path: Path, sensitivity: str) -> None:
    """Process one uploaded clip end to end. Never raises: every outcome is written to the job."""
    extra = {"job_id": str(job_id)}
    frames_read = 0
    try:
        jobs_repo.mark_processing(job_id)
        log.info("job started", extra={**extra, "sensitivity": sensitivity})
        frames_read = _process(job_id, path, sensitivity)
        jobs_repo.mark_done(job_id, frames_read)
        METRICS.job("done")
        METRICS.frames(frames_read)
        log.info("job done", extra={**extra, "frames_processed": frames_read})
    except JobFailure as failure:
        log.warning(
            "job failed", extra={**extra, "failure_code": failure.code, "error": str(failure)}
        )
        _record_failure(job_id, failure.code)
    except Exception:
        log.exception("job crashed", extra=extra)
        _record_failure(job_id, "INTERNAL_ERROR")
    finally:
        path.unlink(missing_ok=True)


def _record_failure(job_id: UUID, code: str) -> None:
    METRICS.job("failed")
    try:
        jobs_repo.mark_failed(job_id, code)
    except Exception:
        log.exception("could not record job failure", extra={"job_id": str(job_id), "code": code})


def _process(job_id: UUID, path: Path, sensitivity: str) -> int:
    settings = get_settings()
    preset = get_preset(sensitivity)
    try:
        reader_cm = VideoReader(path)
    except VideoOpenError as exc:
        raise JobFailure("INVALID_MEDIA", str(exc)) from exc

    with reader_cm as reader:
        jobs_repo.set_media_info(
            job_id, reader.fps, reader.width, reader.height, reader.frame_count
        )
        frames = _frames_with_progress(reader, job_id, settings.per_frame_delay_ms / 1000)
        motion = motion_frames(frames, threshold=preset.threshold, min_area=preset.min_area)
        events = build_events(motion)
        if reader.frames_read < reader.frame_count:
            raise JobFailure(
                "DECODE_ERROR",
                f"decoded {reader.frames_read} of {reader.frame_count} frames",
            )
        payload = [
            store_client.event_payload(
                uuid4(),
                e,
                frame_to_ms(e.start_frame, reader.fps),
                frame_to_ms(e.end_frame, reader.fps),
            )
            for e in events
        ]
        frames_read = reader.frames_read

    if faults.enabled("drop-last-event") and payload:  # planted defect, REQ-FLT-02
        payload = payload[:-1]
    if payload:
        try:
            store_client.post_events(job_id, payload)
        except store_client.StoreUnavailable as exc:
            raise JobFailure("STORE_UNAVAILABLE", str(exc)) from exc
        except store_client.StoreRejected as exc:
            raise JobFailure("STORE_REJECTED", str(exc)) from exc
    return frames_read
