# Task List: Video Motion Analytics SUT and Test Portfolio

Plan: `tasks/plan.md`. Spec: `docs/spec/SPEC.md`. Write the test (or the ground-truth clip) before the implementation in every task. Tag every test with `@pytest.mark.req("REQ-...")`. Scope: XS 1 file, S 1-2, M 3-5.

---

## Slice 0: Foundation

- [ ] **0.1 Repo hygiene files** (scope S)
  - Description: Add `.gitattributes`, `.gitignore`, ruff config and a README stub. `git init` is performed only after you approve it (spec: ask first).
  - Acceptance: `*.sh text eol=lf` rule exists; `reports/`, venvs, `__pycache__`, `.env` are ignored; ruff config sets line length 100; README stub names the project.
  - Verify: `git check-attr eol scripts/up.sh` prints `eol: lf` (after 0.5); `ruff check .` passes on an empty tree.
  - Deps: none. Files: `.gitattributes`, `.gitignore`, `pyproject.toml`, `README.md`.

- [x] **0.2 Postgres schema and compose skeleton** (scope M)
  - Description: `db/init.sql` creates schemas `analytics` and `store`, tables `jobs` and `events` (index on `events.job_id`), roles `analytics_rw`, `store_rw`, and read-only `test_ro`. Compose defines Postgres 16 pinned by digest with a healthcheck and the exposed port.
  - Acceptance: each service role can write only its own table; `test_ro` can read both and write neither; Postgres reports healthy.
  - Verify: `docker compose -f sut/docker-compose.yml up -d --wait postgres`, then `psql` checks of role privileges (insert as wrong role fails).
  - Deps: 0.1. Files: `sut/db/init.sql`, `sut/docker-compose.yml`.

- [x] **0.3 Event store skeleton** (scope M)
  - Description: FastAPI app with settings from env, JSON logging and `GET /health` (200 with DB reachability, 503 otherwise). Dockerfile on a digest-pinned `python:3.13-slim`; pinned `requirements.txt` (psycopg 3).
  - Acceptance: service joins compose and becomes healthy; `/docs` is served; log lines are JSON.
  - Verify: `bash`/`curl localhost:8001/health` returns 200; stop Postgres and it returns 503; `ruff check .`.
  - Deps: 0.2. Files: `sut/event-store/app/main.py`, `app/settings.py`, `app/logging.py`, `Dockerfile`, `requirements.txt`.

- [x] **0.4 Analytics service skeleton (opencv pin)** (scope M)
  - Description: Same skeleton for the analytics service on port 8000. Resolve and pin exact `opencv-python-headless` and `numpy` versions that have wheels for Python 3.13 (`pip index versions`, then install in a 3.13 container), and record the choice in the requirements file header.
  - Acceptance: healthy in compose; `/docs` served; `cv2.__version__` in the container equals the pin; `cv2.setNumThreads(1)` is applied at startup.
  - Verify: `docker compose exec analytics python -c "import cv2; print(cv2.__version__)"` equals the pin; `curl localhost:8000/health` is 200.
  - Deps: 0.2. Files: `sut/analytics-service/app/main.py`, `app/settings.py`, `app/logging.py`, `Dockerfile`, `requirements.txt`.

- [x] **0.5 Run scripts and Makefile** (scope M)
  - Description: `up.sh`, `down.sh`, `logs.sh`, `healthcheck.sh` and a Makefile that only calls them. Executable bit set in git; `MSYS_NO_PATHCONV=1` where Docker mounts need it.
  - Acceptance: `bash scripts/up.sh` brings all three containers healthy in under 60 s (REQ-OPS-05); `healthcheck.sh` exits non-zero if anything is unhealthy; `make up` calls the same scripts.
  - Verify: `bash scripts/up.sh && bash scripts/healthcheck.sh`; `git ls-files -s scripts/*.sh` shows mode 100755 (after `git update-index --chmod=+x scripts/*.sh`).
  - Deps: 0.3, 0.4. Files: `scripts/up.sh`, `scripts/down.sh`, `scripts/logs.sh`, `scripts/healthcheck.sh`, `sut/Makefile`.

- [x] **0.6 Test infrastructure** (scope M; host venv and CI use Python 3.13, same as the SUT)
  - Done notes: added `tests/unit/test_opencv_pins_match.py` and a `unit` mode in `test.sh` (no stack needed); `conftest.py` also enforces that every test has a valid `REQ-` ID from the spec and adds a Requirement column to the HTML report. Task 1.1 must add `tests/tools/requirements.txt` to `PIN_FILES` in the pin test.
  - Description: `tests/requirements.txt` (pytest, pytest-cov, pytest-html, pytest-timeout, httpx, psycopg, locust, pytest-playwright, ruff; opencv and numpy pinned equal to the SUT), `scripts/setup.sh`, `scripts/test.sh [fast|fault|all]`, `pytest.ini` with markers (`req`, `fault`, `slow`, `perf`, `clips`) and a `conftest.py` with base URL fixtures and a deadline-based polling helper.
  - Acceptance: `setup.sh` builds a venv; `test.sh fast` runs and writes `reports/report.html`; unit test `test_opencv_pins_match` fails if SUT and test-tools pins differ.
  - Verify: `bash scripts/setup.sh && bash scripts/test.sh fast`; the pin test passes.
  - Deps: 0.4, 0.5. Files: `tests/requirements.txt`, `scripts/setup.sh`, `scripts/test.sh`, `pytest.ini`, `tests/conftest.py`.

- [x] **0.7 Smoke test and container-kill probe** (scope S)
  - Done notes: also added `tests/helpers.py` (`wait_until`, `compose`); `wait_until` moved there from `conftest.py`. Test URLs default to `127.0.0.1`, not `localhost` (about 2 s saved per new connection on Windows). Probe passed 5 of 5 locally (about 6 s each).
  - Description: Smoke test hits both `/health` endpoints. Probe test stops and restarts the event-store container with the Docker CLI and asserts the service is unreachable then healthy again.
  - Acceptance: both tests pass locally; probe is marked `fault`; each carries REQ-OPS-01 or REQ-OPS-05.
  - Verify: `pytest tests/api/test_smoke.py` and `pytest tests/fault/test_probe.py -m fault`.
  - Deps: 0.6. Files: `tests/api/test_smoke.py`, `tests/fault/test_probe.py`.

- [x] **0.8 CI v1 and 10x reliability run** (scope S, needs your approval to push)
  - Done notes: public repo https://github.com/fredchan23/vma-service created and pushed (commits use the GitHub noreply address). Push runs green (lint 7 s, fast 58 s, fault 58 s). Reliability run (workflow_dispatch, `reliability=true`): probe passed on 10 of 10 fresh runners, 2.4 to 3.0 s each. Cold `up.sh` on CI took 32 to 34 s. Actions bumped to checkout/setup-python/upload-artifact v7 to clear the Node 20 deprecation warning.
  - Description: `ci.yml` with jobs `lint`, `fast` (compose up --wait, smoke) and `fault` (probe). Create the public GitHub repository, push, and run the probe 10 times via a manual repeat to measure reliability.
  - Acceptance: CI green on push; 10 of 10 probe runs pass (otherwise root-cause before continuing); HTML report uploaded as an artifact.
  - Verify: Actions tab shows green; artifact downloads and opens.
  - Deps: 0.7. Files: `.github/workflows/ci.yml`.

