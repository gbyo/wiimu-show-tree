"""Optional address diagnostic entity."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TreeConfigEntry
from .entity import TreeEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TreeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the optional address diagnostic."""
    async_add_entities([TreeAddress(entry)])


class TreeAddress(TreeEntity, SensorEntity):
    """Show the configured host, even while the tree is offline."""

    _attr_translation_key = "address"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_assumed_state = False

    def __init__(self, entry: TreeConfigEntry) -> None:
        super().__init__(entry, "address")
        self._attr_native_value = self._device.host

    @property
    def available(self) -> bool:
        """The configured address remains known while offline."""
        return True
