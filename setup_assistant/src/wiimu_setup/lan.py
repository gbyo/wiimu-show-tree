"""Find and check trees on the local network.

Nothing here changes a tree's lights except ``say_hello``, which the user
triggers explicitly.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import ipaddress
import logging
import re

_LOGGER = logging.getLogger(__name__)

LIGHTING_PORT = 48899
WEB_PORT = 80
TELNET_PORT = 23
RAOP_TYPE = "_raop._tcp.local."
FACTORY_HOST = "10.10.10.254"
_RAOP_NAME = re.compile(r"^([0-9A-Fa-f]{12})@(.*WiiMu_AP_[0-9A-Za-z]{2,8}.*)$", re.IGNORECASE)


@dataclass
class FoundTree:
    """A WiiMu device seen on the network."""

    name: str
    address: str
    device_id: str

    def as_dict(self) -> dict[str, str]:
        """Serialize for the UI."""
        return {"name": self.name, "address": self.address, "id": self.device_id}


async def tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    """Return True if a TCP connection opens (closed immediately)."""
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, TimeoutError):
        return False
    writer.close()
    return True


class _Ack(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.ok = asyncio.Event()

    def datagram_received(self, data: bytes, addr) -> None:
        if data.strip(b" \t\r\n\x00") == b"OK":
            self.ok.set()

    def error_received(self, exc: Exception) -> None:
        pass


async def send_light_command(
    host: str,
    command: bytes,
    *,
    port: int = LIGHTING_PORT,
    attempts: int = 3,
    timeout: float = 2.0,
) -> bool:
    """Send a lighting command and return True when the tree says ``OK``."""
    loop = asyncio.get_running_loop()
    try:
        transport, proto = await loop.create_datagram_endpoint(
            _Ack, remote_addr=(host, port)
        )
    except OSError:
        return False
    try:
        for _ in range(attempts):
            transport.sendto(command)
            try:
                await asyncio.wait_for(proto.ok.wait(), timeout)
                return True
            except TimeoutError:
                continue
        return False
    finally:
        transport.close()


async def say_hello(host: str, *, port: int = LIGHTING_PORT) -> bool:
    """Turn the lights on (user-triggered confirmation that the tree responds)."""
    return await send_light_command(host, b"FFAA MODE START BB", port=port)


async def discover(timeout: float = 4.0) -> list[FoundTree]:
    """Browse mDNS for WiiMu AirPlay advertisements.

    A ``WiiMu_AP_`` name means a WiiMu module, which is *probably* but not
    certainly a Show Tree; the UI says so.
    """
    try:
        from zeroconf import IPVersion, ServiceStateChange
        from zeroconf.asyncio import (
            AsyncServiceBrowser,
            AsyncServiceInfo,
            AsyncZeroconf,
        )
    except ImportError:  # pragma: no cover - zeroconf is a dependency
        return []

    names: set[str] = set()

    def handler(zeroconf, service_type, name, state_change) -> None:
        if state_change is not ServiceStateChange.Removed and _RAOP_NAME.match(
            name.removesuffix("." + RAOP_TYPE)
        ):
            names.add(name)

    try:
        aiozc = AsyncZeroconf(ip_version=IPVersion.V4Only)
    except OSError:
        _LOGGER.debug("mDNS is not available on this computer")
        return []
    found: list[FoundTree] = []
    try:
        browser = AsyncServiceBrowser(aiozc.zeroconf, [RAOP_TYPE], handlers=[handler])
        await asyncio.sleep(timeout)
        await browser.async_cancel()
        for name in sorted(names):
            info = AsyncServiceInfo(RAOP_TYPE, name)
            if not await info.async_request(aiozc.zeroconf, 1500):
                continue
            address = await select_lan_address(info.parsed_addresses())
            if address is None:
                continue
            match = _RAOP_NAME.match(name.removesuffix("." + RAOP_TYPE))
            assert match
            found.append(
                FoundTree(name=match.group(2), address=address, device_id=match.group(1).lower())
            )
    finally:
        await aiozc.async_close()
    return found


async def select_lan_address(addresses: list[str]) -> str | None:
    """Choose a reachable LAN address; the factory IP is never a LAN candidate."""
    candidates = sorted({address for address in addresses if _is_ipv4(address)})
    reachable = await asyncio.gather(*(tcp_open(address, WEB_PORT) for address in candidates))
    return next((address for address, ok in zip(candidates, reachable, strict=True) if ok), None)


def _is_ipv4(address: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return not (
        address == FACTORY_HOST or ip.is_unspecified or ip.is_multicast
        or ip.is_loopback or ip.is_link_local or ip == ipaddress.IPv4Address("255.255.255.255")
    )