### Checkpoint 0 (after 0.1 to 0.8)
- [x] `docker compose up --wait` is healthy in under 60 s locally and in CI (7 s warm locally, 32 to 34 s cold on CI)
- [x] Smoke test and kill probe are green on CI, 10 of 10 repeats
- [x] `ruff check .` clean; scripts run in Git Bash and CI
- [ ] Review with you before Slice 1

---

## Slice 1: Oracle and detector

- [x] **1.1 `test-tools` image and `gen-clips.sh`** (scope S)
  - Done notes: image builds locally in about 1 min (ffmpeg 7.1.5 from Debian apt, opencv 4.14.0, same as SUT). `gen-clips.sh --versions` prints both; without it the script runs `tests/data/generate_clips.py` (arrives in 1.3). Added `PyYAML` to the tools requirements for `clips.yaml`, and `tests/tools/requirements.txt` to `PIN_FILES` in the pin test (4 unit tests pass, ruff clean). CI build of the image is not wired yet; add it when 1.3 needs it.
  - Description: `tests/tools/Dockerfile` on `python:3.13-slim` pinned by digest, `apt-get install ffmpeg`, pinned `opencv-python-headless` and `numpy`. `gen-clips.sh` builds the image and runs generation with the repo mounted (`MSYS_NO_PATHCONV=1`).
  - Acceptance: image builds on Windows and in CI; `ffmpeg -version` and `cv2.__version__` print; the build records the `ffmpeg -version` line for the manifest.
  - Verify: `docker run --rm test-tools ffmpeg -version`; `docker run --rm test-tools python -c "import cv2; print(cv2.__version__)"` equals the SUT pin.
  - Deps: 0.4. Files: `tests/tools/Dockerfile`, `tests/tools/requirements.txt`, `scripts/gen-clips.sh`.

- [x] **1.2 Clip definitions and independent oracle** (scope M)
  - Done notes: 13 clips in `clips.yaml` (gap 4 and gap 5 are separate clips; `one_frame_visible` and `stationary_box` cover one-frame segments). The oracle predicts frames and ms only, not bbox pixels (blur and dilation make those approximate); ms uses exact fractions, so 29.97 fps is `"30000/1001"`. A clip's `detectable` list says at which sensitivities it must be detected; 1.3 must verify it against min area. Added PyYAML to `tests/requirements.txt`. 22 oracle tests pass (26 unit tests total), ruff clean.
  - Description: `clips.yaml` defines each clip (id, resolution, fps, frame count, visible segments, box size and speed). `expected.py` computes expected events from these definitions using REQ-DET-04/05/07, independently of SUT code. The oracle has its own unit tests.
  - Acceptance: oracle tests cover b+1 end rule, end-of-clip rule, merge at gap 4 vs 5, one-frame segment, box at frame 0, ms half-up rounding at odd fps.
  - Verify: `pytest tests/unit/test_expected_oracle.py` passes.
  - Deps: 0.6. Files: `tests/data/clips.yaml`, `tests/data/expected.py`, `tests/unit/test_expected_oracle.py`.

- [x] **1.3 Candidate clip matrix and `expected.json`** (scope M)
  - Done notes: 13 clips x 4 codecs = 52 entries (the odd-resolution clip has no H.264 variants: yuv420p needs even dimensions). All decode with the right frame count; `gen-clips.sh` then `--check` both pass (about 20 s each). Output is bit-reproducible (single thread, bitexact flags). Uncompressed AVI is gitignored (about 190 MB); the rest is about 1 MB. Default box is now a tall bar (60x200, speed 13) so the per-frame changed strip (2600 px) clears even the low preset (2000); the high-only clip is 12x30. Geometry rules are checked analytically (`geometry_problems`, with 4 px dilation allowance), not yet against the real detector; tier measurement in 1.7 will confirm. Added `tests/unit/test_clip_data.py` (68 unit tests total pass).
  - Description: Generator (inside `test-tools`) renders every clip in each candidate codec: high-quality MJPEG AVI, uncompressed AVI, lossless H.264 (`-qp 0`), lossy H.264 (CRF 23). Required clips: single box; gap greater than 4; gap of 4 or less; one-frame segment; box at frame 0; box to the final frame; stationary box; detected at high but not at low; odd resolution; odd frame rates (29.97, 24, 60). Writes `expected.json` and a manifest (ffmpeg version, SHA-256).
  - Acceptance: every clip decodes in the container; `expected.json` agrees with the oracle; box size and speed clear min area for the intended sensitivity.
  - Verify: `bash scripts/gen-clips.sh` is repeatable; `gen-clips.sh --check` passes on a second run.
  - Deps: 1.1, 1.2. Files: `tests/data/generate_clips.py`, `tests/data/expected.json`, `tests/data/manifest.json`, `scripts/gen-clips.sh` (update).

- [x] **1.4 Detector core (motion frames)** (scope S)
  - Done notes: `motion_frames()` yields a `FrameMotion(index, boxes)` per frame (boxes feed the union bbox in 1.5). Fixed internals: blur 5x5, dilate 3x3 x 2, external contours, and `cv2.contourArea` against min area (a filled w x h rectangle has area (w-1)(h-1)); a difference equal to the threshold is not motion. These choices are not pinned by the spec, so 1.7 may revisit them. Contour areas are never summed. 22 tests, detector at 100% line and branch coverage. `numpy.random` is blocked by this host's application-control policy, so test noise is built from integer arithmetic.
  - Description: Pure `detector.py` function that turns frames into motion flags: grayscale, blur, absolute difference, threshold, dilate, contours, min area; sensitivity presets in `presets.py`. Frame 0 is never motion.
  - Acceptance: REQ-DET-01/02/03 unit tests on NumPy frames pass, including threshold and min-area boundaries.
  - Verify: `pytest tests/unit/test_detector_core.py`.
  - Deps: 0.6. Files: `sut/analytics-service/app/detector.py`, `app/presets.py`, `tests/unit/test_detector_core.py`.

