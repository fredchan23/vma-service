"""HTML for the upload and results pages: pure functions, no third-party imports (REQ-UI-01 to 05).

Plain Python and `html.escape`; no template engine, so the approved stack stays unchanged. Every
dynamic value goes through `esc`, including ones that look safe (the failure code, filenames).
Elements carry `data-testid` so the Playwright tests do not depend on wording or layout.
Kept apart from the route so the unit tests can import it without the web stack.
"""

from html import escape
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import JobStatus

REFRESH_SECONDS = 2

CSS = """
body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.4rem} code{background:#f0f2f4;padding:.1em .3em;border-radius:3px}
.badge{display:inline-block;padding:.1em .6em;border-radius:1em;font-weight:600}
.queued,.processing{background:#fff3cd}.done{background:#d4edda}.failed{background:#f8d7da}
.error{border-left:4px solid #c0392b;padding:.5rem 1rem;background:#fdf1f0}
table{border-collapse:collapse;width:100%}
th,td{border:1px solid #d0d7de;padding:.3rem .6rem;text-align:right}
th{background:#f6f8fa}dd{margin:0}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem}
progress{width:100%;height:1.2rem}
form label{display:block;margin:.8rem 0 .2rem;font-weight:600}
button{margin-top:1rem;padding:.4rem 1.2rem;font:inherit}
"""

NAV = '<p><a href="/ui" data-testid="upload-another">Upload another clip</a></p>'

# Posts the form to the public API and shows its answer. The server does all the validation, so
# the page shows the real error code. Messages go in through textContent, never innerHTML.
UPLOAD_SCRIPT = """
const form = document.getElementById("upload-form");
const button = document.getElementById("submit");
const box = document.getElementById("upload-error");
function fail(text) { box.textContent = text; box.hidden = false; button.disabled = false; }
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  box.hidden = true;
  button.disabled = true;
  try {
    const response = await fetch("/v1/jobs", { method: "POST", body: new FormData(form) });
    const body = await response.json().catch(() => null);
    if (response.status === 202 && body && body.job_id) {
      window.location.href = "/ui/jobs/" + encodeURIComponent(body.job_id);
      return;
    }
    const error = body && body.error;
    fail(error ? error.code + ": " + error.message
                     : "Upload failed (HTTP " + response.status + ").");
  } catch (_) {
    fail("Could not reach the service.");
  }
});
"""


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def page(title: str, body: str, *, refresh: bool = False) -> str:
    meta = f'<meta http-equiv="refresh" content="{REFRESH_SECONDS}">' if refresh else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{esc(title)}</title>{meta}"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


GUIDE = """
<section data-testid="guide">
<h2>How to use this page</h2>
<h3>Input</h3>
<ul>
<li><strong>Video:</strong> MP4 (H.264) or AVI (MJPEG), up to 1080p, up to 60 seconds and
50 MB (the default size limit).</li>
<li><strong>Sensitivity:</strong> how small or faint a movement counts as motion.
<em>low</em> reports only large, clear movement; <em>medium</em> (default) is the balanced
setting; <em>high</em> also reports small or subtle movement, so it finds more events.</li>
</ul>
<h3>What happens</h3>
<ol>
<li>Press <strong>Analyse</strong>. The clip is checked and, if accepted, you are taken to the
job page.</li>
<li>The job page shows the status (queued, processing, done or failed) and a progress bar of
frames analysed. It refreshes itself every couple of seconds.</li>
<li>When the status is <em>done</em>, the page lists the motion events found.</li>
</ol>
<h3>Reading the result</h3>
<ul>
<li>Each event is one continuous stretch of motion. <em>Start frame</em> and <em>End frame</em>
count from 0; <em>Start ms</em> and <em>End ms</em> are the same moments in milliseconds
from the start of the clip.</li>
<li><em>x, y, w, h</em> is the box (in pixels, from the top-left corner) that contains all the
movement in that event.</li>
<li>"No motion was detected" means the clip was analysed but nothing passed the chosen
sensitivity. Try <em>high</em>.</li>
<li><em>failed</em> shows a code, for example DECODE_ERROR when the file is damaged part-way
through.</li>
<li>If the clip is rejected up front, this page stays open and shows the reason, for example
UNSUPPORTED_FORMAT or FILE_TOO_LARGE.</li>
</ul>
</section>
"""


