"""Fixtures for Setup Assistant tests.

Run with ``pytest tests/assistant -p no:homeassistant``: these tests need no
Home Assistant and use real sockets on 127.0.0.1 only.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest

from wiimu_setup.provision import Provisioner, Timing
from wiimu_simulator import SimNetwork, SimTree

HOME = SimNetwork(
    "HomeNet", "correct-horse-9", channel=6, bssid="02:00:00:00:00:01", signal=82
)
IOT = SimNetwork(
    "Tree-IoT", "p@ss w0rd'\"$`\\!*;", channel=11, bssid="02:00:00:00:00:02", signal=64
)
SPACES = SimNetwork(
    "Smith Family WiFi", "password123", channel=1, bssid="02:00:00:00:00:03", signal=50
)
OPEN = SimNetwork(
    "CoffeeShop", "", channel=6, bssid="02:00:00:00:00:04", security="NONE", signal=30
)

FAST = Timing(
    connect=2,
    command=3,
    survey_wait=0.15,
    association=3,
    channel_fallback_after=1,
    dhcp=2,
    dhcp_renew_after=0.4,
    poll=0.05,
    reconnect=3,
)


@pytest.fixture
async def tree() -> AsyncGenerator[SimTree]:
    """A simulated tree on localhost with fast timings."""
    sim = SimTree(
        networks=[HOME, IOT, SPACES, OPEN],
        survey_time=0.05,
        assoc_delay=0.1,
        dhcp_delay=0.1,
        boot_delay=0.1,
    )
    await sim.start()
    yield sim
    await sim.stop()


@pytest.fixture
async def prov(tree: SimTree) -> AsyncGenerator[Provisioner]:
    """A connected provisioner."""
    p = Provisioner("127.0.0.1", tree.ports["telnet"], timing=FAST)
    await p.connect()
    yield p
    await p.close()
