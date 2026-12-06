"""Native diagnostic connectivity entity."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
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
    """Add connectivity diagnostics."""
    async_add_entities([TreeConnectivity(entry)])


class TreeConnectivity(TreeEntity, BinarySensorEntity):
    """Report observed connectivity, independently of the assumed light state."""

    _attr_translation_key = "connectivity"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_assumed_state = False

    def __init__(self, entry: TreeConfigEntry) -> None:
        super().__init__(entry, "connectivity")

    @property
    def available(self) -> bool:
        """There is no periodic observation when reachability checks are disabled."""
        return self._device.check_reachability

    @property
    def is_on(self) -> bool | None:
        """Unknown until a successful command or reachability observation."""
        return self._device.connectivity