- [x] **1.5 Detector segments, merge, bbox, timestamps** (scope S)
  - Done notes: added `Event`, `build_events`, `detect`, `union_bbox` and `frame_to_ms` to `detector.py` (100% line and branch coverage; 160 unit tests pass). `detect()` on every rendered clip at all three sensitivities matches the oracle, so frames and ms agree for all 39 cases. Two findings. (1) Tie rounding: at 24000/1001 fps frame 12 is exactly 500.5 ms, but the double OpenCV reports gives 500.49999999999994, so REQ-DET-07 as written yields 500, not 501. The oracle now uses the float too and a test documents it; worth an entry in the spec's open questions. (2) The high-only clip was wrong: its box moved exactly its own width, so old and new positions merged into one blob over the medium min area. It is now speed 24 over 12 frames; `geometry_problems` also checks for touching blobs. Clips and `expected.json` regenerated (only that clip changed); `--check` passes.
  - Description: Build segments from motion flags, merge when `next.start - prev.end - 1 <= 4`, compute union bbox (REQ-DET-06) and `start_ms`/`end_ms` with `floor(frame * 1000 / fps + 0.5)`.
  - Acceptance: REQ-DET-04..07 unit tests pass; one-frame segment valid; frame timestamps not durations.
  - Verify: `pytest tests/unit/test_detector_segments.py --cov=sut/analytics-service/app/detector --cov-branch`.
  - Deps: 1.4, 1.2. Files: `app/detector.py`, `tests/unit/test_detector_segments.py`.

- [x] **1.6 Video reader** (scope S)
  - Done notes: `VideoReader` (context manager) exposes `fps`, `width`, `height`, `frame_count` (header claim) and `frames_read` (actually decoded); the truncation decision (REQ-ERR-06) stays with the caller. Raises `VideoOpenError` for a missing, empty or non-video file, or fps/size of 0. 108 tests (all 48 non-raw clip files in the matrix, plus error cases) pass with none skipped on this machine; raw AVI tests skip where the files are not generated (they are gitignored). A mid-file-truncated MJPEG AVI opens, reports 60 frames and then yields fewer, so the frames_read check works for REQ-ERR-06; a truncated MP4 (moov atom at the end) has not been tried yet and belongs to the Slice 2 bad-input clips.
  - Description: Thin `video.py` that opens a file with OpenCV, exposes `fps`, `width`, `height`, expected frame count, and yields frames; sets `cv2.setNumThreads(1)`. No detection logic.
  - Acceptance: reads each supported clip; reports fps as OpenCV does; yields exactly the frames present.
  - Verify: `pytest tests/unit/test_video_reader.py -m clips`.
  - Deps: 1.3. Files: `sut/analytics-service/app/video.py`, `tests/unit/test_video_reader.py`.

- [x] **1.7 Measurement harness and ground-truth tiers** (scope M)
  - Revision after review (your clip policy): committed clips plus manifest are the test input and CI no longer regenerates them (a regenerate-and-diff job would have failed on any ffmpeg security update). Only lossless clips can be exact; lossy keep +/-2 even when measured exact. The old "lossless" clip was 4:2:0 and differed from the drawn frames by up to 5 levels, so `h264-lossless` is now 4:4:4 at qp 0, which decodes to exactly the NumPy pixels (also works for the odd-resolution clip, which now has a lossless variant). Uncompressed AVI dropped (190 MB, no longer needed). Manifest gained `lossless` and `frames_sha256`. New `scripts/verify-clips.sh` regenerates the lossless clips and warns, never fails, on drift (also emits a GitHub warning annotation). Tests assert lossless clips equal the drawn frames exactly and lossy files match their manifest SHA-256; a missing committed clip now fails instead of skipping. Result: 39 clip files (13 lossless exact, 25 lossy tolerant, 1 skipped for odd size), about 1 MB; 400 unit tests pass on the host, clips tests pass in the container. CI job `ground-truth` now runs `measure-clips.sh --check` then the warn-only drift check; unproven until pushed. Earlier notes below that mention raw AVI, `gen-clips.sh --check` or all-exact results describe the first iteration.
  - Done notes: measured 50 clip files x 3 sensitivities with the real reader and detector inside `test-tools`: all 50 are exact, including lossy H.264 CRF 23 (flat synthetic clips survive compression), so no tolerant tier exists yet and the 2-frame path is exercised only by the code, not by data. Presets frozen as in the spec and noted under REQ-DET-02. `measure-clips.sh --check` passes; `pytest -m clips` passes on the host (261) and in the container (261). New CI job `ground-truth` regenerates clips, runs `git diff --exit-code -- tests/data`, then `measure-clips.sh --check`; it is unproven until pushed. Windows host decoding matches the container, so there is no host-versus-container codec drift to worry about with this clip set.
  - Description: `measure_clips.py` runs reader plus detector for every clip and sensitivity inside `test-tools`, compares with `expected.json`, and writes a table of clip, codec, match status and max frame delta to `docs/ground-truth-tiers.md` and machine-readable `tests/data/tiers.json`. Tests read `tiers.json`: zero tolerance for exact clips, +/-2 for the rest. `--check` fails if results change.
  - Acceptance: table committed; exact clips asserted at 0 tolerance; every other clip at 2; frozen sensitivity values recorded under REQ-DET-02; CI runs `measure-clips.sh --check`.
  - Verify: `bash scripts/measure-clips.sh` then `bash scripts/measure-clips.sh --check`; `pytest tests/unit -m clips` passes on host and in container.
  - Deps: 1.3, 1.5, 1.6. Files: `tests/tools/measure_clips.py`, `scripts/measure-clips.sh`, `tests/data/tiers.json`, `docs/ground-truth-tiers.md`, `tests/unit/test_ground_truth.py`.

### Checkpoint 1 (after 1.1 to 1.7)
- [ ] Tier table recorded; assertion tolerances follow it
- [ ] Detector branch coverage meets the 95% target
- [ ] Same clips and results on Windows and CI (`--check` green)
- [ ] Review with you before Slice 2

---

## Slice 2: Happy path

- [x] **2.1 Event store endpoints** (scope M)
  - Done notes: models use `extra=forbid` and strict integers (a float or string frame is a 422); an empty `events` list is a 422 (spec is silent; the runner never posts an empty batch). Responses carry `total`, `limit`, `offset` as well as `events`. 422 and 404/405 use the single error body on this service too. Tests: 38 API tests plus 10 role-privilege tests in `tests/sql/test_role_privileges.py` (REQ-STORE-05). Mutation check: removing `ON CONFLICT DO NOTHING` makes exactly the three idempotency tests fail.
  - Description: `POST /v1/events` (batch, one transaction, idempotent on `event_id` with `ON CONFLICT DO NOTHING`, 422 on invalid body including `start_frame > end_frame`) and `GET /v1/events?job_id=` with `limit`/`offset`, 422 on missing or malformed id. Tests first, directly against port 8001.
  - Acceptance: REQ-STORE-01..05 pass, including a repeated batch leaving the row count unchanged.
  - Verify: `pytest tests/api/test_event_store.py`.
  - Deps: 0.6. Files: `sut/event-store/app/routes.py`, `app/models.py`, `app/repo.py`, `tests/api/test_event_store.py`.

