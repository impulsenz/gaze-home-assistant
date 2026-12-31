"""Lists: Home / Away / Night, a camera's presets, the ready phrases."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    set_up(entry, "select", GazeSelect, async_add_entities)


class GazeSelect(GazeEntity, SelectEntity):
    """A list to choose from."""

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it."""
        super().describe(what)
        self._attr_options = what.config["options"]
        if what.key == "mode":
            self._attr_translation_key = "mode"

    @property
    def current_option(self) -> str | None:
        """As GAZE says."""
        return self.value if self.value in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Choose it."""
        await self.command(option)
