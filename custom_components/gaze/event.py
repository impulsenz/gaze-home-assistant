"""A camera's alerts, for automations: what was seen is in the attributes."""

from __future__ import annotations

import json

from homeassistant.components.event import EventEntity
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
    set_up(entry, "event", GazeEvent, async_add_entities)


class GazeEvent(GazeEntity, EventEntity):
    """The alerts of a camera."""

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it."""
        super().describe(what)
        self._attr_event_types = what.config["event_types"]

    async def async_added_to_hass(self) -> None:
        """Follow the alerts."""
        # (Not the values as the others do: each one is news, also one like the last.)
        self.async_on_remove(self.link.on(self.config["state_topic"], self._alert))

    # (The last alert's, as Home Assistant keeps them.)
    extra_state_attributes = None

    @callback
    def _alert(self) -> None:
        alert = json.loads(self.link.values[self.config["state_topic"]])
        if (kind := alert.pop("event_type", None)) in self.event_types:
            self._trigger_event(kind, alert)
            self.async_write_ha_state()