- [x] **2.2 Job upload and status** (scope M)
  - Done notes: needed new pins `python-multipart` and `httpx` (resolved in the pinned base image). Found by the tests: `extra={"filename": ...}` crashes logging because `filename` is a reserved LogRecord attribute (renamed `upload_name`). Spec decision: `sensitivity=""` is a 422, not the default, because FastAPI silently treats an empty form value as absent; the route reads the raw form value to catch it. Uppercase UUIDs are accepted for GET. Upload is streamed to `/tmp/vma-uploads/<job_id><ext>` in 1 MB chunks; size limit and media validation belong to Slice 3.
  - Description: `POST /v1/jobs` streams the upload to a temp file, validates `sensitivity` (422), creates a `queued` job and returns 202; `GET /v1/jobs/{id}` returns 200/404/422. Jobs repository writes only the `jobs` table.
  - Acceptance: REQ-API-01, 02, 04 and REQ-ERR-05 pass; error body uses the single error format.
  - Verify: `pytest tests/api/test_jobs.py`.
  - Deps: 0.4. Files: `sut/analytics-service/app/routes.py`, `app/jobs_repo.py`, `app/errors.py`, `app/models.py`, `tests/api/test_jobs.py`.

- [x] **2.3 Job runner** (scope M)
  - Done notes: `ThreadPoolExecutor(MAX_CONCURRENT_JOBS)`, so extra jobs wait `queued`; compose passes `PER_FRAME_DELAY_MS` and `MAX_CONCURRENT_JOBS` through (defaults 0 and 4), but no test exercises them yet (Slice 3 concurrency tests). Progress is written every frame when there is a delay, otherwise every 25 frames. The temp upload is deleted when the job ends. Truncated clips fail with `DECODE_ERROR` and post nothing. Store retries are not implemented: one failed post ends the job `STORE_UNAVAILABLE`; REQ-ERR-07 retries come test-first in Slice 3. Analytics now waits for the event store at startup.
  - Description: Background task runs reader plus detector, honours `PER_FRAME_DELAY_MS`, updates `frames_processed`, limits concurrency with `MAX_CONCURRENT_JOBS` (default 4, extras stay `queued`), generates `event_id`s, posts one batch to the event store, marks `done`.
  - Acceptance: a valid clip ends `done`; `fps`, `width`, `height` stored; no events if the job fails; log lines carry `job_id`.
  - Verify: `pytest tests/api/test_runner.py` using exact-tier clips.
  - Deps: 1.7, 2.1, 2.2. Files: `app/runner.py`, `app/store_client.py`, `app/jobs_repo.py` (update), `tests/api/test_runner.py`.

- [x] **2.4 Events via analytics service** (scope S)
  - Done notes: tests seed `done`/`queued`/`processing`/`failed` job rows directly as `analytics_rw` and events through the store, so the 409 and paging cases need no timing. If the event store is down the endpoint answers 503 `STORE_UNAVAILABLE`; that path is implemented but untested until the Slice 3 fault tests.
  - Description: `GET /v1/jobs/{id}/events` with paging (`limit` 1 to 500, default 50; `offset` at least 0), ordered by `start_frame`; 404 unknown; 409 `JOB_NOT_DONE`; 422 bad params. OpenAPI served on both services.
  - Acceptance: REQ-API-03 and REQ-API-05 pass.
  - Verify: `pytest tests/api/test_job_events.py`.
  - Deps: 2.3. Files: `app/routes.py` (update), `tests/api/test_job_events.py`.

- [x] **2.5 Black-box happy-path tests and SQL validation** (scope M)
  - Done notes: 38 clip files x sensitivities (medium and high for all, low as well for the 13 lossless) = 89 jobs; a session-scoped `run_clip` fixture runs each once and shares the result between `tests/api/test_happy_path.py` and `tests/sql/test_three_way.py`. Lossless clips assert frames and ms exactly, lossy within 2 frames. Everything passed on the first full run, including all 26 lossy-clip cases. Whole fast suite: 865 tests in about 45 s; fault probe still green.
  - Description: Upload each exact-tier clip, wait for `done`, and assert API output equals `expected.json`; SQL tests connect as `test_ro` and assert API output, `events` rows and `expected.json` agree, and that job metadata matches the clip.
  - Acceptance: three-way equality for all clips and both sensitivities used; lossy clips within 2 frames per `tiers.json`.
  - Verify: `pytest tests/api/test_happy_path.py tests/sql -m "not fault"`.
  - Deps: 2.4. Files: `tests/api/test_happy_path.py`, `tests/sql/test_three_way.py`, `tests/conftest.py` (update).

- [x] **2.6 Report publishing to GitHub Pages** (scope S, needs your approval to enable Pages)
  - Done notes: Pages enabled in workflow mode with your approval. New `pages` job (push to main only, runs even if tests failed, so a red report is not hidden) downloads the fast and fault artifacts and deploys them with a landing page (`docs/pages-index.html`, filled with commit, date and run link). `test.sh fast` now writes branch coverage for the detector, presets and video reader to `reports/coverage` (98% total; API and SQL tests drive containers so they add none). README has the CI badge and a link to the report.
  - Description: CI uploads `reports/` and deploys the pytest-html report and coverage to GitHub Pages.
  - Acceptance: report URL reachable in two clicks from the README stub; badge shows build status.
  - Verify: open the Pages URL after a push to main.
  - Deps: 2.5. Files: `.github/workflows/ci.yml` (update), `README.md` (update).

### Checkpoint 2 (after 2.1 to 2.6)
- [ ] Valid clip returns 202, reaches `done`, and events match exactly (or within tolerance for lossy clips)
- [ ] SQL three-way validation green; report published
- [ ] Review with you before Slice 3

---

## Slice 3: Error table and boundaries

- [x] **3.1 Bad-input clip generator** (scope S)
  - Done notes: 20 committed files in `tests/data/bad/` (about 400 KB), each with a documented kind and measured properties in `manifest.json` under `bad_inputs`; generation fails if OpenCV's measurement contradicts the kind. `gen-clips.sh` now rebuilds them too (the old clips are byte-identical). Findings that shape 3.2: OpenCV still opens an AVI whose RIFF header is zeroed (frame count reads as -192153584101141) and an MP4 whose moov box is zeroed (claims 60 frames, decodes none), so the upload probe must sniff the container from magic bytes and decode the first frame, not just call isOpened. Container plus OpenCV fourcc separate the cases cleanly: supported is (mp4, h264) and (avi, MJPG). Deviation: the oversized file is not committed (it would bloat the repo); tests build it in memory. Limits modelled as long side <= 1920 and short side <= 1080 (so portrait 1080x1920 is accepted) and duration <= 60 s by frame_count / fps; boundary files sit exactly on each. Tests: `tests/unit/test_bad_inputs.py` (73 tests), host and container measurements agree.
  - Description: In `test-tools`, generate zero-byte, not-a-video text, corrupt-header, truncated MP4 and AVI (valid header, broken tail), unsupported codec/container, oversized (above `MAX_UPLOAD_MB`), over 1080p, and over 60 s files.
  - Acceptance: each file exists with documented properties; truncated files open with a valid header but short frame count.
  - Verify: `bash scripts/gen-clips.sh` regenerates them; `--check` passes.
  - Deps: 1.3. Files: `tests/data/generate_bad_inputs.py`, `tests/data/manifest.json` (update), `scripts/gen-clips.sh` (update).

