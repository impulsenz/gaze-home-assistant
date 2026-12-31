"""The picture of each camera's last alert."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import GazeError, part
from .coordinator import GazeConfigEntry
from .entity import GazeEntity, set_up
from .link import Described, GazeLink

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add them."""
    set_up(entry, "image", GazeImage, async_add_entities)


class GazeImage(GazeEntity, ImageEntity):
    """The picture of the last alert."""

    def __init__(self, link: GazeLink, what: Described) -> None:
        """Set it up."""
        ImageEntity.__init__(self, link.hass)
        GazeEntity.__init__(self, link, what)
        self._file: str | None = None
        self._look()

    @callback
    def _look(self) -> None:
        topic = self.config["image_topic"]
        file = self.link.values.get(topic)
        if file and file != self._file:
            self._file = file
            at = dt_util.parse_datetime(self.link.times.get(topic, ""))
            self._attr_image_last_updated = at or dt_util.utcnow()

    @callback
    def _new(self) -> None:
        self._look()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Follow the alerts."""
        await super().async_added_to_hass()
        self.async_on_remove(self.link.on(self.config["image_topic"], self._new))

    async def async_image(self) -> bytes | None:
        """The picture, from GAZE."""
        if not self._file:
            return None
        try:
            return await self.link.server.client.bytes(
                f"/media/{part(self.what.camera)}/events/{part(self._file)}"
            )
        except GazeError:
            return None