def render_upload() -> str:
    """The upload form (REQ-UI-04)."""
    options = "".join(
        f'<option value="{name}"{" selected" if name == "medium" else ""}>{name}</option>'
        for name in ("low", "medium", "high")
    )
    body = (
        "<h1>Upload a clip</h1>"
        '<form id="upload-form">'
        '<label for="file">Video (MP4 H.264 or AVI MJPEG)</label>'
        '<input id="file" type="file" name="file" data-testid="file">'
        '<label for="sensitivity">Sensitivity</label>'
        f'<select id="sensitivity" name="sensitivity" data-testid="sensitivity">{options}</select>'
        '<br><button id="submit" type="submit" data-testid="submit">Analyse</button>'
        "</form>"
        '<div id="upload-error" class="error" data-testid="upload-error" role="alert" hidden></div>'
        f"{GUIDE}"
        f"<script>{UPLOAD_SCRIPT}</script>"
    )
    return page("Upload a clip", body)


def progress(job: "JobStatus", frame_count: int | None) -> str:
    """Progress bar for a queued or processing job (REQ-UI-05).

    Without a known total (queued, or the header gave none) the bar is indeterminate.
    """
    if job.status == "processing" and frame_count:
        done = min(job.frames_processed, frame_count)
        return (
            f'<progress data-testid="progress" value="{esc(done)}" max="{esc(frame_count)}">'
            "</progress>"
            f'<p data-testid="progress-text">{esc(done)} of {esc(frame_count)} frames</p>'
        )
    return '<progress data-testid="progress"></progress>'


def details(job: "JobStatus") -> str:
    rows = [("Job", f"<code>{esc(job.job_id)}</code>"), ("Sensitivity", esc(job.sensitivity))]
    if job.width and job.height:
        rows.append(("Video", f"{esc(job.width)}×{esc(job.height)} at {esc(job.fps)} fps"))
    frames = f'<span data-testid="frames">{esc(job.frames_processed)}</span>'
    rows.append(("Frames processed", frames))
    items = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows)
    return f"<dl>{items}</dl>"


def events_table(events: list[dict], total: int) -> str:
    if not events:
        return '<p data-testid="no-events">No motion was detected in this clip.</p>'
    head = "".join(
        f"<th>{name}</th>"
        for name in ("#", "Start frame", "End frame", "Start ms", "End ms", "x", "y", "w", "h")
    )
    rows = []
    for index, event in enumerate(events, start=1):
        box = event["bbox"]
        cells = (
            index,
            event["start_frame"],
            event["end_frame"],
            event["start_ms"],
            event["end_ms"],
            box["x"],
            box["y"],
            box["w"],
            box["h"],
        )
        rows.append(
            '<tr data-testid="event-row">' + "".join(f"<td>{esc(c)}</td>" for c in cells) + "</tr>"
        )
    note = ""
    if total > len(events):
        note = f'<p data-testid="events-truncated">Showing the first {len(events)} of {total}.</p>'
    return (
        f'<h2>Events (<span data-testid="event-count">{esc(total)}</span>)</h2>'
        f'<table data-testid="events"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>{note}"
    )


def render_job(
    job: "JobStatus",
    events: list[dict] | None = None,
    total: int = 0,
    frame_count: int | None = None,
) -> str:
    """The page for one job; `events` is only given for a done job."""
    badge = f'<span class="badge {esc(job.status)}" data-testid="status">{esc(job.status)}</span>'
    body = f"<h1>Job result {badge}</h1>{details(job)}"
    if job.status == "failed":
        body += (
            '<div class="error" data-testid="error"><strong>The job failed.</strong> '
            f'Failure code: <code data-testid="failure-code">{esc(job.failure_code)}</code></div>'
        )
    elif job.status in ("queued", "processing"):
        body += progress(job, frame_count)
        body += '<p data-testid="in-progress">Working on it. This page refreshes itself.</p>'
    else:
        body += events_table(events or [], total)
    body += NAV
    return page(f"Job {job.job_id}", body, refresh=job.status in ("queued", "processing"))


def render_message(title: str, message: str, testid: str) -> str:
    body = f'<h1>{esc(title)}</h1><p data-testid="{testid}">{esc(message)}</p>{NAV}'
    return page(title, body)
