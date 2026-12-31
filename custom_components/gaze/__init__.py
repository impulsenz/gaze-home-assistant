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
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    issue_registry as ir,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from . import dashboard
from .api import GazeClient, GazeError, fingerprint
from .const import CONF_FINGERPRINT, DOMAIN
from .coordinator import DISABLED, ISSUES, LIMITED, GazeConfigEntry, GazeCoordinator
from .entity import server_device
from .link import ISSUE
from .views import NoticeView, PictureView, VideoView

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SIREN,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.UPDATE,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """What there is once, however many GAZE servers are connected."""
    hass.http.register_view(NoticeView)
    hass.http.register_view(PictureView)
    hass.http.register_view(VideoView)
    await dashboard.async_set_up(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GazeConfigEntry) -> bool:
    """Connect to a GAZE server."""
    if not entry.data[CONF_VERIFY_SSL] and CONF_FINGERPRINT not in entry.data:
        # (Connected before the certificate was remembered.)
        try:
            known = await fingerprint(entry.data[CONF_HOST], entry.data[CONF_PORT])
        except GazeError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"error": str(err)},
            ) from err
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_FINGERPRINT: known}
        )
    client = GazeClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_TOKEN],
        entry.data[CONF_VERIFY_SSL],
        entry.data.get(CONF_FINGERPRINT),
    )
    coordinator = GazeCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # (GAZE itself first: its cameras are said to be connected through it.)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **server_device(coordinator)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.link.start()
    entry.async_on_unload(entry.add_update_listener(_changed))
    await dashboard.async_show_page(hass)
    return True


async def _changed(hass: HomeAssistant, entry: GazeConfigEntry) -> None:
    """Something was chosen under "Configure"."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GazeConfigEntry) -> bool:
    """Disconnect from it."""
    for name in (*ISSUES, DISABLED, LIMITED, ISSUE):
        ir.async_delete_issue(hass, DOMAIN, f"{name}_{entry.entry_id}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GazeConfigEntry) -> None:
    """Removed: with the last one goes the page in the sidebar."""
    if not hass.config_entries.async_entries(DOMAIN):
        await dashboard.async_forget_page(hass)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: GazeConfigEntry, device: DeviceEntry
) -> bool:
    """A camera that GAZE no longer has can be deleted here."""
    there = {f"{entry.entry_id}_{c}" for c in entry.runtime_data.data.cameras}
    there.add(entry.entry_id)
    return not any(d == DOMAIN and i in there for d, i in device.identifiers)
