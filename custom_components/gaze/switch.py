"""Making a camera private, roaming between presets, following people."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
    set_up(entry, "switch", GazeSwitch, async_add_entities)


class GazeSwitch(GazeEntity, SwitchEntity):
    """A switch."""

    @property
    def is_on(self) -> bool | None:
        """As GAZE says."""
        return None if self.value is None else self.value == "ON"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch it on."""
        await self.command(self.config.get("payload_on", "ON"))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch it off."""
        await self.command(self.config.get("payload_off", "OFF"))
