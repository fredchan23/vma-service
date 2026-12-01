# Performance results

Numbers from `scripts/perf.sh` (Locust, 4 users, 60 s). They are published, never gated: the
`perf.yml` workflow runs nightly and on demand, outside `ci.yml`, and shows errors as a warning.

**Read these as a sketch, not a benchmark.** One run, on one laptop (Windows 11, Docker Desktop),
with the SUT and Locust sharing the same machine. The synthetic clips are flat backgrounds with one
box, which is easy for the detector; real footage would be slower. Nightly runs on GitHub's shared
runners will differ, and the workflow's job summary is the record of those.

## What the run does

Each of 4 users repeats: upload a clip, poll `GET /v1/jobs/{id}` every 0.5 s until `done`, then
fetch the events. Three jobs in four use the small 60-frame clip (320x240, 25 fps, 2.4 s); one in
four uses the real-time clip (`tests/data/perf/realtime_720p_30s.mp4`: 1280x720, 30 fps, 900
frames, 30 s, H.264, 56 KB). The service runs with its defaults (`MAX_CONCURRENT_JOBS=4`,
`PER_FRAME_DELAY_MS=0`), so 4 users means up to 4 jobs processing at once.

## Result (local run, 2026-12-01)

**4 concurrent users, 64.1 s run:** 117 jobs finished, 0 failed, 0 failed requests of 803.

Throughput: 109.56 jobs/min, 502.9 frames/s. Slowest API call (95th percentile): 74 ms.

| Clip | Jobs | Median (s) | 95th pct (s) | Max (s) | Clip length (s) | Real-time factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| small 60-frame clip | 87 | 0.58 | 0.62 | 0.65 | 2.4 | 4.13x |
| 720p 30 s clip | 30 | 4.26 | 5.89 | 5.9 | 30.0 | 7.04x |

Real-time factor is clip length divided by median job time; above 1x means the job finished faster
than the clip plays.

| Target (SPEC) | Result |
| --- | --- |
| 4 concurrent jobs complete without errors | Met: 0 failed jobs, 0 failed requests |
| Real time on a 30 s 720p clip | Met: median 4.26 s, worst 5.9 s, against 30 s (4 jobs at once) |

## Per-request timings (Locust, milliseconds)

| Request | Count | Median | 95th pct |
| --- | ---: | ---: | ---: |
| `POST /v1/jobs` (upload, returns 202) | 117 | 42 | 74 |
| `GET /v1/jobs/{id}` (poll) | 452 | 21 | 31 |
| `GET /v1/jobs/{id}/events` | 117 | 47 | 69 |

## Limits of this measurement

- The pass for "4 concurrent jobs" shows no errors at that load. It does not show where the service
  breaks; 4 is also the service's own `MAX_CONCURRENT_JOBS`, so more users would queue, not fail.
- Real-time here means job time under clip length for a clip of this kind. It says nothing about
  clips with constant motion or noisy backgrounds.
- The job time includes the 0.5 s poll interval, so it overstates short jobs by up to that much.
- `/metrics` (REQ-OPS-04) gives the service's own view of the same run: `vma_jobs_total`,
  `vma_frames_processed_total` and the request latency histogram.

## Reproduce

```
bash scripts/up.sh
bash scripts/perf.sh            # 4 users, 60 s; add arguments: bash scripts/perf.sh 8 120s
```

Outputs: `reports/perf.html` (Locust report) and `reports/perf-summary.json`; print the table with
`python tests/perf/summary_table.py`. Locust runs in a container on the compose network because
gevent's native modules are blocked by an Application Control policy on this Windows host.
