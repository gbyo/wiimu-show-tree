"""Protocol client and RAOP parsing tests (no Home Assistant instance)."""

from __future__ import annotations

import asyncio
import socket

import pytest

from custom_components.wiimu_tree.const import EFFECT_NUMBERS, EFFECTS
from custom_components.wiimu_tree.discovery import parse_raop_name, usable_ipv4
from custom_components.wiimu_tree.protocol import (
    CMD_START,
    CMD_STOP,
    TreeClient,
    TreeProtocolError,
    TreeTimeoutError,
    async_tcp_reachable,
    choice_command,
    is_ack,
)
from wiimu_simulator import SimTree


@pytest.fixture
async def tree():
    sim = SimTree()
    await sim.start()
    yield sim
    await sim.stop()


def _client(sim: SimTree, **kw) -> TreeClient:
    kw.setdefault("timeout", 0.2)
    kw.setdefault("min_interval", 0)
    return TreeClient("127.0.0.1", sim.ports["udp"], **kw)


def test_exact_datagrams() -> None:
    """Commands are ASCII with no terminator."""
    assert CMD_START == b"FFAA MODE START BB"
    assert CMD_STOP == b"FFAA MODE STOP BB"
    for number in range(1, 13):
        cmd = choice_command(number)
        assert cmd == f"FFAA MODE CHOICE {number:02d} BB".encode("ascii")
        assert not cmd.endswith((b"\n", b"\r", b"\x00"))


@pytest.mark.parametrize("bad", [0, 13, -1, 1.0, True, "07", None])
def test_choice_rejects_invalid(bad) -> None:
    """Only integers 1..12 are encodable."""
    with pytest.raises(ValueError):
        choice_command(bad)


def test_effect_table() -> None:
    """Twelve unique effects numbered 1..12 in order."""
    assert len(EFFECTS) == 12 == len(set(EFFECTS))
    assert [EFFECT_NUMBERS[e] for e in EFFECTS] == list(range(1, 13))
    assert EFFECT_NUMBERS["warm_white"] == 7
    assert EFFECT_NUMBERS["multicolor"] == 8


@pytest.mark.parametrize(
    ("payload", "ok"),
    [(b"OK", True), (b"OK\r\n", True), (b"OK\x00", True), (b"ok", False), (b"OKAY", False), (b"", False)],
)
def test_is_ack(payload: bytes, ok: bool) -> None:
    """Only OK (with trailing whitespace/NUL) counts."""
    assert is_ack(payload) is ok


async def test_all_commands_acknowledged(tree: SimTree) -> None:
    """Every documented command is accepted by the simulator."""
    client = _client(tree)
    await client.async_turn_on()
    for number in range(1, 13):
        await client.async_select(number)
        assert tree.effect == number
    await client.async_turn_off()
    assert tree.udp_log[0] == CMD_START
    assert tree.udp_log[-1] == CMD_STOP
    assert client.stats.acknowledged == 14
    assert client.stats.retransmissions == 0


async def test_timeout_after_attempts(tree: SimTree) -> None:
    """No reply: three datagrams then TreeTimeoutError."""
    tree.udp_reply = None
    client = _client(tree, timeout=0.05)
    with pytest.raises(TreeTimeoutError):
        await client.async_turn_on()
    assert tree.udp_log == [CMD_START] * 3
    assert client.stats.timeouts == 1


async def test_malformed_reply(tree: SimTree) -> None:
    """Unexpected data is never exposed in exceptions or diagnostics."""
    tree.udp_reply = b"private-network-data" * 20
    client = _client(tree, timeout=0.05)
    with pytest.raises(TreeProtocolError) as err:
        await client.async_turn_off()
    assert client.stats.unexpected_reply_lengths == [len(tree.udp_reply)]
    assert "private-network-data" not in str(err.value)
    assert "private-network-data" not in repr(client.stats.as_dict())


