# Video Motion Analytics SUT and Test Portfolio

## Problem Statement

How might we build a small, deterministic two-service system just rich enough to showcase a complete functional-QA toolkit (ground-truth data, API, white-box, SQL, fault injection, performance, UI, CI) in a repo a recruiter can judge in five minutes?

## Recommended Direction

Build in thin vertical slices, test layer first. The ground-truth clip generator and `expected.json` come before the detector, so every later layer has an oracle. Detection lives in a pure module (frames in, events out) so unit tests and coverage are meaningful. The SUT carries documented `FAULTS` flags that plant defects. The suite is written against the spec first, then run with faults on to produce a found-vs-planted score (framed as mutation testing).

The README is the front page of the *test* work: CI badge, published HTML report, the RCA, and the bug reports. The SUT is described as a support asset.

Postgres-down behaviour is specified as option A: retry the status write with backoff, log `STATUS_WRITE_FAILED`, and rely on the startup sweep to mark orphaned jobs `INTERRUPTED`. The RCA documents the consequence: a job can stay `processing` until a restart.

## Decisions Made

- Audience: recruiters reading the test layer (learning is a secondary benefit).
- Two services plus Postgres is a hard requirement.
- Background tasks, no queue (keeps the `INTERRUPTED` scenario alive).
- Playwright replaces Selenium; tiny results page built last.
- Contract/schema checks deferred; one or two as a late stretch.
- Open-ended time budget, but build in thin slices.
- pytest-html first (Allure only if time allows); single repo with `sut/` and `tests/`.

## Event Boundary Convention (spec, to carry requirement IDs)

- `start_frame` and `end_frame` are 0-based, inclusive indices. `start_frame` is the first frame the detector flags as motion; `end_frame` is the last frame it flags.
- Frame i is a motion frame when its difference from frame i-1 meets the minimum area. Frame 0 has no predecessor and is never a motion frame.
- A box visible in frames a..b (inclusive) and moving every frame gives `start_frame = a` and `end_frame = b+1` (the vanishing is flagged one frame late). If b is the clip's last frame, `end_frame = N-1`.
- A stationary box gives two flagged frames (a and b+1), which merge into one event when the gap is within the merge rule.
- Gap between segments = `next.start - prev.end - 1`. Segments merge when gap <= 4 (the brief's "shorter than 5").
- A one-frame segment is valid (`start_frame == end_frame`).
- Clips start with an empty frame; a box already present at frame 0 makes `start_frame = 1`. Main clips end with an empty frame; one dedicated boundary clip runs the box to the final frame.
- `start_ms` / `end_ms` are frame timestamps, not durations: half-up rounding, `floor(frame * 1000 / fps + 0.5)`, with `fps` as reported by OpenCV and stored in `jobs.fps`. The `expected.json` generator implements this independently of SUT code.
- Box size and speed must clear the minimum area for the sensitivity under test (difference region is roughly speed x height). One clip is detected at `high` but not at `low`.
- Tolerance: 0 for exact clips, +/-2 frames only for lossy H.264.

## Ground-Truth Tiers

1. Exact: lossless H.264 (`libx264 -qp 0`, still MP4/H.264). Verify OpenCV decodes it in the pinned image.
2. Exact if verified: MJPEG AVI (per-frame JPEG, no temporal artifacts; flat background, high-contrast box). "Exact" is confirmed in slice 1, not assumed.
3. Tolerance: lossy H.264 (CRF 23), +/-2 frames.

Clips are generated in a pinned FFmpeg container; `expected.json` is committed alongside the generator script.

## Key Assumptions to Validate

- [ ] Frame differencing on FFmpeg-generated clips gives assertable boundaries. Test: generate clips in the pinned container, run detection, compare with `expected.json`. Fall back per the tiers above if noisy.
- [ ] `docker compose up --wait` and container-kill tests run reliably on GitHub Actions. Test: slice 0 smoke and kill test, run 10 times.
- [ ] Results are identical on the Windows machine and the Ubuntu runner. Test: run everything inside containers and compare a golden hash.
- [ ] Recruiters can reach the report in two clicks. Test: have one other person try from the README.
- [ ] Planted defects don't bias the tests. Mitigation: write tests from the spec first, plant faults after they are green; keep the real fault-injection RCA as the credibility piece.

## MVP Scope

Slices, each ending with green CI:

0. Compose with both services' `/health`, GitHub Actions, one smoke test, one container-kill probe.
1. FFmpeg clip generator, `expected.json`, pure detector, unit tests and coverage report. Confirm the convention and ground-truth tiers above.
2. Happy-path jobs API, event store, black-box tests, SQL three-way validation (API vs `events` rows vs `expected.json`).
3. Every row of the error table, plus boundary values and concurrency.
4. Fault injection (kill event store, kill Postgres, restart mid-job) and the RCA.
5. `FAULTS` flags and the found-vs-planted report.
6. `/metrics`, Locust run with published numbers (manual or nightly workflow).
7. Tiny `GET /ui/jobs/{id}` page and two Playwright tests.
8. Stretch: one or two schema checks on the analytics-to-event-store seam.

## Not Doing (and Why)

- Selenium: replaced by Playwright, easier to run in CI and better to show off.
- Queue or broker: background tasks keep the `INTERRUPTED` scenario alive, and that scenario is a test.
- Full contract-testing setup (Pact): deferred; only a couple of schema checks as a late extra.
- Performance gates in CI: shared runners are too noisy. Numbers are reported, not enforced.
- Detection accuracy tuning, ML, RTSP, auth, scaling: out of scope. Thresholds are tuned once against synthetic clips, then frozen.
- Periodic stuck-job sweeper: option A chosen; startup sweep only.

## Open Questions

- Which ground-truth tiers are truly exact? Decide in slice 1 after measuring.
- Does the target JD name Selenium? If so, mention Playwright alongside it in the README.
- Idempotent event insert: should the analytics service generate `event_id` so a retried batch cannot duplicate events? (Recommended; confirm when specifying `POST /v1/events`.)
- 413 enforcement: confirm the upload limit is enforced while streaming, not after buffering.
- Truncated-video detection: decide the explicit check (for example `CAP_PROP_FRAME_COUNT` vs frames actually read), since OpenCV may stop reading without an error.
