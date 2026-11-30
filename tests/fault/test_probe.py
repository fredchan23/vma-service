"""Container-kill probe (slice 0).

Proves that a test can stop and restart a container with the Docker CLI and observe the effect
reliably, on a laptop and on CI. The real fault-injection scenarios (slice 4) build on this.
"""

import httpx
import pytest
from helpers import compose, wait_until

HEALTH_TIMEOUT_S = 60


def _unreachable(url: str) -> bool:
    try:
        httpx.get(f"{url}/health", timeout=2.0)
    except httpx.TransportError:
        return True
    return False


def _healthy(url: str) -> bool:
    return httpx.get(f"{url}/health", timeout=2.0).status_code == 200


@pytest.fixture
def event_store_restored(store_url):
    """Whatever the test does, leave the event store running and healthy for the next test."""
    yield
    compose("start", "event-store")
    wait_until(
        lambda: _healthy(store_url),
        timeout_s=HEALTH_TIMEOUT_S,
        description="event store healthy again",
    )


@pytest.mark.req("REQ-OPS-01")
@pytest.mark.timeout(120)
def test_stopping_the_event_store_makes_it_unreachable_and_it_recovers(
    analytics_url, store_url, event_store_restored
):
    assert _healthy(store_url), "precondition: event store healthy before the kill"

    compose("stop", "event-store")

    wait_until(
        lambda: _unreachable(store_url),
        timeout_s=HEALTH_TIMEOUT_S,
        description="event store unreachable after stop",
    )
    # The analytics service reports its own liveness and database reachability only, so an
    # event store outage must not turn its health check red.
    assert _healthy(analytics_url)

    compose("start", "event-store")

    wait_until(
        lambda: _healthy(store_url),
        timeout_s=HEALTH_TIMEOUT_S,
        description="event store healthy after restart",
    )
