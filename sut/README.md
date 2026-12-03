# The system under test

Two small FastAPI services and PostgreSQL, run with Docker Compose.

| Service | Port | Role |
| --- | --- | --- |
| analytics | 8000 | Public entry point: accepts a video, runs motion detection in the background, serves status and events |
| event-store | 8001 | Stores and returns events; owns its own table (separate Postgres role) |
| postgres | 5432 | Two schemas, one per service |

## Run

From the repo root: `bash scripts/up.sh` (build, start, wait for healthy) and `bash scripts/down.sh`.
`curl http://127.0.0.1:8000/health` reports liveness and database reachability (503 if the database is down).

## Use

```
curl -F file=@clip.mp4 -F sensitivity=medium http://127.0.0.1:8000/v1/jobs     # 202 {"job_id": "...", "status": "queued"}
curl http://127.0.0.1:8000/v1/jobs/<job_id>                                     # status, frames_processed, failure_code
curl http://127.0.0.1:8000/v1/jobs/<job_id>/events?limit=50&offset=0            # once the job is done
```

Or use a browser: open `http://127.0.0.1:8000/ui`, pick a clip and a sensitivity, and press Analyse.
The page posts to `POST /v1/jobs`, then moves to `/ui/jobs/<job_id>`, which shows a progress bar
(frames processed of the total) while the job runs and the events table when it is done. A rejected
upload stays on the form and shows the API's error code. The results page also works on its own for
any job id. To see the bar move on a short demo clip, start the stack with `PER_FRAME_DELAY_MS=50`.
Other endpoints: `/metrics` (Prometheus text) and `/docs` (OpenAPI, on both services).

The brief listed a front end as out of scope; these two pages are a small, server-rendered extension
(REQ-UI-01 to 05). They add no dependencies and do not change the API.

Input: MP4 (H.264) or AVI (MJPEG), up to 1080p and 60 s. `sensitivity` is `low`, `medium` (default) or
`high`. Every error has the body `{"error": {"code": "...", "message": "..."}}`. The full error table
(codes, statuses, causes) is in [`docs/spec/SPEC.md`](../docs/spec/SPEC.md).

An event is one continuous motion segment: `start_frame` and `end_frame` (0-based, inclusive),
`start_ms` and `end_ms` (frame timestamps), and `bbox` (x, y, w, h).

## Configuration

All settings are environment variables on the analytics container.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | none (required) | Postgres connection; the service refuses to start without it |
| `STORE_URL` | `http://event-store:8001` | Event store address |
| `MAX_UPLOAD_MB` | 50 | Upload limit, read as MiB |
| `MAX_CONCURRENT_JOBS` | 4 | Jobs processed at once |
| `STORE_RETRIES`, `STORE_BACKOFF_BASE_S` | 3, 1 | Event-store retries and first backoff (doubles each time) |
| `PER_FRAME_DELAY_MS` | 0 | Slows jobs down so tests can catch one mid-flight |
| `LOG_LEVEL` | INFO | JSON logs, one line per event |
| `FAULTS` | empty | Comma-separated planted defects; an unknown name stops startup. Leave empty for real use |
