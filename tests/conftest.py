"""Shared fixtures and traceability hooks.

Traceability: every test carries @pytest.mark.req("REQ-XXX-NN"). Collection fails if a test has
no ID or uses an ID that does not exist in docs/spec/SPEC.md, and the HTML report shows the IDs
in a Requirement column.
"""

import os
import re
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "docs" / "spec" / "SPEC.md"
REQ_ID = re.compile(r"\bREQ-[A-Z]+-\d{2}\b")

# Tests under these directories get the matching marker automatically, so `-m` selection works
# without repeating the marker in every file.
DIR_MARKERS = {"fault": "fault", "perf": "perf", "ui": "ui"}


def _spec_requirement_ids() -> set[str]:
    return set(REQ_ID.findall(SPEC_PATH.read_text(encoding="utf-8")))


# --------------------------------------------------------------------------- traceability


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    known = _spec_requirement_ids()
    problems: list[str] = []

    for item in items:
        parts = Path(str(item.fspath)).relative_to(REPO_ROOT).parts
        if len(parts) > 1 and parts[1] in DIR_MARKERS:
            item.add_marker(getattr(pytest.mark, DIR_MARKERS[parts[1]]))

        ids = [arg for m in item.iter_markers("req") for arg in m.args]
        if not ids:
            problems.append(f"{item.nodeid}: missing @pytest.mark.req(...)")
        for req_id in ids:
            if req_id not in known:
                problems.append(f"{item.nodeid}: unknown requirement ID {req_id!r}")

    if problems:
        raise pytest.UsageError(
            "Requirement traceability check failed:\n  " + "\n  ".join(problems)
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    report.req_ids = [arg for m in item.iter_markers("req") for arg in m.args]


def pytest_html_results_table_header(cells: list) -> None:
    cells.insert(2, "<th>Requirement</th>")


def pytest_html_results_table_row(report, cells: list) -> None:
    cells.insert(2, f"<td>{', '.join(getattr(report, 'req_ids', []))}</td>")


# --------------------------------------------------------------------------- fixtures


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


# 127.0.0.1, not "localhost": Compose publishes the ports on IPv4 loopback only, and on Windows
# "localhost" tries IPv6 first, which added about 2 s to every new connection.
@pytest.fixture(scope="session")
def analytics_url() -> str:
    return os.environ.get("ANALYTICS_URL", "http://127.0.0.1:8000")


@pytest.fixture(scope="session")
def store_url() -> str:
    return os.environ.get("STORE_URL", "http://127.0.0.1:8001")


@pytest.fixture(scope="session")
def analytics(analytics_url: str):
    with httpx.Client(base_url=analytics_url, timeout=10.0) as client:
        yield client


@pytest.fixture(scope="session")
def store(store_url: str):
    with httpx.Client(base_url=store_url, timeout=10.0) as client:
        yield client


def _db_url(role: str, password: str) -> str:
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "5432")
    return f"postgresql://{role}:{password}@{host}:{port}/vma"


@pytest.fixture(scope="session")
def db_url_for():
    """Build a Postgres URL for one of the fixture roles (fixed development passwords)."""
    return lambda role, password: _db_url(role, password)


@pytest.fixture(scope="session")
def db():
    """Read-only connection as test_ro, for SQL validation. Autocommit so each query is fresh."""
    import psycopg

    with psycopg.connect(_db_url("test_ro", "test_ro_dev"), autocommit=True) as conn:
        yield conn


@pytest.fixture(scope="session")
def run_clip(analytics):
    """Upload a committed clip once per (clip, sensitivity), wait for it, and cache the outcome.

    Shared by the API and SQL tests so each clip is only processed once per session.
    """
    from helpers import upload, wait_for_job

    cache: dict[tuple[str, str], dict] = {}

    def run(clip_file: str, sensitivity: str) -> dict:
        key = (clip_file, sensitivity)
        if key not in cache:
            response = upload(analytics, clip_file, sensitivity)
            assert response.status_code == 202, response.text
            job_id = response.json()["job_id"]
            job = wait_for_job(analytics, job_id, timeout_s=60)
            events: list[dict] = []
            if job["status"] == "done":
                body = analytics.get(f"/v1/jobs/{job_id}/events", params={"limit": 500}).json()
                events = body["events"]
            cache[key] = {"job_id": job_id, "job": job, "events": events}
        return cache[key]

    return run
