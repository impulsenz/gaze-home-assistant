"""The GAZE page in the sidebar, and the cards for dashboards.

The page is an ordinary dashboard that fills itself (`www/gaze.js`). So Home Assistant's own editor
changes it: ⋮ → Edit dashboard → Take control.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.frontend import (
    add_extra_js_url,
    async_register_built_in_panel,
    async_remove_panel,
)
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .api import GazeAuthError, GazeError, GazeForbidden, part
from .const import (
    CONF_GRID_QUALITY,
    CONF_OPEN_QUALITY,
    CONF_SHOW,
    CONF_SIDEBAR,
    DEFAULTS,
    DOMAIN,
)

if TYPE_CHECKING:
    from .coordinator import GazeCoordinator

_LOGGER = logging.getLogger(__name__)
FRONTEND, LOVELACE = "frontend", "lovelace"
PATH = "gaze"
SCRIPT = "/gaze_static/gaze.js"
FILL_ITSELF = {"strategy": {"type": "custom:gaze"}}


async def async_set_up(hass: HomeAssistant) -> None:
    """The cards, and what they ask."""
    websocket_api.async_register_command(hass, ws_dashboard)
    websocket_api.async_register_command(hass, ws_alerts)
    websocket_api.async_register_command(hass, ws_boxes)
    # (Home Assistant without its web page, as in tests.)
    if FRONTEND not in hass.config.components:
        return
    file = Path(__file__).parent / "www" / "gaze.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(SCRIPT, str(file), True)]
    )
    version = (await async_get_integration(hass, DOMAIN)).version
    add_extra_js_url(hass, f"{SCRIPT}?v={version}")


def servers(hass: HomeAssistant) -> list[GazeCoordinator]:
    """Those that are connected."""
    return [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]


def option(server: GazeCoordinator, name: str) -> Any:
    """What was chosen under "Configure"."""
    return server.config_entry.options.get(name, DEFAULTS[name])


async def async_show_page(hass: HomeAssistant) -> None:
    """Have the page in the sidebar, or not, as is chosen."""
    if FRONTEND not in hass.config.components or LOVELACE not in hass.data:
        return
    entries = hass.config_entries.async_entries(DOMAIN, include_disabled=False)
    wanted = any(e.options.get(CONF_SIDEBAR, True) for e in entries)
    boards = hass.data[LOVELACE].dashboards
    if (PATH in boards) == wanted:
        return
    if not wanted:
        # (Only what this made: what was changed on it is kept for next time.)
        if boards.pop(PATH, None):
            async_remove_panel(hass, PATH)
        return
    board = _board(hass)
    if (await board.async_get_info())["mode"] == "auto-gen":
        await board.async_save(FILL_ITSELF)
    boards[PATH] = board
    async_register_built_in_panel(
        hass,
        LOVELACE,
        sidebar_title="GAZE",
        sidebar_icon="mdi:cctv",
        frontend_url_path=PATH,
        config={"mode": "storage"},
    )


def _board(hass: HomeAssistant) -> Any:
    from homeassistant.components.lovelace.dashboard import (  # noqa: PLC0415
        LovelaceStorage,
    )

    return LovelaceStorage(hass, {"id": PATH, "url_path": PATH})


async def async_forget_page(hass: HomeAssistant) -> None:
    """The last GAZE was removed: nothing of it stays."""
    if LOVELACE not in hass.data:
        return
    if hass.data[LOVELACE].dashboards.pop(PATH, None):
        async_remove_panel(hass, PATH)
    await _board(hass).async_delete()


@callback
def device_of(
    hass: HomeAssistant, server: GazeCoordinator, camera: str
) -> dr.DeviceEntry | None:
    """A camera's device in Home Assistant."""
    registry, entry_id = dr.async_get(hass), server.config_entry.entry_id
    its = (DOMAIN, f"{entry_id}_{camera}")
    if hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier(its, entry_id)
    return registry.async_get_device({its})


@callback
def has_page(hass: HomeAssistant) -> bool:
    """Is the page in the sidebar?"""
    return LOVELACE in hass.data and PATH in hass.data[LOVELACE].dashboards


@callback
def page_of(hass: HomeAssistant, server: GazeCoordinator, camera: str) -> str:
    """Where a camera is live: its page under GAZE in the sidebar, else its window."""
    device = device_of(hass, server, camera)
    if has_page(hass):
        return f"/{PATH}/{device.id}" if device and camera else f"/{PATH}"
    entity_id = server.camera_entity(camera)
    return f"/lovelace?more-info-entity-id={quote(entity_id)}" if entity_id else "/"


def _part(entry: er.RegistryEntry, config: dict[str, Any], camera: str) -> str:
    """Where on the page it belongs."""
    key = entry.unique_id.rsplit("|", 1)[-1]
    if not camera:
        return "system"
    if str(config.get("state_topic", "")).endswith("/stats"):
        return "statistics"
    if key.startswith("ptz_"):
        return "move"
    if entry.domain in ("siren", "switch", "text", "select"):
        return "control"
    if entry.domain in ("image", "event", "button"):
        return entry.domain
    if entry.entity_category:
        return "about"
    return "count" if key.endswith("_count") else "state"


