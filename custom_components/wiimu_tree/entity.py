"""Shared entity base for the WiiMu Show Tree integration."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.const import CONF_HOST
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import TreeConfigEntry, device_key
from .const import DOMAIN, MANUFACTURER, MODEL
from .device import TreeDevice
from .protocol import TreeConnectionError, TreeError, TreeProtocolError


class TreeEntity(Entity):
    """Base entity bound to one tree."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # The tree cannot report its state; Home Assistant shows separate on
    # and off controls for assumed-state entities.
    _attr_assumed_state = True

    def __init__(self, entry: TreeConfigEntry, key: str) -> None:
        """Initialize."""
        self._device: TreeDevice = entry.runtime_data
        base = device_key(entry)
        self._attr_unique_id = f"{base}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, base)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )

    @property
    def available(self) -> bool:
        """Return whether the tree answered recently."""
        return self._device.available

    async def async_added_to_hass(self) -> None:
        """Subscribe to state changes of the shared device model."""
        await super().async_added_to_hass()
        self.async_on_remove(self._device.async_add_listener(self.async_write_ha_state))

    async def _async_command(self, command: Awaitable[None]) -> None:
        """Run a command and translate failures for the user."""
        try:
            await command
        except TreeProtocolError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="unexpected_reply"
            ) from err
        except TreeConnectionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="connection_failed"
            ) from err
        except TreeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_acknowledgement"
            ) from err
