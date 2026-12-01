"""Prometheus text metrics, kept in memory (REQ-OPS-04).

Written by hand instead of adding the prometheus_client dependency: the text exposition format is
small, and the service only needs a counter, a histogram and two job counters. Values live in this
process, so they reset when the container restarts (as Prometheus counters are expected to).

Exposed series:
  vma_http_requests_total{method,path,status}   requests answered, path is the route template
  vma_http_request_duration_seconds             latency histogram, labelled by method and path
  vma_jobs_total{status}                        jobs that reached queued, done or failed
  vma_frames_processed_total                    frames read by jobs that finished `done`
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from starlette.types import ASGIApp, Receive, Scope, Send

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
UNMATCHED = "unmatched"  # one label for every path no route owns, so scanners cannot grow it


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._buckets: dict[tuple[str, str], list[int]] = {}
        self._sums: dict[tuple[str, str], float] = defaultdict(float)
        self._counts: dict[tuple[str, str], int] = defaultdict(int)
        self._jobs: dict[str, int] = {"queued": 0, "done": 0, "failed": 0}
        self._frames = 0

    def observe_request(self, method: str, path: str, status: int, seconds: float) -> None:
        key = (method, path)
        with self._lock:
            self._requests[(method, path, status)] += 1
            counts = self._buckets.setdefault(key, [0] * len(BUCKETS))
            for i, upper in enumerate(BUCKETS):
                if seconds <= upper:
                    counts[i] += 1
            self._sums[key] += seconds
            self._counts[key] += 1

    def job(self, status: str) -> None:
        with self._lock:
            self._jobs[status] += 1

    def frames(self, count: int) -> None:
        with self._lock:
            self._frames += count

    def render(self) -> str:
        with self._lock:
            lines = [
                "# HELP vma_http_requests_total HTTP requests answered.",
                "# TYPE vma_http_requests_total counter",
            ]
            for (method, path, status), n in sorted(self._requests.items()):
                labels = f'method="{method}",path="{path}",status="{status}"'
                lines.append(f"vma_http_requests_total{{{labels}}} {n}")
            lines += [
                "# HELP vma_http_request_duration_seconds HTTP request latency.",
                "# TYPE vma_http_request_duration_seconds histogram",
            ]
            for method, path in sorted(self._buckets):
                labels = f'method="{method}",path="{path}"'
                for upper, n in zip(BUCKETS, self._buckets[(method, path)], strict=True):
                    lines.append(
                        f'vma_http_request_duration_seconds_bucket{{{labels},le="{upper}"}} {n}'
                    )
                total = self._counts[(method, path)]
                lines.append(
                    f'vma_http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {total}'
                )
                lines.append(
                    f"vma_http_request_duration_seconds_sum{{{labels}}} "
                    f"{self._sums[(method, path)]:.6f}"
                )
                lines.append(f"vma_http_request_duration_seconds_count{{{labels}}} {total}")
            lines += [
                "# HELP vma_jobs_total Jobs by status reached.",
                "# TYPE vma_jobs_total counter",
            ]
            lines += [f'vma_jobs_total{{status="{s}"}} {n}' for s, n in sorted(self._jobs.items())]
            lines += [
                "# HELP vma_frames_processed_total Frames read by jobs that finished done.",
                "# TYPE vma_frames_processed_total counter",
                f"vma_frames_processed_total {self._frames}",
            ]
        return "\n".join(lines) + "\n"


METRICS = Metrics()


class MetricsMiddleware:
    """Count each HTTP request and time it, labelled by the matched route template."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = 500  # what a crash before the response starts looks like to the client

        async def capture(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            # The router stores the matched route in the scope while it handles the request.
            route = scope.get("route")
            path = getattr(route, "path", None) or UNMATCHED
            METRICS.observe_request(scope["method"], path, status, time.perf_counter() - started)