- [x] **3.2 Upload validation (REQ-ERR-01 to 05, 10)** (scope M)
  - Done notes: Probe in `video.py` (`probe_media`): container sniffed from magic bytes, then OpenCV open, then codec check against {(mp4, h264), (avi, MJPG)}, then first frame must decode, then 1080p and 60 s limits; truncated files deliberately pass (they fail later as jobs, 3.3). Size is enforced twice: `UploadLimitMiddleware` stops reading a body beyond limit plus 1 MiB of framing (or answers from Content-Length alone), and the route counts the file's own bytes for the exact limit. A client still sending when the server closes may see a connection reset before it can read the 413 (it does on Windows), so that test accepts either outcome and checks no job and a healthy service. Decisions recorded in the spec: MAX_UPLOAD_MB is MiB, exactly the limit is accepted, content not file name decides the format, "1080p" is long side 1920 / short side 1080. Known caveat: a body beyond limit plus 1 MiB gets 413 even if its sensitivity is also invalid, because the middleware answers before the form is parsed; the 422 check comes first only below that size. 36 API tests plus 36 probe unit tests (video.py 97% covered); whole fast suite 1034 passed.
  - Description: Streamed size check (413 `FILE_TOO_LARGE`, no buffering of the full body), then empty (400 `EMPTY_FILE`), then probe (400 `INVALID_MEDIA`, 400 `UNSUPPORTED_FORMAT`, over-limit 400 `UNSUPPORTED_FORMAT`). No job row on any of these.
  - Acceptance: every row returns the specified status and code; jobs table row count unchanged (checked with SQL).
  - Verify: `pytest tests/api/test_upload_errors.py`.
  - Deps: 3.1, 2.2. Files: `app/routes.py`, `app/video.py`, `app/errors.py`, `tests/api/test_upload_errors.py`.

- [x] **3.3 Truncated video (REQ-ERR-06)** (scope S)
  - Done notes: The check (`frames_read < frame_count` raises `DECODE_ERROR` before anything is posted) already existed from 2.3, so these tests started green; a mutation check (check disabled) makes 9 tests fail and 4 error. The committed truncated AVI still contains motion before the cut (the detector finds an event in its readable frames), so a runner that leaked partial events would be caught; the truncated MP4 is cut after two frames and cannot show that. Also cuts of a clip at 30/50/70/90 percent. SQL invariant: no failed job created by the service has event rows. Test-fixture bug found and fixed on the way: rows seeded directly by the events tests (filename seed.avi) had status failed with no failure code, which the new global invariants flagged; seeds now carry a code and the invariants skip them. Note the DB does not enforce that failure_code is set exactly when status is failed (no CHECK constraint); that is an app-level rule only.
  - Description: Compare `CAP_PROP_FRAME_COUNT` with frames actually read; mismatch fails the job with `DECODE_ERROR` and stores no events.
  - Acceptance: truncated MP4 and AVI end `failed` with `DECODE_ERROR`; zero event rows.
  - Verify: `pytest tests/api/test_truncated.py tests/sql/test_no_partial_events.py`.
  - Deps: 3.1, 2.3. Files: `app/runner.py`, `tests/api/test_truncated.py`, `tests/sql/test_no_partial_events.py`.

- [x] **3.4 Event store retries (REQ-ERR-07)** (scope S)
  - Done notes: `store_client.post_events` retries on connection errors, timeouts and 5xx with delays base, 2 x base, 4 x base (defaults 3 retries from `STORE_RETRIES`, base 1 s from `STORE_BACKOFF_BASE_S`, so 1, 2, 4 s and 4 attempts); `send` and `sleep` are injectable so 26 unit tests check the exact schedule instantly. Two decisions not in the spec: a 4xx from the store is not retried and fails the job as `STORE_REJECTED` (a contract bug, not an outage), and every retry resends the same event ids (idempotent by REQ-STORE-02). Every failed attempt is logged with the job id. Three fault-marked API tests stop the real event store and recreate analytics with a tiny backoff: retries exhausted ends `failed`/`STORE_UNAVAILABLE` with no events; the service recovers afterwards; and when the store comes back mid-retry the job ends `done` with the events stored exactly once. They take about 70 s (container recreates) so they run in the fault job, not the fast suite. Fast suite: 1076 passed.
  - Description: Store client retries 3 times with 1 s, 2 s, 4 s (configurable through `STORE_RETRIES`, `STORE_BACKOFF_BASE_S`), then job `failed`, `STORE_UNAVAILABLE`.
  - Acceptance: unit test checks the schedule is 1, 2, 4 by default; API test with a tiny backoff ends `failed` with the right code.
  - Verify: `pytest tests/unit/test_store_client.py tests/api/test_store_unavailable.py`.
  - Deps: 2.3. Files: `app/store_client.py`, `tests/unit/test_store_client.py`, `tests/api/test_store_unavailable.py`.

- [x] **3.5 Startup sweep and health 503 (REQ-ERR-08, REQ-OPS-01)** (scope S)
  - Done notes: Startup sweep runs in the FastAPI lifespan (`jobs_repo.sweep_interrupted`): `processing` becomes `failed`/`INTERRUPTED` with a finish time; done, failed and queued rows are untouched and a repeat does not move the finish time. If the database is unreachable at startup the sweep is logged and skipped and the service still starts (so /health can answer 503; REQ-ERR-09 accepts that those jobs wait for the next restart). Tests: fault-marked restarts, including a real mid-job restart (PER_FRAME_DELAY_MS=200 recreate, restart at the half-way point: ends `INTERRUPTED`, fewer than 60 frames, no events), and health tests that start throwaway copies of each service image with an unusable DATABASE_URL (refused, wrong password, no such database, unresolvable host): all return 503 in the error format. Observation for you: a job still `queued` at restart is not swept (the spec only names `processing`), and its in-memory queue entry is lost, so it would stay `queued` forever; see the 3.6 note. UPDATE after review: you decided queued jobs are swept too. `sweep_interrupted` now fails `queued` and `processing` (REQ-ERR-08 in the spec reworded). New fault tests: a seeded queued row is swept; with MAX_CONCURRENT_JOBS=1 and PER_FRAME_DELAY_MS=200, three real jobs (1 processing, 2 queued) all end `failed`/`INTERRUPTED` after a restart with no events. Both failed on the old sweep before the fix. Fault suite: 11 passed. Upload temp files surviving a restart is still open.
  - Description: On startup, jobs left in `processing` become `failed`/`INTERRUPTED`. `/health` returns 503 when the database is unreachable (both services).
  - Acceptance: seeded `processing` row is swept on restart; health returns 503 with DB down (verified in Slice 4 with a real kill; here with a bad `DATABASE_URL`).
  - Verify: `pytest tests/api/test_startup_sweep.py tests/api/test_health.py`.
  - Deps: 2.3. Files: `app/main.py`, `app/jobs_repo.py`, `tests/api/test_startup_sweep.py`, `tests/api/test_health.py`.

