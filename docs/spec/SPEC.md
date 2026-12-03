# Spec: Video Motion Analytics SUT and Test Portfolio

Status: APPROVED (all nine proposals approved, open questions resolved). Plan: `tasks/plan.md`; tasks: `tasks/todo.md`.

Sources: `docs/SUT Brief Video Motion Analytics Service.md` (the brief) and `docs/ideas/video-motion-sut-test-portfolio.md` (decisions and rationale). Where this spec adds or changes something in the brief, it is listed under "Decisions proposed in this spec" for approval.

## Objective

Build a small containerised service that detects motion in uploaded video clips and stores the results as events, **as the system under test for a functional-QA portfolio**. The audience is a recruiter who reads the test layer, so the deliverable is the tested system plus visible evidence: a CI badge, a published HTML report, a root-cause analysis (RCA), and a found-versus-planted defect score.

Design rule (from the brief): behaviour is deterministic. The same clip always produces the same events, so tests assert exact results. Testability and correctness outrank detection accuracy.

Success looks like: a reviewer opens the README, clicks to a green CI run and a published report, sees every error-table row and every test layer traced to a requirement ID, and can read the RCA in under five minutes.

Build approach: thin vertical slices, test layer first (ground-truth clip generator and `expected.json` before the detector). Each slice ends with green CI.

## Tech Stack

