"""On or off: motion, what is in the picture, sounds, parcels."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GazeConfigEntry
from .entity import GazeEntity, known, set_up
from .link import Described

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them."""
    set_up(entry, "binary_sensor", GazeBinarySensor, async_add_entities)


class GazeBinarySensor(GazeEntity, BinarySensorEntity):
    """On or off."""

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it."""
        super().describe(what)
        self._attr_device_class = known(
            BinarySensorDeviceClass, what.config.get("device_class")
        )

    @property
    def is_on(self) -> bool | None:
        """As GAZE says."""
        return None if self.value is None else self.value == "ON"
