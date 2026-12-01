"""Locust load scenario: upload a clip, poll until the job finishes, fetch its events.

Each user repeats that flow. Most jobs use a small 60-frame clip; one in four uses the 30 s, 720p
clip, which is the real-time check: the analytics service should finish a job in less time than
the clip lasts. Besides Locust's own request statistics, every finished job is recorded as a
pseudo-request named "job end-to-end (...)" (upload to `done`), and a summary is written to
reports/perf-summary.json for the workflow and docs/perf/results.md.

Numbers are published, never gated (SPEC "Not doing": gate CI on performance numbers).

  locust -f tests/perf/locustfile.py --headless -u 4 -r 1 -t 60s \
      --host http://localhost:8000 --html reports/perf.html
"""

import json
import statistics
import time
from pathlib import Path

from locust import HttpUser, events, task

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SMALL = (
    "small 60-frame clip",
    REPO_ROOT / "tests/data/clips/single_box__h264-lossless.mp4",
    60,
    2.4,
)
LARGE = ("720p 30 s clip", REPO_ROOT / "tests/data/perf/realtime_720p_30s.mp4", 900, 30.0)
SUMMARY_PATH = REPO_ROOT / "reports" / "perf-summary.json"

POLL_INTERVAL_S = 0.5
JOB_TIMEOUT_S = 180

CLIPS = {
    label: (path.read_bytes(), frames, seconds) for label, path, frames, seconds in (SMALL, LARGE)
}
JOBS: list[dict] = []  # one entry per finished job, for the summary


@events.init.add_listener
def let_running_jobs_finish(environment, **_) -> None:
    """At the end of the run time, let jobs already in flight finish rather than cut them off."""
    environment.stop_timeout = JOB_TIMEOUT_S


class JobUser(HttpUser):
    wait_time = lambda self: 0.5  # noqa: E731 - a constant pause between jobs

    @task(3)
    def small_clip(self) -> None:
        self.run_job(SMALL[0])

    @task(1)
    def large_clip(self) -> None:
        self.run_job(LARGE[0])

    def run_job(self, label: str) -> None:
        body, frames, clip_seconds = CLIPS[label]
        started = time.perf_counter()
        with self.client.post(
            "/v1/jobs",
            files={"file": (f"{label}.mp4", body, "video/mp4")},
            data={"sensitivity": "medium"},
            name="POST /v1/jobs",
            catch_response=True,
        ) as response:
            if response.status_code != 202:
                response.failure(f"expected 202, got {response.status_code}")
                return
            job_id = response.json()["job_id"]

        status = self.wait_until_finished(job_id, started)
        elapsed = time.perf_counter() - started
        ok = status == "done"
        if ok:
            with self.client.get(
                f"/v1/jobs/{job_id}/events?limit=500",
                name="GET /v1/jobs/{id}/events",
                catch_response=True,
            ) as response:
                if response.status_code != 200:
                    response.failure(f"expected 200, got {response.status_code}")
                    ok = False
        JOBS.append(
            {"clip": label, "frames": frames, "clip_seconds": clip_seconds,
             "seconds": elapsed, "ok": ok, "final_status": status}
        )  # fmt: skip
        # A pseudo-request so the end-to-end time appears in Locust's table and HTML report.
        events.request.fire(
            request_type="JOB", name=f"job end-to-end ({label})",
            response_time=elapsed * 1000, response_length=0,
            exception=None if ok else RuntimeError(f"job ended {status}"),
        )  # fmt: skip

    def wait_until_finished(self, job_id: str, started: float) -> str:
        while time.perf_counter() - started < JOB_TIMEOUT_S:
            with self.client.get(
                f"/v1/jobs/{job_id}", name="GET /v1/jobs/{id}", catch_response=True
            ) as response:
                if response.status_code != 200:
                    response.failure(f"expected 200, got {response.status_code}")
                    return "poll-error"
                status = response.json()["status"]
            if status in ("done", "failed"):
                return status
            time.sleep(POLL_INTERVAL_S)
        return "timeout"


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))]


@events.test_stop.add_listener
def write_summary(environment, **_) -> None:
    stats = environment.stats
    wall = max(stats.last_request_timestamp - stats.start_time, 1e-9)
    done = [j for j in JOBS if j["ok"]]
    per_clip = {}
    for label in CLIPS:
        times = [j["seconds"] for j in done if j["clip"] == label]
        if not times:
            continue
        clip_seconds = CLIPS[label][2]
        per_clip[label] = {
            "jobs": len(times),
            "median_s": round(statistics.median(times), 2),
            "p95_s": round(percentile(times, 95), 2),
            "max_s": round(max(times), 2),
            "clip_seconds": clip_seconds,
            # How many times faster than the clip's own duration the median job ran.
            "realtime_factor": round(clip_seconds / statistics.median(times), 2),
        }
    api = [e for e in stats.entries.values() if e.method != "JOB"]
    summary = {
        "users": environment.runner.target_user_count if environment.runner else None,
        "run_seconds": round(wall, 1),
        "jobs_finished": len(done),
        "jobs_failed": len(JOBS) - len(done),
        "request_failures": stats.total.num_failures,
        "requests": stats.total.num_requests,
        "jobs_per_minute": round(len(done) / wall * 60, 2),
        "frames_per_second": round(sum(j["frames"] for j in done) / wall, 1),
        "api_p95_ms": max((e.get_response_time_percentile(0.95) or 0 for e in api), default=0),
        "per_clip": per_clip,
    }
    SUMMARY_PATH.parent.mkdir(exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
