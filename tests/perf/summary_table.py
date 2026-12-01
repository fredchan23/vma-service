"""Turn reports/perf-summary.json (written by the Locust run) into a short Markdown table.

python tests/perf/summary_table.py [path]     prints Markdown; used for the job summary
"""

import json
import sys
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent.parent / "reports" / "perf-summary.json"


def table(summary: dict) -> str:
    lines = [
        f"**{summary['users']} concurrent users, {summary['run_seconds']} s run:** "
        f"{summary['jobs_finished']} jobs finished, {summary['jobs_failed']} failed, "
        f"{summary['request_failures']} failed requests of {summary['requests']}.",
        "",
        f"Throughput: {summary['jobs_per_minute']} jobs/min, {summary['frames_per_second']} "
        f"frames/s. Slowest API call (95th percentile): {summary['api_p95_ms']} ms.",
        "",
        "| Clip | Jobs | Median (s) | 95th pct (s) | Max (s) | Clip length (s) "
        "| Real-time factor |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, c in summary["per_clip"].items():
        lines.append(
            f"| {label} | {c['jobs']} | {c['median_s']} | {c['p95_s']} | {c['max_s']} | "
            f"{c['clip_seconds']} | {c['realtime_factor']}x |"
        )
    lines += ["", "Real-time factor is clip length divided by median job time; above 1x means "
              "the job finished faster than the clip plays."]  # fmt: skip
    return "\n".join(lines)


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    print(table(json.loads(path.read_text(encoding="utf-8"))))
