"""Identify Show Trees from their AirPlay (RAOP) advertisement.

Verified: the tested WiiMu-A02 tree advertises ``_raop._tcp`` with an
instance name containing its factory SSID, ``WiiMu_AP_XXXX``.

Convention (AirPlay, not WiiMu-specific): RAOP instance names have the form
``<12 hex digits>@<friendly name>``. The hex prefix is stable per device and
is used here as an opaque identifier. It is not exposed as a MAC address in
the device registry because that mapping has not been verified on the tree.

A ``WiiMu_AP_`` name only shows that the device is built on a WiiMu module.
WiiMu modules were also used in ordinary speakers, so a match is treated as a
*candidate* that the user must confirm.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import ipaddress
import logging
import re

from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

RAOP_TYPE = "_raop._tcp.local."
_RAOP_NAME = re.compile(r"^(?P<id>[0-9A-Fa-f]{12})@(?P<name>.+)$")
_WIIMU_AP = re.compile(r"WiiMu_AP_[0-9A-Za-z]{2,8}", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RaopIdentity:
    """Identity parsed from a RAOP instance name."""

    device_id: str
    """Lowercase 12-hex-digit identifier from the instance-name prefix."""
    friendly_name: str
    """Name after the ``@``, for example ``WiiMu_AP_1A2B``."""
    wiimu_ssid: str | None
    """The embedded factory SSID, when present."""

    @property
    def is_wiimu(self) -> bool:
        """Return True when the name carries a WiiMu factory SSID."""
        return self.wiimu_ssid is not None


def parse_raop_name(name: str) -> RaopIdentity | None:
    """Parse a RAOP service or instance name.

    Accepts either the bare instance (``0123456789AB@WiiMu_AP_1A2B``) or the
    full service name (``...@WiiMu_AP_1A2B._raop._tcp.local.``).
    """
    if name.lower().endswith("." + RAOP_TYPE):
        name = name[: -len(RAOP_TYPE) - 1]
    match = _RAOP_NAME.match(name)
    if not match:
        return None
    friendly = match.group("name").strip()
    ssid_match = _WIIMU_AP.search(friendly)
    return RaopIdentity(
        device_id=match.group("id").lower(),
        friendly_name=friendly,
        wiimu_ssid=ssid_match.group(0) if ssid_match else None,
    )


def usable_ipv4(address: str) -> bool:
    """Return True for an IPv4 address Home Assistant can send UDP to."""
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return not (
        ip.is_unspecified
        or ip.is_multicast
        or ip.is_loopback
        or ip.is_link_local
        or ip == ipaddress.IPv4Address("255.255.255.255")
    )


async def async_lookup_raop_identity(
    hass: HomeAssistant, host: str, browse_seconds: float = 3.0
) -> RaopIdentity | None:
    """Look for a WiiMu RAOP advertisement from ``host`` on the local network.

    Used for trees added by IP address, so they get the same stable
    identifier as discovered trees. Returns ``None`` if nothing matches,
    which is normal when mDNS does not cross VLANs.
    """
    if not usable_ipv4(host):
        return None
    try:
        aiozc = await zeroconf.async_get_async_instance(hass)
    except Exception:
        _LOGGER.debug("Zeroconf is not available for identity lookup")
        return None

    from zeroconf import ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

    names: set[str] = set()

    def _on_change(
        zeroconf: object, service_type: str, name: str, state_change: ServiceStateChange
    ) -> None:
        if state_change is not ServiceStateChange.Removed:
            names.add(name)

    browser = AsyncServiceBrowser(
        aiozc.zeroconf, [RAOP_TYPE], handlers=[_on_change]
    )
    try:
        await asyncio.sleep(browse_seconds)
    finally:
        await browser.async_cancel()

    for name in sorted(names):
        identity = parse_raop_name(name)
        if identity is None or not identity.is_wiimu:
            continue
        info = AsyncServiceInfo(RAOP_TYPE, name)
        if not await info.async_request(aiozc.zeroconf, 1500):
            continue
        if host in info.parsed_addresses():
            return identity
    return None