- [x] **3.6 Boundary, tier and concurrency tests** (scope M)
  - Done notes: Three new files: `test_boundaries.py` (89 tests; a job with 501 events puts real data on both sides of every paging boundary, run against both services), `test_tiers.py` (expectations worked out by hand, not read from expected.json: odd resolution, 24 / 29.97 / 60 fps millisecond rounding, gap 4 versus 5, box at frame 0, box to the last frame, one-frame and stationary boxes; all agreed with the oracle first time), `test_concurrency.py` (eight simultaneous uploads each get their own events; with PER_FRAME_DELAY_MS=150 exactly four jobs process at once, the fifth stays queued with 0 frames, never more than four, all five end done). DEFECT FOUND AND FIXED: an `offset` of 2^63 or more reached Postgres and came back as 503 DATABASE_UNAVAILABLE from the event store (and 503 STORE_UNAVAILABLE from analytics); offset is now capped at the largest bigint on both services, anything above is a 422. TEST FLAW FOUND AND FIXED: my first concurrency test read the five statuses one request at a time and once saw five jobs processing (a job finished and another started between reads); it now samples all five in one SQL query. Observed, not changed (spec question added): a job queued at restart stays queued forever and upload temp files survive restarts. Observed behaviour documented in a test: any UUID spelling Python parses (no dashes, upper case, urn:uuid:) finds the same job. Whole fast suite 1254 passed in about 2 minutes (the slow concurrency test is about 30 s of that); fault suite 9 passed in about 100 s.
  - Description: Paging boundaries (limit 1, 500, 501, offset 0, -1), sensitivity values, malformed ids, every tiered clip through the API, 4 concurrent jobs without errors, and a fifth job staying `queued`.
  - Acceptance: all pass; odd resolution and odd fps clips match their tier.
  - Verify: `pytest tests/api -m "not fault"`.
  - Deps: 3.2 to 3.5, 2.5. Files: `tests/api/test_boundaries.py`, `tests/api/test_concurrency.py`, `tests/api/test_tiers.py`.

### Checkpoint 3 (after 3.1 to 3.6)
- [ ] Every row of the error table (REQ-ERR-01..10) returns the specified status and code
- [ ] Fast suite green on CI with coverage report
- [ ] Review with you before Slice 4

---

## Slice 4: Fault injection

- [x] **4.1 Docker helpers and fault stack** (scope S)
  - Description: `docker-compose.fault.yml` override sets `PER_FRAME_DELAY_MS` so jobs run long enough; helpers in `conftest.py` to stop, kill, start containers and wait for health; `test.sh fault` brings the fault stack up.
  - Acceptance: helpers have deadline-based waits (no sleeps); fault stack reaches healthy.
  - Verify: `bash scripts/test.sh fault` runs the probe from 0.7 on the new stack.
  - Deps: 3.5. Files: `sut/docker-compose.fault.yml`, `tests/conftest.py`, `scripts/test.sh`.
  - Done notes: `sut/docker-compose.fault.yml` sets `PER_FRAME_DELAY_MS` default 100 on analytics. `scripts/test.sh fault` applies it and sets `VMA_FAULT_STACK=1`, which makes `helpers.compose` use both files; `test.sh fast` re-applies the normal file so a fault run does not leave slow jobs behind. New helpers `kill_service`, `restore_stack`, `service_logs`, `job_log_messages`, `wait_until_part_way` (all deadline waits); fixtures `fault_stack` (fails with a hint if the delay is 0) and `stack_intact` (restarts whatever a test killed). The shared `db` fixture now reconnects once, because killing Postgres breaks a long-lived connection. Found while here: my earlier commit b17ae73 failed the lint job (one line of ruff format), fixed in this change.

- [x] **4.2 Kill event store mid-job** (scope S)
  - Description: Start a delayed job, stop the event store, and assert the job ends `failed` with `STORE_UNAVAILABLE`, not hung, and no events stored.
  - Acceptance: job reaches `failed` within the retry budget; SQL shows zero events; analytics `/health` still 200.
  - Verify: `pytest tests/fault/test_kill_event_store.py -m fault`.
  - Deps: 4.1, 3.4. Files: `tests/fault/test_kill_event_store.py`.
  - Done notes: four tests on a job killed part way through. Ends `failed`/`STORE_UNAVAILABLE`, four attempts with logged sleeps 1.00/2.00/4.00 s, zero events, analytics /health 200. First run measured 29.0 s from kill to failed (each attempt costs ~4 s of DNS failure on top of the sleeps), so the bound is backoff + 4 x STORE_TIMEOUT_S + clip remainder. See RCA-001 finding 1.

- [x] **4.3 Kill Postgres mid-job** (scope S)
  - Description: Start a delayed job, kill Postgres, and record behaviour per REQ-ERR-09: both `/health` endpoints return 503, status writes retry then log `STATUS_WRITE_FAILED`; after Postgres returns, services recover and the job state is observed.
  - Acceptance: documented outcome matches REQ-ERR-09 or the difference is recorded as a finding with evidence (logs, timestamps).
  - Verify: `pytest tests/fault/test_kill_postgres.py -m fault`.
  - Deps: 4.1. Files: `tests/fault/test_kill_postgres.py`.
  - Done notes: Postgres killed mid-job. Both /health answer 503, both recover without restarts, the job stays `processing` with no progress and no events, the next restart makes it INTERRUPTED: as specified. DIFFERENCE: no status-write retry or STATUS_WRITE_FAILED log in the SUT (job crashed and could not record failure 3 ms apart); recorded as a strict xfail. Your decision needed: implement the retry or change REQ-ERR-09. See RCA-001 finding 3.

- [x] **4.4 Restart analytics mid-job, and the RCA** (scope M)
  - Description: Kill the analytics container mid-job, restart it, and assert the startup sweep marks the job `INTERRUPTED` with no partial events. Write `docs/rca/RCA-001-*.md` covering tasks 4.2 to 4.4: for each finding, state whether the SUT behaved as specified or differed, with evidence and recommended action.
  - Acceptance: restart test green; RCA exists, is short, and labels each finding as specified or differing.
  - Verify: `pytest tests/fault -m fault`; read the RCA once end to end.
  - Deps: 4.2, 4.3. Files: `tests/fault/test_restart_mid_job.py`, `docs/rca/RCA-001.md`.
  - Done notes: SIGKILL of analytics mid-job leaves the row `processing`; after start it is `failed`/`INTERRUPTED`, 0 < frames < 60, no events, and new work succeeds. `docs/rca/RCA-001.md` written (4 findings, 3 as specified, 1 differs). Fault suite: 21 passed, 1 xfailed, about 6 min.

### Checkpoint 4 (after 4.1 to 4.4)
- [x] Stopping the event store mid-job ends the job `failed`, not hung
- [x] Postgres outage handled per REQ-ERR-09 and documented in the RCA
- [ ] Fault job runs green in CI; any flaky test is understood, not just retried
- [ ] Review with you before Slice 5

