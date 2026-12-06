"""WiiMu Show Tree: local control for Holiday Living Show Tree Christmas trees."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    CONF_CHECK_REACHABILITY,
    CONF_REAPPLY_EFFECT,
    DEFAULT_CHECK_REACHABILITY,
    DEFAULT_REAPPLY_EFFECT,
    DOMAIN,
)
from .device import TreeDevice
from .recovery import RecoveryMonitor

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.LIGHT, Platform.SELECT, Platform.BINARY_SENSOR, Platform.SENSOR
]

type TreeConfigEntry = ConfigEntry[TreeDevice]


def device_key(entry: ConfigEntry) -> str:
    """Return the identifier used for the device and entity unique IDs.

    Trees found through discovery (or matched by mDNS during manual setup)
    have a stable identifier from their AirPlay advertisement. Trees added by
    address with no advertisement fall back to the config entry ID.
    """
    return entry.unique_id or entry.entry_id


async def async_setup_entry(hass: HomeAssistant, entry: TreeConfigEntry) -> bool:
    """Set up a tree from a config entry."""
    _async_migrate_identifiers(hass, entry)

    recovery = RecoveryMonitor(hass, entry)
    device = TreeDevice(
        hass,
        entry.data[CONF_HOST],
        reapply_effect=entry.options.get(CONF_REAPPLY_EFFECT, DEFAULT_REAPPLY_EFFECT),
        check_reachability=entry.options.get(
            CONF_CHECK_REACHABILITY, DEFAULT_CHECK_REACHABILITY
        ),
        after_probe=recovery.after_probe,
        on_connected=recovery.connected,
    )
    # Setup deliberately sends no lighting command: the tree has no state
    # query, and switching lights on just because Home Assistant restarted
    # would be surprising. An unreachable tree is reported by the
    # reachability check rather than by failing setup, because the module
    # can take over a minute to rejoin Wi-Fi after a power cut.
    entry.runtime_data = device
    # Seed connectivity before publishing entities; this bounded TCP check
    # does not switch the lights on or prevent setup when the tree is offline.
    if device.check_reachability:
        await device.async_check_reachability()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    device.async_start()
    entry.async_on_unload(device.async_stop)
    entry.async_on_unload(recovery.stop)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TreeConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: TreeConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def _async_migrate_identifiers(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Move registry IDs from the entry ID to a stable ID once one is known.

    A tree added by address gets a stable identifier later if it is
    discovered. Keep its entities and history when that happens.
    """
    if entry.unique_id is None or entry.unique_id == entry.entry_id:
        return
    old, new = entry.entry_id, entry.unique_id

    ent_reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.unique_id.startswith(f"{old}_"):
            new_unique_id = f"{new}_{ent.unique_id[len(old) + 1 :]}"
            if ent_reg.async_get_entity_id(ent.domain, DOMAIN, new_unique_id):
                continue
            ent_reg.async_update_entity(ent.entity_id, new_unique_id=new_unique_id)

    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    if any((DOMAIN, new) in device.identifiers for device in devices):
        return
    for device in devices:
        if (DOMAIN, old) in device.identifiers:
            dev_reg.async_update_device(device.id, new_identifiers={(DOMAIN, new)})