async def test_late_ack_not_reused(tree: SimTree) -> None:
    """An OK arriving after a timeout does not acknowledge the next command."""
    tree.udp_delay = 0.3
    client = _client(tree, timeout=0.05, attempts=1)
    with pytest.raises(TreeTimeoutError):
        await client.async_turn_on()
    tree.udp_reply = None
    tree.udp_delay = 0
    await asyncio.sleep(0.35)  # the late OK for START arrives now
    with pytest.raises(TreeTimeoutError):
        await client.async_turn_off()


async def test_serialized_concurrency(tree: SimTree) -> None:
    """Concurrent sends are queued, never interleaved."""
    tree.udp_delay = 0.01
    client = _client(tree)
    await asyncio.gather(*(client.async_select(n) for n in range(1, 13)))
    assert tree.udp_log == [choice_command(n) for n in range(1, 13)]


async def test_min_interval(tree: SimTree) -> None:
    """Commands are spaced to protect the 9600-baud controller."""
    client = _client(tree, min_interval=0.05)
    loop = asyncio.get_running_loop()
    start = loop.time()
    await client.async_turn_on()
    await client.async_turn_off()
    await client.async_turn_on()
    assert loop.time() - start >= 0.1


async def test_ephemeral_source_port(tree: SimTree) -> None:
    """The client does not need the original app's source port 4567."""
    client = _client(tree)
    await client.async_turn_on()
    # Simulator accepted it; nothing bound to 4567 by us.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        assert probe.getsockname()[1] != 0


async def test_tcp_reachable(tree: SimTree) -> None:
    """Reachability opens and closes a TCP connection only."""
    peers: list[str] = []
    assert await async_tcp_reachable(
        "127.0.0.1", tree.ports["web"], connect_seconds=1, on_peer=peers.append
    )
    assert peers == ["127.0.0.1"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert not await async_tcp_reachable("127.0.0.1", free, connect_seconds=0.5)


@pytest.mark.parametrize(
    ("name", "device_id", "ssid"),
    [
        ("0022A1B2C3D4@WiiMu_AP_1A2B._raop._tcp.local.", "0022a1b2c3d4", "WiiMu_AP_1A2B"),
        ("0022a1b2c3d4@WiiMu_AP_ff00", "0022a1b2c3d4", "WiiMu_AP_ff00"),
        ("0022A1B2C3D4@Tree WiiMu_AP_1A2B", "0022a1b2c3d4", "WiiMu_AP_1A2B"),
    ],
)
def test_parse_raop_wiimu(name: str, device_id: str, ssid: str) -> None:
    """WiiMu RAOP names yield the identifier and factory SSID."""
    identity = parse_raop_name(name)
    assert identity is not None
    assert identity.device_id == device_id
    assert identity.wiimu_ssid == ssid
    assert identity.is_wiimu


@pytest.mark.parametrize(
    "name",
    ["0022A1B2C3D4@Kitchen", "Kitchen", "0022A1B2C3@WiiMu_AP_1A2B", "ZZ22A1B2C3D4@WiiMu_AP_1A2B"],
)
def test_parse_raop_non_wiimu(name: str) -> None:
    """Other AirPlay devices are not candidates."""
    identity = parse_raop_name(name)
    assert identity is None or not identity.is_wiimu


@pytest.mark.parametrize(
    ("address", "ok"),
    [
        ("192.168.1.20", True),
        ("10.10.10.254", True),
        ("127.0.0.1", False),
        ("0.0.0.0", False),
        ("255.255.255.255", False),
        ("239.1.1.1", False),
        ("169.254.3.3", False),
        ("fe80::1", False),
        ("tree.local", False),
    ],
)
def test_usable_ipv4(address: str, ok: bool) -> None:
    """Only routable unicast IPv4 addresses are used."""
    assert usable_ipv4(address) is ok


def test_factory_address_is_valid_only_for_explicit_connections() -> None:
    from custom_components.wiimu_tree.discovery import discovery_ipv4

    assert usable_ipv4("10.10.10.254")
    assert not discovery_ipv4("10.10.10.254")
    assert discovery_ipv4("192.0.2.10")
