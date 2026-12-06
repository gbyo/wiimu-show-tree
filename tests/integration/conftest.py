"""Fixtures for the Home Assistant integration tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import pytest_socket

from custom_components.wiimu_tree import protocol
from custom_components.wiimu_tree.const import DOMAIN
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from wiimu_simulator import SimTree

TREE_HOST = "192.0.2.10"  # TEST-NET-1, never a real tree
TREE_HOST_2 = "192.0.2.11"
RAOP_ID = "0022a1b2c3d4"
RAOP_ID_2 = "0022a1b2c3d5"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components/ in every test."""


@pytest.fixture(autouse=True)
def allow_localhost_sockets() -> None:
    """Allow sockets, but only to 127.0.0.1, so the simulator can run."""
    pytest_socket.enable_socket()
    pytest_socket.socket_allow_hosts(["127.0.0.1"], allow_unix_socket=True)


@pytest.fixture(autouse=True)
def mock_zeroconf_all(mock_async_zeroconf: object) -> None:
    """The manifest depends on zeroconf; never touch the real network."""


@pytest.fixture
async def sims() -> AsyncGenerator[dict[str, SimTree]]:
    """Two simulated trees, keyed by the address Home Assistant uses."""
    trees = {TREE_HOST: SimTree(), TREE_HOST_2: SimTree(ssid_suffix="9F9F")}
    for tree in trees.values():
        await tree.start()
    yield trees
    for tree in trees.values():
        await tree.stop()


@pytest.fixture
def sim(sims: dict[str, SimTree]) -> SimTree:
    """The first simulated tree."""
    return sims[TREE_HOST]


@pytest.fixture(autouse=True)
def route_to_sims(
    request: pytest.FixtureRequest,
) -> Generator[None]:
    """Send UDP for test addresses to the simulators on localhost."""
    if "sims" not in request.fixturenames and "sim" not in request.fixturenames:
        yield
        return
    trees: dict[str, SimTree] = request.getfixturevalue("sims")
    real_client = protocol.TreeClient

    def factory(host: str, *args, **kwargs) -> protocol.TreeClient:
        tree = trees.get(host)
        port = tree.ports["udp"] if tree else 9  # discard port: nothing answers
        kwargs.setdefault("timeout", 0.2)
        kwargs.setdefault("min_interval", 0)
        client = real_client("127.0.0.1", port, **kwargs)
        return client

    with (
        patch("custom_components.wiimu_tree.device.TreeClient", factory),
        patch("custom_components.wiimu_tree.config_flow.TreeClient", factory),
    ):
        yield


@pytest.fixture(autouse=True)
def mock_identity_lookup() -> Generator[AsyncMock]:
    """No mDNS answer unless a test sets one."""
    with patch(
        "custom_components.wiimu_tree.config_flow.async_lookup_raop_identity",
        AsyncMock(return_value=None),
    ) as mock:
        yield mock


@pytest.fixture(autouse=True)
def mock_recovery_discovery() -> Generator[AsyncMock]:
    """Recovery never browses the real network in tests."""
    with patch(
        "custom_components.wiimu_tree.recovery.async_discover_trees",
        AsyncMock(return_value=[]),
    ) as mock:
        yield mock


@pytest.fixture(autouse=True)
def mock_reachable() -> Generator[AsyncMock]:
    """Reachability probe result (default: reachable)."""
    with patch(
        "custom_components.wiimu_tree.device.async_tcp_reachable",
        AsyncMock(return_value=True),
    ) as mock:
        yield mock


@pytest.fixture
def entry() -> MockConfigEntry:
    """A discovered tree's config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Show Tree (WiiMu_AP_1A2B)",
        unique_id=RAOP_ID,
        data={CONF_HOST: TREE_HOST, "raop_name": "WiiMu_AP_1A2B"},
    )


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree]
) -> MockConfigEntry:
    """Set up the config entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
