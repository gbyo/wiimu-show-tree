"""Recover a tree's address and manage a native repair for sustained outages."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, WEB_PORT
from .discovery import RaopIdentity, async_discover_trees, discovery_ipv4, usable_ipv4
from .protocol import async_tcp_reachable

# The tree is seasonal. Short outages should never create repair issues.
REPAIR_AFTER = 24 * 60
REDISCOVER_EVERY = 5


def issue_id(entry_id: str) -> str:
    """Return the issue identifier for this config entry."""
    return f"unreachable_{entry_id}"


async def async_reconcile_address(
    hass: HomeAssistant,
    entry: ConfigEntry,
    host: str,
    candidates: list[tuple[str, RaopIdentity]],
    *,
    still_valid: Callable[[], bool] = lambda: True,
) -> bool:
    """Apply a confirmed chain of address moves, or leave every entry intact.

    An occupied target is safe only when its owner is also identified at
    another uniquely advertised, reachable address. A chain may close into
    a swap. Do not move manual entries without a stable identity.
    """
    candidates = [(address, identity) for address, identity in candidates if discovery_ipv4(address)]
    entries = {
        item.entry_id: item
        for item in hass.config_entries.async_entries(DOMAIN)
        if item.source != "ignore"
    }
    snapshot = {
        key: (item.unique_id, item.data.get(CONF_HOST))
        for key, item in entries.items()
    }
    if entry.entry_id not in snapshot or not entry.unique_id:
        return False
    moves: dict[str, str] = {}
    current, target = entry, host
    while True:
        if not current.unique_id or not discovery_ipv4(target):
            return False
        if current.entry_id != entry.entry_id and not usable_ipv4(
            str(current.data.get(CONF_HOST))
        ):
            return False
        matches = {
            address for address, identity in candidates
            if identity.device_id == current.unique_id
        }
        identities = {
            identity.device_id for address, identity in candidates if address == target
        }
        if matches != {target} or identities != {current.unique_id}:
            return False
        if target in moves.values() or not await async_tcp_reachable(target, WEB_PORT):
            return False
        moves[current.entry_id] = target
        owners = [
            key for key, (_, address) in snapshot.items()
            if address == target and key != current.entry_id
        ]
        if len(owners) > 1:
            return False
        if not owners or owners[0] in moves:
            break
        current = entries[owners[0]]
        addresses = {
            address for address, identity in candidates
            if identity.device_id == current.unique_id
        }
        if len(addresses) != 1:
            return False
        target = next(iter(addresses))

    # Revalidate after all awaited probes. Updates occur without yielding,
    # so listeners never observe a half-applied mapping during a reload.
    latest = {
        item.entry_id: (item.unique_id, item.data.get(CONF_HOST))
        for item in hass.config_entries.async_entries(DOMAIN)
        if item.source != "ignore"
    }
    if latest != snapshot or not still_valid():
        return False
    for key, address in moves.items():
        item = entries[key]
        hass.config_entries.async_update_entry(
            item, data={**item.data, CONF_HOST: address}
        )
    return True


class RecoveryMonitor:
    """Rediscover known devices without probing unrelated network addresses."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.active = True
        self._lock = asyncio.Lock()
        self._generation = 0
        self._issue_created = False
        self._reachable_probes = 0
        self._identity_matches = True

    async def async_identity_matches(self, peer: str | None) -> bool:
        """Occasionally check for contradictory mDNS evidence.

        Avoid delaying initial setup or requiring mDNS to be available.
        Absence of an advertisement is not proof that a tree is offline.
        """
        if not self.entry.unique_id or peer is None:
            return True
        self._reachable_probes += 1
        if self._reachable_probes % REDISCOVER_EVERY == 0:
            host = peer
            candidates = [
                (address, identity)
                for address, identity in await async_discover_trees(self.hass)
                if discovery_ipv4(address)
            ]
            same_at_host = any(
                address == host and identity.device_id == self.entry.unique_id
                for address, identity in candidates
            )
            contradictory = any(
                (address == host and identity.device_id != self.entry.unique_id)
                or (address != host and identity.device_id == self.entry.unique_id)
                for address, identity in candidates
            )
            self._identity_matches = same_at_host or not contradictory
        return self._identity_matches

    @callback
    def connected(self) -> None:
        """Clear the issue after a successful check or command."""
        self._generation += 1
        if self._issue_created:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(self.entry.entry_id))
            self._issue_created = False

    @callback
    def stop(self) -> None:
        """Prevent a late discovery result from updating an unloaded entry."""
        self.active = False
        self.connected()

    async def after_probe(self, reachable: bool, missed: int) -> None:
        """Try the same stable identity periodically; only warn after a day."""
        if reachable or missed < 3 or not self.active or self._lock.locked():
            return
        async with self._lock:
            generation = self._generation
            if self.entry.unique_id and (missed == 3 or missed % REDISCOVER_EVERY == 0):
                candidates = await async_discover_trees(self.hass)
                for host, identity in candidates:
                    if identity.device_id != self.entry.unique_id:
                        continue
                    if host == self.entry.data[CONF_HOST]:
                        continue
                    if await async_reconcile_address(
                        self.hass, self.entry, host, candidates,
                        still_valid=lambda: self.active and generation == self._generation,
                    ):
                        self.connected()
                        return
            if (
                self.active
                and generation == self._generation
                and missed >= REPAIR_AFTER
                and not self._issue_created
            ):
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id(self.entry.entry_id),
                    is_fixable=True,
                    is_persistent=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="unreachable",
                    translation_placeholders={"name": self.entry.title},
                    data={"entry_id": self.entry.entry_id},
                )
                self._issue_created = True
