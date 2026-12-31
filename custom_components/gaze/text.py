"""What a camera's speaker says."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GazeConfigEntry
from .entity import GazeEntity, set_up
from .link import Described

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them."""
    set_up(entry, "text", GazeText, async_add_entities)


class GazeText(GazeEntity, TextEntity):
    """A box for any text."""

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it."""
        super().describe(what)
        self._attr_native_max = what.config.get("max", 255)

    @property
    def native_value(self) -> str | None:
        """What it is saying now."""
        return self.value

    async def async_set_value(self, value: str) -> None:
        """Say it."""
        await self.command(value)
