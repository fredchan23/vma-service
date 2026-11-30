"""Plain helpers shared by tests (import with `from helpers import ...`)."""

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = "sut/docker-compose.yml"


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


def compose(*args: str, timeout_s: float = 120.0) -> subprocess.CompletedProcess[str]:
    """Run `docker compose -f sut/docker-compose.yml <args>` from the repo root."""
    return subprocess.run(
        ["docker", "compose", "-f", COMPOSE_FILE, *args],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )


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
