"""Things to do once: moving a camera, telling GAZE of an event, checking a learned state."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GazeConfigEntry
from .entity import GazeEntity, set_up

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them."""
    set_up(entry, "button", GazeButton, async_add_entities)


class GazeButton(GazeEntity, ButtonEntity):
    """A button."""

    async def async_press(self) -> None:
        """Do it."""
        await self.command(self.config.get("payload_press", "PRESS"))
