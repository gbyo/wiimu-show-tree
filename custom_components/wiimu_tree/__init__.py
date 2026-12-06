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


def device_key(entry: TreeConfigEntry) -> str:
    """Return the identifier used for the device and entity unique IDs.

    Trees found through discovery (or matched by mDNS during manual setup)
    have a stable identifier from their AirPlay advertisement. Trees added by
    address with no advertisement fall back to the config entry ID.
    """
    return entry.runtime_data.registry_key or entry.unique_id or entry.entry_id


async def async_setup_entry(hass: HomeAssistant, entry: TreeConfigEntry) -> bool:
    """Set up a tree from a config entry."""
    registry_key = _async_migrate_identifiers(hass, entry)

    recovery = RecoveryMonitor(hass, entry)
    device = TreeDevice(
        hass,
        entry.data[CONF_HOST],
        reapply_effect=entry.options.get(CONF_REAPPLY_EFFECT, DEFAULT_REAPPLY_EFFECT),
        check_reachability=entry.options.get(
            CONF_CHECK_REACHABILITY, DEFAULT_CHECK_REACHABILITY
        ),
        registry_key=registry_key,
        identity_matches=recovery.async_identity_matches,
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
def _async_migrate_identifiers(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """Adopt a stable ID without losing existing registry entries.

    Preflight collisions before changing any registry record. If a target
    already belongs to a different device/entity, keep the original IDs.
    """
    old, new = entry.entry_id, entry.unique_id
    if new is None or new == old:
        return old

    ent_reg = er.async_get(hass)
    changes = []
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.unique_id.startswith(f"{old}_"):
            new_unique_id = f"{new}_{ent.unique_id[len(old) + 1 :]}"
            existing = ent_reg.async_get_entity_id(ent.domain, DOMAIN, new_unique_id)
            if existing is not None and existing != ent.entity_id:
                return old
            changes.append((ent.entity_id, new_unique_id))

    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    old_devices = [device for device in devices if (DOMAIN, old) in device.identifiers]
    if old_devices:
        # Newer HA versions allow several registry devices to have the
        # same identifier. Older versions have a globally unique lookup.
        if hasattr(dev_reg, "async_get_devices"):
            targets = dev_reg.async_get_devices(identifiers={(DOMAIN, new)})
        else:
            target = dev_reg.async_get_device(identifiers={(DOMAIN, new)})
            targets = [target] if target is not None else []
        if any(
            device.id != target.id for device in old_devices for target in targets
        ):
            return old

    for entity_id, unique_id in changes:
        ent_reg.async_update_entity(entity_id, new_unique_id=unique_id)
    for device in old_devices:
        dev_reg.async_update_device(
            device.id,
            new_identifiers=(device.identifiers - {(DOMAIN, old)}) | {(DOMAIN, new)},
        )
    return new
