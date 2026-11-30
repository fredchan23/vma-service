# Implementation Plan: Video Motion Analytics SUT and Test Portfolio

Spec: `docs/spec/SPEC.md` (approved). Task details and checkboxes: `tasks/todo.md`. Tasks are tracked in that file, not an external tracker.

## Overview

Build a two-service, one-database SUT (analytics service and event store on PostgreSQL 16) and the test layer a recruiter will read: ground-truth clips, white-box, black-box, SQL, fault-injection, performance, Playwright UI and CI with a published report. Work proceeds in nine thin slices (0 to 8). Each slice ships SUT code and its tests together and ends green in CI. The repo is greenfield: only `docs/` exists today, it is not a git repository, and the host has Docker 29, Git Bash and Python 3.13, but no FFmpeg and no `make`.

## Architecture Decisions

- **Oracle before detector.** The clip generator and an independently written `expected.py` come first, and the oracle has its own unit tests. Every later layer reuses it.
- **Ground-truth tiers by measurement.** Slice 1 generates every candidate clip (high-quality MJPEG AVI, uncompressed AVI, lossless H.264, lossy H.264), runs the detector, and records clip, codec and match status in `docs/ground-truth-tiers.md` and `tests/data/tiers.json`. Exact matches get zero tolerance; the rest keep +/-2 frames. Uncompressed AVI is not a supported API input (REQ-OPS-06), so it is used for detector-level checks only.
- **One `test-tools` image for generation and measurement.** `tests/tools/Dockerfile` on `python:3.13-slim` pinned by digest, `apt-get install ffmpeg`, and the same pinned `opencv-python-headless` and `numpy` as the SUT. Windows and CI therefore use the same encoder and decoder. A unit test fails if the pins in the SUT and test tools differ.
- **Detection is a pure module** (`detector.py`, frames in, events out) plus a thin `video.py` reader. This keeps white-box tests and coverage meaningful.
- **One Python minor version everywhere: 3.13.** SUT images, the `test-tools` image, the host venv and CI (`actions/setup-python`) all use 3.13, so tests and SUT run on the same version.
- **Pytest runs on the host venv** (decided). Fault tests drive Docker through the CLI. Decode-dependent tests also run on the host. The same Python version does not make the Windows host wheel identical to the Linux container wheel (each bundles its own FFmpeg build), so `measure-clips.sh --check` runs in CI inside the container to catch decoder drift.
- **Compose overrides per suite.** The fast suite uses `PER_FRAME_DELAY_MS=0`; the fault suite uses `docker-compose.fault.yml` with a small delay so tests can kill containers mid-job.
- **UI page without new dependencies.** The results page is plain Python HTML with `html.escape`, not Jinja, so no addition to the approved stack is needed. Playwright (already in the stack) drives it.
- **Bash scripts primary, thin Makefile.** `.gitattributes` forces LF for `*.sh`, the executable bit is set in git, and scripts set `MSYS_NO_PATHCONV=1` where Docker mounts need it.
- **Decided (approved):** commit the generated clips (tiny, flat synthetic video) plus a manifest of `ffmpeg -version` and SHA-256 per clip, instead of git-ignoring them. Uncompressed AVI stays limited to detector-level checks and is never used in API tests. `apt-get install ffmpeg` follows the Debian repository at build time, so rebuilt clips could differ over time even with a pinned base image. Committed clips keep tests stable; `gen-clips.sh --check` compares decoded frame hashes to detect drift.

## Dependency Graph

```
.gitattributes / repo hygiene
    └── Postgres schema + compose
            ├── event-store skeleton ──┐
            └── analytics skeleton ────┤
                                       ├── scripts + test infra ── smoke/kill probe ── CI v1  (Slice 0)
test-tools image ── oracle ── clip matrix ──┐
analytics skeleton ── detector core ── segments ── video reader ──┴── measurement + tiers  (Slice 1)
tiers ── event store API ── job upload ── job runner ── events API ── happy-path + SQL tests ── report on Pages  (Slice 2)
happy path ── bad-input clips ── upload validation ── truncated ── store retries ── startup sweep ── boundary + concurrency  (Slice 3)
error handling ── docker helpers ── store kill ── Postgres kill ── restart mid-job ── RCA  (Slice 4)
green suite ── faults registry ── planted faults ── matrix workflow ── catalogue  (Slice 5)
/metrics ── Locust  (Slice 6)      results page ── Playwright ── README  (Slice 7)      schema checks  (Slice 8)
```