def _shape(cam: dict[str, Any]) -> list[int] | None:
    """The picture's width and height, upright."""
    main = (cam.get("info") or {}).get("main") or {}
    size = [main.get("width"), main.get("height")]
    if not all(isinstance(x, int) and x > 0 for x in size):
        return None
    return size[::-1] if (cam.get("rotate") or 0) % 180 == 90 else size


@callback
def describe(hass: HomeAssistant, server: GazeCoordinator) -> dict[str, Any]:
    """What one GAZE has, for the page and the cards: by entity."""
    entry_id = server.config_entry.entry_id
    registry = er.async_get(hass)
    entities: dict[str, list[dict[str, str]]] = {}
    for uid, what in server.link.described.items():
        entity_id = registry.async_get_entity_id(what.kind, DOMAIN, uid)
        entry = entity_id and registry.async_get(entity_id)
        if not entry or entry.disabled_by or entry.hidden_by:
            continue
        entities.setdefault(what.camera, []).append(
            {
                "entity": entry.entity_id,
                "name": entry.name or what.config["name"],
                "key": what.key,
                "part": _part(entry, what.config, what.camera),
            }
        )
    cameras = []
    for id_, cam in server.data.cameras.items():
        device = device_of(hass, server, id_)
        sd = server.camera_entity(id_, True)
        hd = server.camera_entity(id_) or sd
        cameras.append(
            {
                "id": id_,
                "name": (device and device.name_by_user) or cam["name"],
                "path": device.id if device else f"camera-{id_}",
                # (One without video is shown too, and why: never left out without a word.)
                "without": server.without_video(id_),
                "hd": hd,
                "sd": sd or hd,
                "shape": _shape(cam),
                "entities": entities.get(id_, []),
            }
        )
    update = registry.async_get_entity_id("update", DOMAIN, f"{entry_id}_update")
    return {
        "id": entry_id,
        "name": server.data.name,
        "cameras": cameras,
        "missing": server.missing,
        "tiles": server.data.tiles,
        "groups": [{"id": id_, **g} for id_, g in server.data.groups.items()],
        "entities": entities.get("", []),
        "update": update,
        "grid_quality": option(server, CONF_GRID_QUALITY),
        "open_quality": option(server, CONF_OPEN_QUALITY),
        "show": option(server, CONF_SHOW),
    }


@websocket_api.websocket_command({vol.Required("type"): "gaze/dashboard"})
@callback
def ws_dashboard(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """What there is to show."""
    connection.send_result(
        msg["id"],
        {
            "page": has_page(hass),
            "servers": [describe(hass, s) for s in servers(hass)],
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "gaze/alerts",
        vol.Optional("camera", default=""): str,
        vol.Optional("limit", default=24): vol.All(int, vol.Range(min=1, max=200)),
    }
)
@websocket_api.async_response
async def ws_alerts(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """The newest alerts, with addresses of their pictures and videos that work for a day."""
    found = []
    now = dt_util.utcnow()
    for server in servers(hass):
        if msg["camera"] and msg["camera"] not in server.data.cameras:
            continue
        try:
            items = await server.client.alerts(
                msg["camera"], now - timedelta(days=30), now, msg["limit"]
            )
        except GazeError as err:
            _LOGGER.debug("No alerts: %s", err)
            continue
        found += [_alert(hass, server, i) for i in items if i.get("play")]
    found.sort(key=lambda a: a["start"], reverse=True)
    connection.send_result(msg["id"], found[: msg["limit"]])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "gaze/boxes",
        vol.Required("server"): str,
        vol.Required("cameras"): [str],
    }
)
@websocket_api.async_response
async def ws_boxes(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """The AI's boxes now, to draw on live video."""
    server = next(
        (s for s in servers(hass) if s.config_entry.entry_id == msg["server"]), None
    )
    try:
        found = await server.client.boxes(msg["cameras"]) if server else {}
    except (GazeForbidden, GazeAuthError):
        connection.send_error(msg["id"], "too_old", "AI boxes need GAZE 1.0.77")
    except GazeError as err:
        connection.send_error(msg["id"], "no_answer", str(err))
    else:
        connection.send_result(msg["id"], found)


def _alert(
    hass: HomeAssistant, server: GazeCoordinator, item: dict[str, Any]
) -> dict[str, Any]:
    alert, camera = item["event"], part(item["camera"])
    start = datetime.fromisoformat(item["start"])
    base = f"/api/gaze/{server.config_entry.entry_id}"

    def signed(path: str) -> str:
        return async_sign_path(hass, path, timedelta(days=1), use_content_user=True)

    thumb = alert.get("thumb")
    video = f"{base}/video/{camera}/{int(start.timestamp())}/{part(alert['id'])}"
    return {
        "id": f"{item['camera']}~{alert['id']}",
        "camera": item["camera_name"],
        "start": start.isoformat(),
        "seen": [x["label"] for x in alert.get("labels", []) if x["label"] != "event"],
        "faces": [f["name"] for f in alert.get("faces") or [] if f.get("name")],
        "picture": thumb and signed(f"{base}/picture/{camera}/{part(thumb)}"),
        "video": signed(video),
        # As the camera sent it, for a browser that plays that: nothing to convert.
        "original": None
        if server.is_h264(item["camera"])
        else signed(f"{video}?original=1"),
    }
