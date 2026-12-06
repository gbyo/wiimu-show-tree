"""Recover a tree's address and manage a native repair for sustained outages."""

from __future__ import annotations

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, WEB_PORT
from .discovery import async_discover_trees
from .protocol import async_tcp_reachable

# The tree is seasonal. Short outages should never create repair issues.
REPAIR_AFTER = 24 * 60
REDISCOVER_EVERY = 5


def issue_id(entry_id: str) -> str:
    """Return the issue identifier for this config entry."""
    return f"unreachable_{entry_id}"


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

    async def async_identity_matches(self) -> bool:
        """Occasionally check for contradictory mDNS evidence.

        Avoid delaying initial setup or requiring mDNS to be available.
        Absence of an advertisement is not proof that a tree is offline.
        """
        if not self.entry.unique_id:
            return True
        self._reachable_probes += 1
        if self._reachable_probes % REDISCOVER_EVERY == 0:
            host = self.entry.data[CONF_HOST]
            candidates = await async_discover_trees(self.hass)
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
                for host, identity in await async_discover_trees(self.hass):
                    if identity.device_id != self.entry.unique_id:
                        continue
                    if host == self.entry.data[CONF_HOST] or any(
                        other.entry_id != self.entry.entry_id
                        and other.data.get(CONF_HOST) == host
                        for other in self.hass.config_entries.async_entries(DOMAIN)
                    ):
                        continue
                    if not await async_tcp_reachable(host, WEB_PORT):
                        continue
                    if not self.active or generation != self._generation:
                        return
                    self.connected()
                    self.hass.config_entries.async_update_entry(
                        self.entry, data={**self.entry.data, CONF_HOST: host}
                    )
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