## Task List (ordered index; full detail and checkboxes in `tasks/todo.md`)

### Slice 0: Foundation
- 0.1 Repo hygiene files
- 0.2 Postgres schema and compose skeleton
- 0.3 Event store skeleton
- 0.4 Analytics service skeleton (opencv pin)
- 0.5 Run scripts and Makefile
- 0.6 Test infrastructure
- 0.7 Smoke test and container-kill probe
- 0.8 CI v1 and 10x reliability run

### Slice 1: Oracle and detector
- 1.1 `test-tools` image and `gen-clips.sh`
- 1.2 Clip definitions and independent oracle
- 1.3 Candidate clip matrix and `expected.json`
- 1.4 Detector core (motion frames)
- 1.5 Detector segments, merge, bbox, timestamps
- 1.6 Video reader
- 1.7 Measurement harness and ground-truth tiers

### Slice 2: Happy path
- 2.1 Event store endpoints
- 2.2 Job upload and status
- 2.3 Job runner
- 2.4 Events via analytics service
- 2.5 Black-box happy-path tests and SQL validation
- 2.6 Report publishing to GitHub Pages

### Slice 3: Error table and boundaries
- 3.1 Bad-input clip generator
- 3.2 Upload validation (REQ-ERR-01 to 05, 10)
- 3.3 Truncated video (REQ-ERR-06)
- 3.4 Event store retries (REQ-ERR-07)
- 3.5 Startup sweep and health 503 (REQ-ERR-08, REQ-OPS-01)
- 3.6 Boundary, tier and concurrency tests

### Slice 4: Fault injection
- 4.1 Docker helpers and fault stack
- 4.2 Kill event store mid-job
- 4.3 Kill Postgres mid-job
- 4.4 Restart analytics mid-job, and the RCA

### Slice 5: Planted faults
- 5.1 Faults registry
- 5.2 Detection faults
- 5.3 Pipeline faults
- 5.4 Matrix workflow, score and catalogue

### Slice 6: Performance
- 6.1 `/metrics`
- 6.2 Locust scenarios and workflow

### Slice 7: UI and README
- 7.1 Results page
- 7.2 Playwright tests and CI job
- 7.3 README and portfolio polish

### Slice 8: Stretch
- 8.1 Schema checks on the service seam

## Risks and Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Container-kill tests are flaky on GitHub runners | High | Prove in slice 0 (task 0.8): run the probe 10 times in CI. Quarantine marker and retry only after root cause is understood. |
| No clip type is exact (compression noise) | High | Slice 1 measurement decides. Flat background and high-contrast box; if nothing is exact, every assertion keeps +/-2 and the report says so honestly. |
| FFmpeg filters cannot express a moving box with per-frame visibility | Medium | Try `overlay`/`drawbox` with `enable='between(n,a,b)'` first. Fallback: render frames with NumPy and pipe raw video to FFmpeg for encoding. |
| `apt-get install ffmpeg` drifts between builds | Medium | Commit clips and a manifest; `--check` compares decoded frame hashes; consider a Debian snapshot pin only if drift appears. |
| Windows host wheel and Linux container wheel decode differently (same Python 3.13, different bundled FFmpeg builds) | Medium | Same pinned `opencv-python-headless` version on both; CI runs `measure-clips.sh --check` in the container; clip tests that disagree on the host fail loudly. |
| Pinned `opencv-python-headless` or `numpy` has no wheel for Python 3.13 | Low | Task 0.4 checks wheel availability for 3.13 before pinning; pick the earliest release that supports it. |
| Windows line endings or path conversion break scripts | Medium | `.gitattributes` LF rule, executable bit, `MSYS_NO_PATHCONV=1`; CI on Linux catches regressions. |
| Over-building the SUT crowds out the test work | High | Thin slices; each slice has a checkpoint and the Not Doing list stands. |
| Planted faults bias the tests | Medium | REQ-FLT-03: tests are written from the spec; `docs/faults.md` is written only after the suite is green. |
| 4 concurrent jobs miss the real-time target on laptops or runners | Low | Perf numbers are published, never gated. |

## Open Questions

- Task 0.1 and task 0.8 need your go-ahead for `git init`, creating the public GitHub repository, the first push, and enabling Pages (spec: ask first).
- Which `opencv-python-headless` and `numpy` versions to pin: resolved in task 0.4 by checking what is published for Python 3.13 at that time.
