"""Numbers and words: who is there, number plates, learned states, statistics, the computer."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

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
    set_up(entry, "sensor", GazeSensor, async_add_entities)


class GazeSensor(GazeEntity, SensorEntity):
    """A number or a word."""

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it."""
        super().describe(what)
        config = what.config
        self._attr_device_class = known(SensorDeviceClass, config.get("device_class"))
        self._attr_state_class = known(SensorStateClass, config.get("state_class"))
        self._attr_native_unit_of_measurement = config.get("unit_of_measurement")
        self._attr_options = config.get("options")

    @property
    def native_value(self) -> str | int | float | datetime | None:
        """As GAZE says."""
        value = self.value
        if value is None:
            return None
        if self.device_class == SensorDeviceClass.TIMESTAMP:
            return dt_util.parse_datetime(str(value))
        if self.options is not None:
            return value if value in self.options else None
        if self.state_class and isinstance(value, str):
            try:
                return float(value) if "." in value else int(value)
            except ValueError:
                return None
        return value if isinstance(value, int | float) else str(value)[:255]
