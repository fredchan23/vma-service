# SUT Brief: Video Motion Analytics Service

Nov 30, 2026 · @Fred

## Purpose and scope

Build a small containerised service that detects motion in uploaded video clips and stores the results as events. It is the system under test (SUT) for a functional QA portfolio, so it must be easy to build and rich enough to test: two services, a database, media input and real failure modes.

- **In scope:** clip upload, OpenCV motion detection, event storage, event query API, health checks, structured logs.
- **Out of scope:** live RTSP streams, ML models or GPU, authentication, front end, scaling.
- **Design rule:** behaviour is deterministic. The same clip always produces the same events, so tests can assert exact results. Testability and correctness outrank detection accuracy.

## Architecture

&#91;embedded content: architecture · 2 services, 1 database\]

Clients call the analytics service only. It keeps job state in the jobs table and hands events to the event store, which owns the events table. Both run in one Docker Compose file.

## API contract

The analytics service is the public entry point. The event store is internal but its port stays exposed in the test environment so it can be tested directly. All errors use one body: `{"error": {"code": "INVALID_MEDIA", "message": "..."}}`.

| Service | Endpoint | Purpose | Success | Errors |
| --- | --- | --- | --- | --- |
| analytics | `POST /v1/jobs` | Upload clip (multipart field `file`, optional `sensitivity`: low, medium, high; default medium) | 202 with `job_id`, `status` | 400, 413, 422 |
| analytics | `GET /v1/jobs/{job_id}` | Job status: queued, processing, done, failed; frames processed; failure reason | 200 | 404, 422 |
| analytics | `GET /v1/jobs/{job_id}/events` | Events for a finished job, paged (`limit`, `offset`) | 200 | 404, 409 if not done |
| analytics | `GET /health` | Liveness plus database reachability | 200 | 503 |
| event store | `POST /v1/events` | Batch insert events for a job | 201 | 422 |
| event store | `GET /v1/events?job_id=` | Query events by job | 200 | 422 |
| event store | `GET /health` | Liveness plus database reachability | 200 | 503 |

## Detection behaviour and data model

Motion is found by frame differencing: decode with OpenCV, convert to grayscale, blur, take the absolute difference from the previous frame, threshold, dilate, and find contours. A frame has motion when any contour meets the minimum area. Sensitivity sets the threshold and minimum area; starting values are low 40 and 2000 px, medium 25 and 800 px, high 15 and 300 px, to be tuned against test clips.

One event is one continuous motion segment. Gaps shorter than 5 frames are merged. Timestamps come from frame index and clip fps, never wall-clock time.

- **Event fields:** `event_id` (UUID), `job_id`, `event_type` (`motion`), `start_frame`, `end_frame`, `start_ms`, `end_ms`, `bbox` (x, y, w, h: union of the segment's contours).
- **Tables:** `jobs` (analytics service: id, filename, status, sensitivity, fps, width, height, frames\_processed, failure\_code, created\_at, finished\_at) and `events` (event store: the fields above plus `created_at`, indexed on `job_id`). Each service writes only its own table.

## Error handling and testability

Every abnormal condition must produce a defined, documented result. These are the behaviours the test suite will assert.

| Condition | Expected result |
| --- | --- |
| Zero-byte file | 400, `EMPTY_FILE`; no job created |
| Not a video, or corrupt header | 400, `INVALID_MEDIA`; no job created |
| Container or codec not supported | 400, `UNSUPPORTED_FORMAT`; no job created |
| File above `MAX_UPLOAD_MB` (default 50) | 413, `FILE_TOO_LARGE` |
| Invalid `sensitivity` or malformed job id | 422 |
| Truncated video (valid header, broken tail) | Job `failed`, `DECODE_ERROR`; no events stored |
| Event store unreachable | 3 retries (1 s, 2 s, 4 s), then job `failed`, `STORE_UNAVAILABLE`; `/health` returns 503 if the database is down |
| Service restarts mid-job | On startup, jobs left in `processing` become `failed`, `INTERRUPTED` |

Testability requirements:

- All settings come from environment variables (`MAX_UPLOAD_MB`, `DATABASE_URL`, `STORE_URL`, `LOG_LEVEL`, retry values).
- `PER_FRAME_DELAY_MS` (default 0) slows processing so tests can kill a container mid-job or create concurrent load.
- Logs are JSON, one line per event, and carry `job_id` on every line.
- Events are written in one batch at job end, so a failed job never leaves partial events.

## Targets, stack and layout

- **Inputs:** MP4 (H.264) and AVI (MJPEG), up to 1080p, up to 60 s.
- **Performance (proposed):** at least real-time processing of a 30 s 720p clip on a laptop; 4 concurrent jobs without errors; `docker compose up` healthy within 60 s.
- **Stack:** Python 3.12, FastAPI with Uvicorn, `opencv-python-headless`, PostgreSQL 16, Docker Compose, pinned dependencies. A `Makefile` wraps `up`, `down` and `logs`.

```
sut/
  analytics-service/   app/, Dockerfile, requirements.txt
  event-store/         app/, Dockerfile, requirements.txt
  db/init.sql
  docker-compose.yml
  Makefile
  README.md
```

## Acceptance criteria and open questions

Done means all of these pass:

- [ ] `docker compose up` brings both services and Postgres to healthy.
- [ ] A valid clip returns 202, the job reaches `done`, and its events are retrievable.
- [ ] A synthetic clip with a box moving between known frames yields events within 2 frames of the known start and end.
- [ ] Every row of the error table returns the specified status and code.
- [ ] Stopping the event store mid-job ends the job as `failed`, not hung.
- [ ] OpenAPI docs are served at `/docs` on both services, and the README covers run, config and API.

Please review and advise on:

1. Processing model: is FastAPI background tasks enough, or should a queue be used?
2. Should events be all-or-nothing per job (proposed), or kept up to the point of failure?
3. Should clients read events through the analytics service (proposed) or call the event store directly?
4. One Postgres with a schema per service (proposed), or separate databases?
5. Is a `/metrics` endpoint worth adding now for later performance testing?
6. Are the sensitivity values and 5-frame merge gap sensible starting points?
