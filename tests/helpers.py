"""Plain helpers shared by tests (import with `from helpers import ...`)."""

import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = "sut/docker-compose.yml"
FAULT_COMPOSE_FILE = "sut/docker-compose.fault.yml"
# `scripts/test.sh fault` sets this to "1" so every compose call here uses the fault stack too.
USE_FAULT_STACK = os.environ.get("VMA_FAULT_STACK") == "1"
COMPOSE_FILES = [COMPOSE_FILE, *([FAULT_COMPOSE_FILE] if USE_FAULT_STACK else [])]


def wait_until[T](
    probe: Callable[[], T],
    *,
    timeout_s: float,
    interval_s: float = 0.25,
    description: str = "condition",
) -> T:
    """Poll `probe` until it returns a truthy value or the deadline passes.

    The only place tests wait. There are no fixed sleeps: the call returns as soon as the
    condition holds and fails with a clear message at the deadline.
    """
    deadline = time.monotonic() + timeout_s
    last_error: Exception | None = None
    while True:
        try:
            value = probe()
            if value:
                return value
        except Exception as exc:  # the probe may fail while a service is still starting
            last_error = exc
        if time.monotonic() >= deadline:
            detail = f" (last error: {last_error!r})" if last_error else ""
            raise AssertionError(f"timed out after {timeout_s}s waiting for {description}{detail}")
        time.sleep(interval_s)


def compose(
    *args: str, timeout_s: float = 120.0, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run `docker compose -f sut/docker-compose.yml [-f fault override] <args>` from the repo root.

    `env` adds environment variables, which the compose file passes through to the containers
    (for example STORE_RETRIES); it applies to this one command.
    """
    return subprocess.run(
        ["docker", "compose", *[a for f in COMPOSE_FILES for a in ("-f", f)], *args],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        env={**os.environ, **(env or {})},
    )


def kill_service(service: str) -> None:
    """SIGKILL a container (no graceful shutdown), as a crash would."""
    compose("kill", service)


def restore_stack(timeout_s: float = 120.0) -> None:
    """Start whatever is stopped and wait until every service reports healthy."""
    compose("up", "-d", "--wait", "--wait-timeout", str(int(timeout_s)), timeout_s=timeout_s + 30)


def service_logs(service: str) -> list[dict]:
    """The service's structured (JSON) log lines so far, oldest first."""
    out = compose("logs", "--no-log-prefix", service).stdout
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def job_log_messages(service: str, job_id: str) -> list[str]:
    return [r.get("message", "") for r in service_logs(service) if r.get("job_id") == job_id]


def wait_until_part_way(client, job_id: str, *, timeout_s: float = 30.0) -> dict:
    """Wait until a job is `processing` with at least one frame done; returns its status body."""

    def part_way():
        body = client.get(f"/v1/jobs/{job_id}").json()
        return body if body["status"] == "processing" and body["frames_processed"] > 0 else None

    return wait_until(part_way, timeout_s=timeout_s, description=f"job {job_id} to be part way")


CLIPS_DIR = REPO_ROOT / "tests" / "data" / "clips"


def upload(
    client,
    clip: str = "single_box__mjpeg.avi",
    sensitivity: str | None = None,
    *,
    content: bytes | None = None,
    **kw,
):
    """POST a committed clip (or `content` sent under the clip's name) to /v1/jobs."""
    data = {} if sensitivity is None else {"sensitivity": sensitivity}
    body = (CLIPS_DIR / clip).read_bytes() if content is None else content
    files = {"file": (clip, body, "application/octet-stream")}
    return client.post("/v1/jobs", files=files, data=data, **kw)


def wait_for_job(client, job_id: str, *, timeout_s: float = 30.0) -> dict:
    """Poll a job until it is done or failed; returns the final status body."""

    def finished():
        body = client.get(f"/v1/jobs/{job_id}").json()
        return body if body["status"] in ("done", "failed") else None

    return wait_until(finished, timeout_s=timeout_s, description=f"job {job_id} to finish")


# --------------------------------------------------------------------------- ground truth

DATA_DIR = REPO_ROOT / "tests" / "data"
TIERS = json.loads((DATA_DIR / "tiers.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((DATA_DIR / "expected.json").read_text(encoding="utf-8"))


def happy_cases() -> list[tuple[str, str]]:
    """(clip file, sensitivity): every clip at medium and high, lossless clips also at low."""
    cases = []
    for name, info in TIERS["clips"].items():
        levels = ("low", "medium", "high") if info["lossless"] else ("medium", "high")
        cases.extend((name, level) for level in levels)
    return cases


def tolerance_for(clip_file: str) -> int:
    """0 for exact-tier clips, the recorded tolerance (frames) for the rest."""
    exact = TIERS["clips"][clip_file]["tier"] == "exact"
    return 0 if exact else TIERS["tolerance_frames"]


def expected_events(clip_file: str, sensitivity: str) -> list[dict]:
    return EXPECTED[clip_file.split("__")[0]]["events"][sensitivity]


def assert_events_match(got: list[dict], want: list[dict], tolerance: int) -> None:
    """Same events, in order; frames within `tolerance`, and ms exact when tolerance is 0."""
    assert len(got) == len(want), f"{len(got)} events, expected {len(want)}"
    for g, w in zip(got, want, strict=True):
        assert abs(g["start_frame"] - w["start_frame"]) <= tolerance
        assert abs(g["end_frame"] - w["end_frame"]) <= tolerance
        if tolerance == 0:
            assert g["start_ms"] == w["start_ms"]
            assert g["end_ms"] == w["end_ms"]