---

## Slice 5: Planted faults

- [x] **5.1 Faults registry** (scope S)
  - Description: `faults.py` parses `FAULTS`, validates names against a single registry, and fails startup loudly on unknown names. Empty means correct behaviour. Compose passes `FAULTS` through.
  - Acceptance: REQ-FLT-01 and REQ-FLT-02 (empty case) tests pass.
  - Verify: `pytest tests/unit/test_faults_registry.py`; start with `FAULTS=bogus` and the container exits non-zero.
  - Deps: 4.4 (suite is green). Files: `sut/analytics-service/app/faults.py`, `tests/unit/test_faults_registry.py`, `sut/docker-compose.yml` (update).
  - Done notes: `app/faults.py` holds the one registry (`REGISTRY`, name to description), `parse` (comma separated, trimmed, deduplicated, case sensitive, unknown names raise `UnknownFault` listing the known ones), `active()` (reads the environment on every call) and `enabled(name)` (asking about an unregistered name in code is an error too). `main.py` calls `faults.active()` at import, so `FAULTS=bogus` makes the container exit non-zero with the name in the traceback (a test starts a throwaway copy to check); an enabled fault logs a WARNING at startup. Compose passes `FAULTS` through, default empty.

- [x] **5.2 Detection faults** (scope S)
  - Description: Add flags such as off-by-one `end_frame`, wrong ms rounding, and merge gap 5. Each is a small guarded change, off by default. Do not read or edit the tests while planting.
  - Acceptance: with `FAULTS` empty the suite is unchanged and green; each flag changes output in the documented way.
  - Verify: `pytest tests/unit tests/api` with `FAULTS` empty stays green.
  - Deps: 5.1. Files: `app/detector.py`, `app/faults.py`.
  - Done notes: five detection flags, each a guarded change with a `# planted defect, REQ-FLT-02` comment: `end-frame-off-by-one`, `ms-floor`, `merge-gap-5`, `bbox-first-frame-only`, `threshold-off-by-one`. I did not read or edit the tests while planting, but I wrote them, so I cannot claim I did not know them; the matrix result is the evidence that matters. Checked on the committed clips (not via the tests) that each flag changes output as documented. With `FAULTS` empty the fast suite stays green (1277 passed).

- [x] **5.3 Pipeline faults** (scope S)
  - Description: Add flags such as dropped last event, duplicate event on retry (idempotency bypassed), and `frames_processed` not updated.
  - Acceptance: default behaviour unchanged; each flag documented in code comment pointing to REQ-FLT-02.
  - Verify: full fast suite green with `FAULTS` empty.
  - Deps: 5.1. Files: `app/runner.py`, `app/store_client.py`, `app/faults.py`.
  - Done notes: three pipeline flags: `drop-last-event` (runner), `retry-new-event-ids` (store client: a retry gets fresh event ids), `progress-not-updated` (no progress writes while running, only the final count). Same guard and comment style. Fast suite green with `FAULTS` empty.

- [x] **5.4 Matrix workflow, score and catalogue** (scope M)
  - Description: `faults-matrix.yml` runs the fast suite once per flag and expects at least one failure; it computes found-versus-planted and publishes it. Only now write `docs/faults.md` and add the score to the README.
  - Acceptance: clean run green; each planted flag caught by at least one test (or recorded as a gap with a new test written from the spec, not from the flag).
  - Verify: workflow output shows N of N caught; `docs/faults.md` exists.
  - Deps: 5.2, 5.3. Files: `.github/workflows/faults-matrix.yml`, `docs/faults.md`, `README.md` (update).
  - Done notes: `scripts/faults-matrix.sh` plants each flag (FAULTS env, recreating analytics), runs the fast suite with -x, records caught/missed with `tests/tools/faults_score.py` (unit tested; only pytest exit 1 counts as caught, a broken run counts as error). `.github/workflows/faults-matrix.yml` reads the flag names from the registry, runs one job per flag in parallel, then a score job writes the table to the job summary and an artifact and fails unless every flag is caught. It runs on pushes that touch sut/tests/scripts and on demand, not on pull requests. FIRST LOCAL RUN: 7 of 8 caught; `progress-not-updated` MISSED (nothing watched a job while it ran). Closed with a new test written from REQ-API-02 (`tests/api/test_progress.py`); rerun: 8 of 8. `docs/faults.md` written after the suite was green (REQ-FLT-03), README shows the score and a matrix badge. Limits are stated in the catalogue: 8 faults I chose myself is a small sample. Not yet verified: the workflow has not run on GitHub, and the README score is a number written by hand (the badge is the live part); Pages is not updated by this workflow.

### Checkpoint 5 (after 5.1 to 5.4)
- [ ] With `FAULTS` empty CI is green; with each flag at least one test fails
- [ ] Score published
- [ ] Review with you before Slice 6

---

## Slice 6: Performance

- [x] **6.1 `/metrics`** (scope S)
  - Description: Prometheus text endpoint on the analytics service: request count and latency histogram, jobs by status, frames processed (REQ-OPS-04).
  - Acceptance: endpoint returns 200 and counters move after a job.
  - Verify: `pytest tests/api/test_metrics.py`.
  - Deps: 3.6. Files: `app/metrics.py`, `app/main.py`, `tests/api/test_metrics.py`.
  - Done notes: Prometheus text written by hand in `app/metrics.py` (no `prometheus_client`; same reasoning as the UI page, and the approved stack stays unchanged). Series: `vma_http_requests_total{method,path,status}`, `vma_http_request_duration_seconds` histogram, `vma_jobs_total{status}` (queued, done, failed), `vma_frames_processed_total`. Paths are route templates, and anything unmatched shares one `unmatched` label so scanners cannot grow the output. Values are in memory and reset on restart. Jobs and frames are counted in `runner.py`. 4 tests in `tests/api/test_metrics.py` (series present, counters move after a job, cumulative buckets, unmatched label). Fast suite: 1293 passed.

- [x] **6.2 Locust scenarios and workflow** (scope M)
  - Description: Locust user: upload clip, poll to `done`, fetch events. Include a 30 s 720p clip generated in `test-tools` for the real-time check, and a 4-user run. Separate `perf.yml` (manual and nightly) that publishes the HTML and a short numbers table; never gates CI.
  - Acceptance: 4 concurrent jobs complete without errors; throughput and latency numbers recorded in `docs/perf/`.
  - Verify: `locust -f tests/perf/locustfile.py --headless -u 4 -r 1 -t 60s --host http://localhost:8000 --html reports/perf.html`.
  - Deps: 6.1. Files: `tests/perf/locustfile.py`, `tests/data/generate_clips.py` (update), `.github/workflows/perf.yml`, `docs/perf/results.md`.
  - Done notes: `generate_clips.py --perf` streams a 30 s, 720p, 30 fps H.264 clip (56 KB, `tests/data/perf/`, recorded under `perf_clips` in the manifest; not a ground-truth clip, so not in expected.json or the tiers). Locust user: upload, poll to done, fetch events; 3 in 4 jobs use the small clip, 1 in 4 the 720p clip; each job also fires a pseudo-request so end-to-end time shows in the report; a summary JSON is written on stop. `scripts/perf.sh` runs Locust in a container on the compose network, because **the Windows host blocks gevent's DLL (Application Control policy)**, so Locust cannot run on the host here; I did not work around the policy. `perf.yml` (nightly and manual, outside ci.yml) uses that script, writes the table to the job summary, uploads the HTML, and turns errors into a warning rather than a failure. LOCAL RUN, 4 users, 60 s: 117 jobs, 0 failures; 720p clip median 4.26 s, worst 5.9 s against 30 s. Limits are in `docs/perf/results.md` (one run, shared laptop, easy synthetic clips, 4 equals MAX_CONCURRENT_JOBS so it says nothing about breaking point). Not yet verified: `perf.yml` has not run on GitHub.

