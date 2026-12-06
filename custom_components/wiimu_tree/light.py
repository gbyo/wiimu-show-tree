"""Light entity for the Show Tree: on/off and the twelve built-in effects."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TreeConfigEntry
from .const import EFFECTS
from .entity import TreeEntity

# Commands to one tree are serialized by its client; let Home Assistant run
# service calls without an extra platform-wide limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TreeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the tree's light."""
    async_add_entities([TreeLight(entry)])


class TreeLight(TreeEntity, LightEntity, RestoreEntity):
    """The tree's lights.

    State is the last acknowledged command. There is no brightness or colour
    control: the firmware only exposes power and twelve preset effects.
    """

    _attr_name = None
    _attr_translation_key = "tree"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = list(EFFECTS)

    def __init__(self, entry: TreeConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "light")

    @property
    def is_on(self) -> bool | None:
        """Return the assumed power state; ``None`` when unknown."""
        return self._device.is_on

    @property
    def effect(self) -> str | None:
        """Return the assumed effect; ``None`` when unknown."""
        return self._device.effect

    async def async_added_to_hass(self) -> None:
        """Restore the last assumed state without sending any command."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is None:
            return
        is_on = {STATE_ON: True, STATE_OFF: False}.get(last.state)
        self._device.async_restore(is_on, last.attributes.get(ATTR_EFFECT))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on, optionally selecting an effect."""
        await self._async_command(self._device.async_turn_on(kwargs.get(ATTR_EFFECT)))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self._async_command(self._device.async_turn_off())
