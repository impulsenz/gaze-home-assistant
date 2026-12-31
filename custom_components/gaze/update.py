"""Says when there is a newer GAZE. (It is installed in GAZE, which shows what is new first.)"""

from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import GazeConfigEntry, GazeCoordinator
from .entity import server_device

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add it."""
    async_add_entities([GazeUpdate(entry.runtime_data)])


class GazeUpdate(CoordinatorEntity[GazeCoordinator], UpdateEntity):
    """The version of GAZE, and the newest."""

    _attr_has_entity_name = True
    _attr_translation_key = "gaze"
    _attr_title = "GAZE"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_release_url = "https://github.com/impulsenz/Gaze/releases"

    def __init__(self, server: GazeCoordinator) -> None:
        """Set it up."""
        super().__init__(server)
        self._attr_unique_id = f"{server.config_entry.entry_id}_update"
        self._attr_device_info = server_device(server)

    @property
    def installed_version(self) -> str:
        """The one that runs."""
        return self.coordinator.data.version

    @property
    def latest_version(self) -> str:
        """The newest that GAZE knows of."""
        return self.coordinator.data.newer or self.coordinator.data.version