### Checkpoint 6 (after 6.1 to 6.2)
- [ ] Perf numbers published; no errors at 4 concurrent jobs
- [ ] Review with you before Slice 7

---

## Slice 7: UI and README

- [x] **7.1 Results page** (scope S)
  - Description: `GET /ui/jobs/{id}` returns server-rendered HTML (plain Python, `html.escape`, no new dependency) showing status, failure code, and an events table.
  - Acceptance: done job shows events; failed job shows its failure code; unknown id shows a not-found state.
  - Verify: `pytest tests/api/test_ui_page.py`.
  - Deps: 2.4. Files: `app/ui.py`, `app/main.py`, `tests/api/test_ui_page.py`.
  - Done notes: HTML is built in `app/ui_html.py` (pure functions, only `html.escape`; kept apart from the route in `app/ui.py` because the test venv cannot import the web stack, so the escaping and refresh tests run against the renderer directly). Every state has a `data-testid`: done (events table or an explicit no-events line), failed (failure code, no table), queued/processing (progress, meta refresh every 2 s), unknown or malformed id (HTML 404), database or store outage (HTML 503). The spec had no UI requirements, so I added REQ-UI-01 to 03 to `SPEC.md` first. 9 tests in `tests/api/test_ui_page.py`. Fast suite: 1302 passed.

- [x] **7.2 Playwright tests and CI job** (scope S)
  - Description: Two Playwright tests (done job renders events; failed job renders failure code). CI job runs `playwright install --with-deps chromium` and uploads the report.
  - Acceptance: both tests green on CI; HTML report attached.
  - Verify: `pytest tests/ui --html=reports/ui-report.html --self-contained-html`.
  - Deps: 7.1. Files: `tests/ui/test_results_page.py`, `.github/workflows/ci.yml` (update).
  - Done notes: two Playwright tests (done job: status, event count and frame/ms cells match the API; failed job: `DECODE_ERROR`, no table), found by `data-testid`. `bash scripts/test.sh ui` runs them and writes `reports/ui-report.html`. New `ui` job in `ci.yml` installs Chromium with `--with-deps`, uploads `report-ui`, and the Pages job now publishes it at `/ui/` (linked from the landing page). Both tests pass locally (2 passed, 16 s). NOT YET VERIFIED: the `ui` job has not run on GitHub, because nothing is pushed.

- [x] **7.3 README and portfolio polish** (scope S)
  - Description: README top: CI badge, link to report, link to RCA, found-versus-planted score, ground-truth tier table, how to run (`scripts/` and `make`). Note that UI tests use Playwright (job description named Selenium). SUT-level README covers run, config and API.
  - Acceptance: a reviewer reaches the report and RCA within two clicks.
  - Verify: ask one other person to find both from the README.
  - Deps: 5.4, 6.2, 7.2. Files: `README.md`, `sut/README.md`.
  - Done notes: README has the badges, a start-here table (Pages report, RCA, faults score, perf, spec, tiers: all one click from the top), tier table (13 exact, 25 tolerant, 0 failing), test-layer table, run commands, and the Playwright-for-Selenium note. `sut/README.md` covers run, use, configuration. The Makefile is `sut/Makefile` (`make -C sut ...`), so the README says that. NOT DONE: the acceptance check (ask one other person to find the report and RCA from the README) needs you. Pages links assume the first Pages deploy has happened.

### Checkpoint 7 (after 7.1 to 7.3)
- [ ] All acceptance criteria in the spec are met
- [ ] Review with you

---

## Slice 8: Stretch

- [x] **8.1 Schema checks on the service seam** (scope S)
  - Description: One or two schema checks (for example, Schemathesis or JSON-schema assertions) on `POST /v1/events` and the analytics events response, to speak to the microservices line in the job description.
  - Acceptance: checks run in CI and pass; scope stays at two checks.
  - Verify: `pytest tests/api/test_schema_checks.py`.
  - Deps: 7.3. Files: `tests/api/test_schema_checks.py`, `tests/requirements.txt` (adds a dependency: ask first).
  - Done notes: dependency approved by you: `jsonschema` 4.26.0 (plus its four pinned dependencies: attrs, jsonschema-specifications, referencing, rpds-py), test venv only. Two checks, both validating live traffic against the schema each service publishes at `/openapi.json` (not a copy in the tests): (1) events the analytics API returns, re-posted as a batch, validate against the store's `EventBatch` and the 201 against `BatchAccepted`; (2) the analytics events response validates against its `EventPage` and the store's GET against its own, and the two event lists are equal. Each check also confirms a deliberately broken body fails, so it cannot pass vacuously. Runs in the existing CI `fast` job (it is under `tests/api`). Not yet run on GitHub.

---

## Slice 9: Upload page and live progress (extension)

- [~] **9.1 Upload page `/ui`, progress bar on the job page** (scope M)
  - Description: server-rendered upload form that posts to `POST /v1/jobs` and moves to the results page; progress bar (frames processed of total) while a job runs. New REQ-UI-04 and REQ-UI-05; the brief's "front end out of scope" is relaxed for these two pages only.
  - Acceptance: a clip uploaded through the page ends on the results page with its events; rejected uploads show the API error code and stay on the form; a slowed job shows a bar that advances; the public API response is unchanged.
  - Verify: `bash scripts/test.sh fast` and `bash scripts/test.sh ui` (after `down -v`, because `analytics.jobs` gains a `frame_count` column).
  - Files: `ui.py`, `ui_html.py`, `jobs_repo.py`, `runner.py`, `sut/db/init.sql`, `docs/spec/SPEC.md`, READMEs, `tests/api/test_ui_page.py`, `tests/ui/test_upload_page.py`.
  - Done notes: code, spec and tests written; ruff clean; unit suite (594) and the renderer-only UI tests pass. Run against a fresh stack (`down -v`): `tests/api/test_ui_page.py` 15 passed and `tests/ui` 8 passed (incl. upload and progress in Chromium). The rest of `fast` (SQL and DB-fixture tests) could not run on this machine: Application Control blocks the psycopg DLL, so run it in CI.
