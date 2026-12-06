"""Effect selector for the Show Tree.

The light entity already exposes the effects. This separate selector exists
because HomeKit Bridge and some voice assistants do not expose light effect
lists, but do expose select entities.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TreeConfigEntry
from .const import EFFECTS
from .entity import TreeEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TreeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the effect selector."""
    async_add_entities([TreeEffectSelect(entry)])


class TreeEffectSelect(TreeEntity, SelectEntity):
    """Choose one of the twelve effects (turns the lights on)."""

    _attr_translation_key = "effect"
    _attr_options = list(EFFECTS)

    def __init__(self, entry: TreeConfigEntry) -> None:
        """Initialize."""
        super().__init__(entry, "effect")

    @property
    def current_option(self) -> str | None:
        """Return the assumed effect, or ``None`` when unknown or off."""
        if self._device.is_on is False:
            return None
        return self._device.effect

    async def async_select_option(self, option: str) -> None:
        """Turn the lights on with the chosen effect."""
        await self._async_command(self._device.async_turn_on(option))
