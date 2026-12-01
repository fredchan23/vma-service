"""GET /health on both services (REQ-OPS-01), including a database that cannot be used.

The healthy case is also covered by the smoke test. For the unhealthy case this starts a second
copy of each service image with a DATABASE_URL that cannot work; a real "kill Postgres" check
belongs to the fault suite.
"""

import socket
import subprocess
import uuid

import httpx
import pytest
from helpers import wait_until

NETWORK = "vma_default"  # the compose project network, so the copy can reach `postgres`
SERVICES = {
    "analytics": {"image": "vma-analytics", "port": 8000, "role": "analytics_rw"},
    "event-store": {"image": "vma-event-store", "port": 8001, "role": "store_rw"},
}

BAD_URLS = {
    "connection refused": "postgresql://{role}:{role}_dev@127.0.0.1:1/vma",
    "wrong password": "postgresql://{role}:not-the-password@postgres:5432/vma",
    "no such database": "postgresql://{role}:{role}_dev@postgres:5432/does_not_exist",
    "unresolvable host": "postgresql://{role}:{role}_dev@no-such-host.invalid:5432/vma",
}


def free_port() -> int:
    """A port the OS has just confirmed is free on loopback."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_service_copy(service: str, database_url: str) -> tuple[str, int]:
    """Run a throwaway copy of a service image; returns (container name, host port)."""
    spec = SERVICES[service]
    name = f"vma-health-{service}-{uuid.uuid4().hex[:8]}"
    host_port = free_port()
    subprocess.run(
        [
            "docker", "run", "-d", "--rm", "--name", name, "--network", NETWORK,
            "-p", f"127.0.0.1:{host_port}:{spec['port']}",
            "-e", f"DATABASE_URL={database_url}", "-e", "DB_CONNECT_TIMEOUT_S=1",
            spec["image"],
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return name, host_port


def stop_service_copy(name: str) -> None:
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)


@pytest.mark.req("REQ-OPS-01")
@pytest.mark.parametrize("service", ["analytics", "event-store"])
def test_healthy_service_reports_liveness_and_database_status(request, service):
    client = request.getfixturevalue("analytics" if service == "analytics" else "store")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.req("REQ-OPS-01")
@pytest.mark.parametrize("problem", sorted(BAD_URLS))
@pytest.mark.parametrize("service", ["analytics", "event-store"])
def test_unusable_database_makes_health_return_503_in_the_error_format(service, problem):
    url = BAD_URLS[problem].format(role=SERVICES[service]["role"])
    name, port = start_service_copy(service, url)
    try:
        response = wait_until(
            lambda: httpx.get(f"http://127.0.0.1:{port}/health", timeout=5),
            timeout_s=30,
            description=f"{service} copy ({problem}) to answer /health",
        )
    finally:
        stop_service_copy(name)

    assert response.status_code == 503
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert body["error"]["message"]


@pytest.mark.req("REQ-ERR-08")
def test_service_still_starts_when_the_startup_sweep_cannot_reach_the_database():
    """Startup must not crash just because the sweep failed: /health answers 503, not nothing."""
    name, port = start_service_copy(
        "analytics", "postgresql://analytics_rw:analytics_rw_dev@127.0.0.1:1/vma"
    )
    try:
        response = wait_until(
            lambda: httpx.get(f"http://127.0.0.1:{port}/health", timeout=5),
            timeout_s=30,
            description="analytics copy to answer /health",
        )
    finally:
        stop_service_copy(name)
    assert response.status_code == 503


@pytest.mark.req("REQ-FLT-01")
def test_an_unknown_fault_name_stops_the_analytics_container_at_startup():
    """FAULTS=bogus must not start quietly: the container exits non-zero and says why."""
    run = subprocess.run(
        [
            "docker", "run", "--rm", "--network", NETWORK,
            "-e", "DATABASE_URL=postgresql://analytics_rw:analytics_rw_dev@postgres:5432/vma",
            "-e", "FAULTS=bogus",
            "vma-analytics",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )  # fmt: skip
    assert run.returncode != 0
    assert "bogus" in run.stderr