- SUT: Python 3.13 (changed from the brief's 3.12 so the SUT, the tests and the host share one minor version), FastAPI, Uvicorn, `opencv-python-headless`, PostgreSQL 16, Docker Compose. Exact versions are pinned in each `requirements.txt` in slice 0. `opencv-python-headless` and `numpy` are pinned to the same exact versions in the SUT and the test tools, because the OpenCV wheel bundles its own FFmpeg and decoding can change between releases; a unit test fails if the pins differ. Base images (Python, Postgres) are pinned by digest.
- Database access: psycopg 3 (confirmed).
- Test tooling (host venv): pytest, pytest-cov, pytest-html, pytest-timeout, httpx, psycopg, Locust, pytest-playwright, ruff. Pinned in `tests/requirements.txt`.
- Clip generation and ground-truth measurement: a `test-tools` container (`tests/tools/Dockerfile`) built on `python:3.13-slim` pinned by digest, with FFmpeg installed by `apt-get install ffmpeg` and the same pinned `opencv-python-headless` as the SUT. The same encoder therefore builds the clips on Windows and in CI. FFmpeg is not required on the host.
- CI: GitHub Actions, report published to GitHub Pages. Public repository.
- Host: Windows with Git Bash, Docker 29, Python 3.13 locally. CI pins Python 3.13 (`actions/setup-python`), and the SUT and test-tools images use `python:3.13-slim`. Tests and SUT therefore run on the same minor version. `make` is not installed locally.

## Commands

All commands run from the repo root. Bash scripts are primary; the Makefile only wraps them.

```
Up (build, start, wait for healthy):   bash scripts/up.sh          # docker compose -f sut/docker-compose.yml up -d --build --wait
Down (and remove volumes):             bash scripts/down.sh
Logs:                                  bash scripts/logs.sh [service]
Health check (both services + DB):     bash scripts/healthcheck.sh
Generate ground-truth clips:           bash scripts/gen-clips.sh   # runs pinned FFmpeg container, writes tests/data/clips/ and tests/data/expected.json
Measure clips against expected.json:   bash scripts/measure-clips.sh [--check]   # runs in the test-tools container; writes tests/data/tiers.json and docs/ground-truth-tiers.md
Test setup (venv + deps):              bash scripts/setup.sh
Run fast suite (unit, API, SQL):       bash scripts/test.sh fast
Run fault-injection suite:             bash scripts/test.sh fault
Run everything:                        bash scripts/test.sh all

Unit + coverage:   pytest tests/unit --cov=sut/analytics-service/app/detector --cov-branch --cov-report=html:reports/coverage --cov-report=term-missing
API + SQL:         pytest tests/api tests/sql -m "not fault" --html=reports/report.html --self-contained-html
Fault injection:   pytest tests/fault -m fault --html=reports/fault-report.html --self-contained-html
UI (Playwright):   pytest tests/ui --html=reports/ui-report.html --self-contained-html
Performance:       locust -f tests/perf/locustfile.py --headless -u 4 -r 1 -t 60s --host http://localhost:8000 --html reports/perf.html
Lint / format:     ruff check . && ruff format --check .
Makefile wrappers: make up | make down | make logs | make test
```

Default ports in the test environment: analytics 8000, event store 8001, Postgres 5432 (exposed for SQL validation and direct tests).

## Project Structure

```
sut/
  analytics-service/
    app/                 FastAPI app: routes, settings, job runner, logging
      detector.py        PURE: frames in, events out. No FastAPI, no file or DB access.
      faults.py          FAULTS flag registry (one place)
    Dockerfile
    requirements.txt
  event-store/
    app/
    Dockerfile
    requirements.txt
  db/init.sql            schemas, tables, roles, indexes
  docker-compose.yml
  Makefile               thin wrapper over scripts/
  README.md              run, config, API (SUT-level)
tests/
  data/                  FFmpeg generator script, committed expected.json, committed clips plus manifest.json (ffmpeg version, SHA-256 per clip)
  tools/                 test-tools Dockerfile (python:3.13-slim by digest + apt ffmpeg + pinned opencv), measure script
  unit/                  white-box detector tests + coverage
  api/                   black-box pytest: normal, boundary, abnormal, concurrent
  sql/                   API vs DB rows vs expected.json
  fault/                 container-kill tests (event store, Postgres, restart mid-job)
  perf/                  locustfile.py
  ui/                    Playwright tests (slice 7)
  conftest.py            fixtures, `req` marker, Docker helpers
  requirements.txt
scripts/                 setup.sh up.sh down.sh logs.sh healthcheck.sh gen-clips.sh measure-clips.sh test.sh
docs/
  SUT Brief ... .md
  ideas/                 idea one-pager
  spec/SPEC.md           this file
  rca/                   RCA write-ups
  faults.md              planted-defect catalogue (written AFTER the suite is green)
  bugs/                  bug reports
.github/workflows/       ci.yml (lint, fast, fault, report), perf.yml (manual/nightly), faults-matrix.yml
.gitattributes
reports/                 generated, git-ignored
```

## Requirements

Requirement IDs are stable. Every test carries its ID with `@pytest.mark.req("REQ-XXX-NN")`, and the HTML report groups results by ID.

### Jobs API (analytics service)

| ID | Requirement |
| --- | --- |
| REQ-API-01 | `POST /v1/jobs` accepts multipart field `file` and optional `sensitivity` in {low, medium, high}, default medium. Returns 202 with `job_id` (UUID) and `status` = `queued`. |
| REQ-API-02 | `GET /v1/jobs/{job_id}` returns 200 with status in {queued, processing, done, failed}, `frames_processed`, and `failure_code` (null unless failed). 404 for an unknown valid id; 422 for a malformed id. |
| REQ-API-03 | `GET /v1/jobs/{job_id}/events` returns 200 with events, paged by `limit` (default 50, 1 to 500) and `offset` (>= 0), ordered by `start_frame`. 404 unknown job; 409 `JOB_NOT_DONE` if status is not `done`; 422 for bad paging or id. |
| REQ-API-04 | All errors use the single body `{"error": {"code": "...", "message": "..."}}`. |
| REQ-API-05 | OpenAPI docs are served at `/docs` on both services. |

### Detection

| ID | Requirement |
| --- | --- |
| REQ-DET-01 | Pipeline: decode, grayscale, blur, absolute difference from previous frame, threshold, dilate, find contours. A frame is a motion frame when any contour meets the minimum area. |
| REQ-DET-02 | Sensitivity presets (threshold, min area px): low 40 / 2000, medium 25 / 800, high 15 / 300. Tuned once against synthetic clips, then frozen and recorded here. Frozen after the slice 1 measurement: all 50 clip files match exactly at these values (`docs/ground-truth-tiers.md`). |
| REQ-DET-03 | Frame i is a motion frame when its difference from frame i-1 meets the minimum area. Frame 0 is never a motion frame. |
| REQ-DET-04 | One event is one continuous motion segment. `start_frame` and `end_frame` are 0-based inclusive: the first and last frame flagged. A box visible in frames a..b and moving every frame gives start a and end b+1; if b is the final frame, end is N-1. |
| REQ-DET-05 | Segments merge when `next.start - prev.end - 1 <= 4`. A one-frame segment is valid. |
| REQ-DET-06 | `bbox` (x, y, w, h) is the union of all contours of all motion frames in the (merged) segment. |
| REQ-DET-07 | `start_ms` and `end_ms` are frame timestamps, not durations: `floor(frame * 1000 / fps + 0.5)`, with `fps` as reported by OpenCV for the file and stored in `jobs.fps`. Never wall-clock time. |
| REQ-DET-08 | Determinism: same clip and sensitivity gives identical events across runs and across machines (OpenCV threads fixed to 1, base images pinned by digest, `opencv-python-headless` pinned to an exact version). |
| REQ-DET-09 | `event_type` is always `motion`. `event_id` is a UUID. |

### Error handling

Validation order on `POST /v1/jobs`: sensitivity (422), then streamed size check (413), then empty file (400), then media probe (400).

| ID | Condition | Expected result |
| --- | --- | --- |
| REQ-ERR-01 | Zero-byte file | 400 `EMPTY_FILE`; no job created |
| REQ-ERR-02 | Not a video, or corrupt header | 400 `INVALID_MEDIA`; no job created. Judged by content, not file name: the container is sniffed from its first bytes and the first frame must decode (OpenCV opens some corrupt files, so opening alone proves nothing). |
| REQ-ERR-03 | Container or codec unsupported | 400 `UNSUPPORTED_FORMAT`; no job created |
| REQ-ERR-04 | File larger than `MAX_UPLOAD_MB` (default 50, read as MiB: 1024 * 1024 bytes) | 413 `FILE_TOO_LARGE`; enforced while streaming, no job created. A file of exactly the limit is accepted by this check. A body far beyond the limit is cut off early. |
| REQ-ERR-05 | Invalid `sensitivity` or malformed job id | 422 |
| REQ-ERR-06 | Truncated video (valid header, broken tail) | Job `failed`, `DECODE_ERROR`; no events stored. Detected by comparing `CAP_PROP_FRAME_COUNT` with frames actually read. |
| REQ-ERR-07 | Event store unreachable | 3 retries (1 s, 2 s, 4 s, configurable), then job `failed`, `STORE_UNAVAILABLE` |
| REQ-ERR-08 | Service restarts with jobs in flight | On startup, jobs left in `queued` or `processing` become `failed`, `INTERRUPTED`; no events are stored for them. Acceptance: with `MAX_CONCURRENT_JOBS=1` and a `PER_FRAME_DELAY_MS`, submit 3 jobs (1 processing, 2 queued), restart, and all 3 end `failed`/`INTERRUPTED` with no events. |
| REQ-ERR-09 | Postgres down while a job runs | Status writes retry with backoff, then log `STATUS_WRITE_FAILED`. The job may remain `processing` until the next restart, when the startup sweep marks it `INTERRUPTED`. No periodic sweeper. |
| REQ-ERR-10 | Clip exceeds 1080p or 60 s | 400 `UNSUPPORTED_FORMAT` (proposal; see open questions). "1080p" means long side <= 1920 and short side <= 1080 (so portrait 1080x1920 is accepted); duration is `frame_count / fps` and exactly 60 s is accepted. |

### Event store

| ID | Requirement |
| --- | --- |
| REQ-STORE-01 | `POST /v1/events` batch-inserts events for a job: 201, 422 on invalid body (including `start_frame > end_frame`). |
| REQ-STORE-02 | Insert is idempotent on `event_id`: the analytics service generates the UUIDs and a retried batch never duplicates rows (`ON CONFLICT DO NOTHING`, still 201). |
| REQ-STORE-03 | `GET /v1/events?job_id=` returns events for a job (supports `limit`, `offset`); 422 on missing or malformed `job_id`. |
| REQ-STORE-04 | Events are written in one batch at job end in a single transaction. A failed job never leaves partial events. |
| REQ-STORE-05 | Each service writes only its own table, enforced by separate Postgres roles. |

### Operations and testability

| ID | Requirement |
| --- | --- |
| REQ-OPS-01 | `GET /health` on both services: 200 with liveness plus database reachability; 503 when the database is unreachable. |
| REQ-OPS-02 | All settings come from environment variables: `MAX_UPLOAD_MB`, `DATABASE_URL`, `STORE_URL`, `LOG_LEVEL`, retry values (`STORE_RETRIES`, `STORE_BACKOFF_BASE_S`), `PER_FRAME_DELAY_MS` (default 0), `MAX_CONCURRENT_JOBS` (default 4), `FAULTS`. |
| REQ-OPS-03 | Logs are JSON, one line per event, with `job_id` on every job-related line. |
| REQ-OPS-04 | `GET /metrics` (Prometheus text) on the analytics service: request count and latency histogram, jobs by status, frames processed. |
| REQ-OPS-05 | `docker compose up --wait` brings both services and Postgres healthy within 60 s. |
| REQ-OPS-06 | Inputs: MP4 (H.264) and AVI (MJPEG), up to 1080p, up to 60 s. |

### Upload and results pages

| ID | Requirement |
| --- | --- |
| REQ-UI-01 | `GET /ui/jobs/{job_id}` on the analytics service returns server-rendered HTML (200) showing the job's status, and for a `done` job a table of its events (frames, timestamps, bbox) or an explicit "no events" line. All dynamic text is HTML-escaped. |
| REQ-UI-02 | A `failed` job renders an error state that shows its `failure_code`, and no events table. A `queued` or `processing` job shows its progress and refreshes itself. |
| REQ-UI-03 | An unknown or malformed job id renders a not-found state with status 404 (HTML, not the JSON error body). |
| REQ-UI-04 | `GET /ui` returns an HTML upload form with a file input and a sensitivity choice (low, medium, high; default medium). Submitting it posts to `POST /v1/jobs`: on 202 the browser moves to `/ui/jobs/{job_id}`; on any error the page stays and shows the API's error `code` and `message`. The page does no validation of its own, so the server's answers are what the user sees. It also carries a short guide to the accepted input, the sensitivity choice and how to read the result. |
| REQ-UI-05 | While a job is `processing`, its page shows a progress bar and "N of M frames" (`frames_processed` of the container's frame count); while `queued` the bar is indeterminate. A done or failed job shows no bar. The public API response is unchanged. |

### Planted faults

| ID | Requirement |
| --- | --- |
| REQ-FLT-01 | `FAULTS` is a comma-separated env var read through one registry (`faults.py`). Unknown names fail startup loudly. |
| REQ-FLT-02 | With `FAULTS` empty the SUT behaves exactly as specified. Each flag plants one documented defect (for example off-by-one `end_frame`, dropped last event, wrong ms rounding, duplicate event on retry). |
| REQ-FLT-03 | The planted-fault catalogue (`docs/faults.md`) is written only after the suite is green with faults off. Tests are written from this spec, not from the catalogue. |

## Ground-Truth Data

- Clips are generated by `scripts/gen-clips.sh` in the pinned FFmpeg container. `tests/data/expected.json` is committed. The expected-values generator implements REQ-DET-04/05/07 independently of SUT code.
- Rules for generated clips: flat background; high-contrast box; box moves every frame while visible; box size and speed clear the minimum area for the sensitivity under test; clips start with an empty frame; main clips end with an empty frame.
- Tiers are decided by measurement, then capped by policy. In slice 1 every candidate clip (high-quality MJPEG AVI, lossless H.264 `-qp 0` in 4:4:4, lossy H.264 CRF 23) is generated, run through the detector in the `test-tools` container, and compared with `expected.json`. Results are recorded in `docs/ground-truth-tiers.md` (clip, codec, match status) and `tests/data/tiers.json`. Only lossless clips can be in the exact tier (zero-tolerance assertions); lossy clips keep the +/-2 frame tolerance even if they happen to match exactly, because another encoder build could change them. Frames are drawn in NumPy and FFmpeg only encodes them; the 4:4:4 lossless clips decode to the exact NumPy pixels whatever the FFmpeg version. Uncompressed AVI was dropped: it was about 190 MB and the lossless H.264 clips give the same pixels at about 4 KB each.
- Clip files and `manifest.json` (ffmpeg version string, file SHA-256 and decoded-frame SHA-256 per clip) are committed, so tests run on fixed files and FFmpeg drift cannot affect CI. The generator is a separate tool run deliberately (`scripts/gen-clips.sh`, which prints the ffmpeg version every run); the FFmpeg apt package is not version-pinned because Debian removes superseded versions. `scripts/verify-clips.sh` regenerates the lossless clips and compares decoded-frame hashes with the manifest; a difference is a warning, not a failure.
- Required clip set (minimum): single box; two segments with gap > 4 (two events); two segments with gap <= 4 (merged); one-frame segment; box present at frame 0; box visible to the final frame; stationary box; detected at high but not at low; odd resolution; odd frame rates (for example 29.97, 24, 60). Bad inputs: zero-byte, truncated, unsupported codec, not-a-video, oversized, over-limit resolution/duration.

## Code Style

Typed Python, ruff for lint and format (line length 100), no wall-clock time in detection. Snippet showing the pure detector contract and a traced test:

```python
# sut/analytics-service/app/detector.py
from dataclasses import dataclass
from collections.abc import Iterable
import numpy as np

@dataclass(frozen=True)
class Event:
    start_frame: int
    end_frame: int
    bbox: tuple[int, int, int, int]  # x, y, w, h

def detect(frames: Iterable[np.ndarray], *, threshold: int, min_area: int,
           merge_gap: int = 4) -> list[Event]:
    """Frame i is a motion frame when |gray(i) - gray(i-1)| has a contour >= min_area.
    Frame 0 is never a motion frame. Segments with gap <= merge_gap are merged."""
    ...
```

```python
# tests/unit/test_detector.py
import pytest
from app.detector import detect

@pytest.mark.req("REQ-DET-05")
def test_gap_of_four_frames_merges_into_one_event(synthetic_frames):
    # Box visible in frames 10..20 and 26..30. Flagged segments are 10..21 and 26..31,
    # so gap = 26 - 21 - 1 = 4, which merges.
    frames = synthetic_frames(visible=[(10, 20), (26, 30)])
    events = detect(frames, threshold=25, min_area=800)
    assert [(e.start_frame, e.end_frame) for e in events] == [(10, 31)]
```

Conventions: modules `snake_case`, test names describe behaviour, one requirement ID per assertion group, no sleeps (use `pytest-timeout` and polling helpers with an explicit deadline).

## Testing Strategy

| Level | Tool and location | What it proves | In CI |
| --- | --- | --- | --- |
| White-box | pytest, `tests/unit` on `detector.py` with NumPy frames | REQ-DET-01..09 logic, branch coverage | every push |
| Black-box API | pytest + httpx, `tests/api` | Normal, boundary and abnormal flows, concurrency (4 jobs), REQ-API and REQ-ERR | every push |
| SQL validation | pytest + psycopg (read-only role), `tests/sql` | API output = `events` rows = `expected.json`; job state; role isolation | every push |
| Fault injection | pytest + Docker CLI, `tests/fault` | Kill event store, kill Postgres, restart mid-job (uses `PER_FRAME_DELAY_MS`); clean failure or recovery; feeds the RCA | separate job on every push; quarantine marker if flaky |
| Performance | Locust, `tests/perf` | Latency and throughput; 4 concurrent jobs without errors; real-time on a 30 s 720p clip | manual or nightly, numbers published, never gated |
| UI | Playwright, `tests/ui` | `GET /ui/jobs/{id}` renders status and events; failed job renders an error state | after slice 7 |
| Found-vs-planted | CI matrix with `FAULTS` on | Suite catches each planted fault; score published | after slice 5 |

Coverage: report on `detector.py` with branch coverage. Target: 95% line and branch (proposal). Coverage of the rest of the SUT is reported, not gated.

Report: pytest-html as a CI artifact and published to GitHub Pages. Allure only if time allows.

## Boundaries

Always:
- Write the failing test (or the ground-truth clip) before the implementation of a slice.
- Run `ruff check .` and the fast suite before committing.
- Tag every test with its `REQ-` ID; update this spec first if a requirement changes.
- Keep detection pure; keep each service writing only its own table.
- Use frame index and fps for time, never wall-clock time.
- Windows safety for scripts: add a `.gitattributes` rule `*.sh text eol=lf`; set the executable bit with `git update-index --chmod=+x scripts/*.sh`; if a Docker volume mount misbehaves in Git Bash, set `MSYS_NO_PATHCONV=1` in the script.

Ask first:
- `git init`, creating the GitHub repository, the first push, and enabling GitHub Pages.
- Adding any dependency beyond the stack listed here.
- Changing the database schema, roles, or ports.
- Changing CI workflows or the frozen sensitivity values.
- Deviating from the brief's API contract.

Never:
- Commit secrets, `.env` files with real values, or generated reports.
- Remove or loosen a failing test without approval.
- Read or edit `docs/faults.md` while writing the tests it is meant to be checked against.
- Gate CI on performance numbers.
- Use `time.sleep` as a synchronisation mechanism in tests.

## Slices and Success Criteria

Each slice ends with green CI and updated report.

0. Compose with both `/health` endpoints, scripts, `.gitattributes`, GitHub Actions, one smoke test, one container-kill probe (run 10 times on CI to confirm reliability).
1. Clip generator, `expected.json`, pure detector, unit tests, coverage. Confirm tiers and the sensitivity values.
2. Happy-path API, event store, black-box tests, SQL three-way validation.
3. Full error table, boundary values, concurrency.
4. Fault injection and the RCA.
5. `FAULTS` flags and the found-vs-planted score.
6. `/metrics` and the Locust run with published numbers.
7. Results page and Playwright tests.
8. Stretch: one or two schema checks on the analytics-to-event-store seam.

Done means all of these pass:
- [ ] `docker compose up --wait` brings both services and Postgres healthy within 60 s (REQ-OPS-05).
- [ ] A valid clip returns 202, the job reaches `done`, and its events match `expected.json` exactly on exact-tier clips and within 2 frames on the lossy tier.
- [ ] Every row of the error table (REQ-ERR-01..10) returns the specified status and code.
- [ ] Stopping the event store mid-job ends the job as `failed`, not hung; killing Postgres is handled per REQ-ERR-09.
- [ ] `/docs` is served on both services and the README covers run, config and API.
- [ ] `detector.py` branch coverage meets the target and the report is published.
- [ ] With `FAULTS` empty, CI is green. With each planted fault on, at least one test fails, and the score is published.
- [ ] The RCA exists in `docs/rca/` and states, for each finding, whether the SUT behaved as specified or differed from the spec.
- [ ] README has the CI badge and a Pages link to the report within two clicks.

## Decisions in this spec (all nine approved)

1. Validation order for `POST /v1/jobs`: sensitivity (422), streamed size (413), empty (400), probe (400).
2. `MAX_CONCURRENT_JOBS` default 4; extra jobs stay `queued` until a slot frees.
3. Event ids generated by the analytics service; event store inserts are idempotent (REQ-STORE-02).
4. Event store `GET /v1/events` also supports `limit` and `offset`; analytics paging defaults to 50 (max 500).
5. Clips beyond 1080p or 60 s return 400 `UNSUPPORTED_FORMAT` (REQ-ERR-10); the brief only lists these as inputs.
6. One Postgres, one database, schemas `analytics` and `store`, with a separate role per schema and a read-only test role.
7. `GET /metrics` is added now (REQ-OPS-04); it is not in the brief.
8. 95% line and branch coverage target on `detector.py`.
9. Planted-fault catalogue is written after the suite is green (REQ-FLT-03).

## Open Questions

Open:
- Which ground-truth clips are truly exact? Measured in slice 1 (answered: only the lossless ones; see `docs/ground-truth-tiers.md`).
- Resolved: a job still `queued` at restart is failed as `INTERRUPTED` by the startup sweep (decision from the user; REQ-ERR-08). Still open: upload temp files of interrupted and queued jobs survive a restart.
- REQ-ERR-09 status-write retry: the SUT does not retry status writes or log `STATUS_WRITE_FAILED`; the first failed write ends the job thread (RCA-001 finding 3, strict xfail in `tests/fault/test_kill_postgres.py`). Implement the retry, or change the requirement?
- Are the frozen sensitivity values acceptable after tuning (recorded under REQ-DET-02)?

Resolved:
- The target job description names Selenium; Playwright is accepted and the README mentions it.
- psycopg 3.
- FFmpeg comes from `apt-get install ffmpeg` in the `test-tools` image on `python:3.13-slim` pinned by digest.
