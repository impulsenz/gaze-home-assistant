"""The cameras' sirens."""

from __future__ import annotations

from typing import Any

from homeassistant.components.siren import SirenEntity, SirenEntityFeature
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
    set_up(entry, "siren", GazeSiren, async_add_entities)


class GazeSiren(GazeEntity, SirenEntity):
    """It sounds for the time set in GAZE, or until it is switched off."""

    _attr_supported_features = SirenEntityFeature.TURN_ON | SirenEntityFeature.TURN_OFF

    @property
    def is_on(self) -> bool | None:
        """As GAZE says."""
        return None if self.value is None else self.value == "ON"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Sound it."""
        await self.command("ON")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop it."""
        await self.command("OFF")
