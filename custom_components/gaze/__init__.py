"""GAZE: the cameras of a GAZE server, with live video, and its alerts."""

from __future__ import annotations

from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    CONF_TOKEN,
    CONF_VERIFY_SSL,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from .api import GazeClient
from .const import DOMAIN
from .coordinator import ISSUES, GazeConfigEntry, GazeCoordinator
from .views import PictureView, VideoView

PLATFORMS = [Platform.CAMERA]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """The addresses that alerts' pictures and videos are played from."""
    hass.http.register_view(PictureView)
    hass.http.register_view(VideoView)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GazeConfigEntry) -> bool:
    """Connect to a GAZE server."""
    client = GazeClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_TOKEN],
        entry.data[CONF_VERIFY_SSL],
    )
    coordinator = GazeCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GazeConfigEntry) -> bool:
    """Disconnect from it."""
    for name in ISSUES:
        ir.async_delete_issue(hass, DOMAIN, f"{name}_{entry.entry_id}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: GazeConfigEntry, device: DeviceEntry
) -> bool:
    """A camera that GAZE no longer has can be deleted here."""
    there = {f"{entry.entry_id}_{c}" for c in entry.runtime_data.data.cameras}
    return not any(d == DOMAIN and i in there for d, i in device.identifiers)
