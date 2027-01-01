"""GAZE's alerts on phones, through the Home Assistant app: with the picture, and live video a tap away.

Once an alert is over, its video comes into the same notification, without a sound.

Which alerts, how often and in which mode is decided in GAZE (Settings → Notifications).
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from datetime import timedelta
import logging
import secrets
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import slugify

from .api import GazeAuthError, GazeError, GazeForbidden, GazeNotFound
from .const import CONF_PHONES
from .dashboard import PATH, has_page, page_of

if TYPE_CHECKING:
    from .coordinator import GazeCoordinator

_LOGGER = logging.getLogger(__name__)
NOTIFY = "notify"
APP = "mobile_app_"
CLEARED = "mobile_app_notification_cleared"
# GAZE has an alert's video when that is over and recorded: asked for every so many seconds,
# and so many times (20 minutes).
ASK_EVERY = 15
ASK_TIMES = 80


class Pictures:
    """The last notifications' pictures or videos, each under a name that can't be guessed."""

    def __init__(self, keep: int) -> None:
        """None yet."""
        self._keep = keep
        self._all: OrderedDict[str, bytes] = OrderedDict()

    def add(self, picture: bytes, ending: str = "") -> str:
        """Keep one."""
        name = secrets.token_urlsafe(16) + ending
        self._all[name] = picture
        while len(self._all) > self._keep:
            self._all.popitem(last=False)
        return name

    def get(self, name: str) -> bytes | None:
        """One of them."""
        return self._all.get(name)


@callback
def phones(hass: HomeAssistant) -> dict[str, str]:
    """The phones and tablets with the app: service → name."""
    return {
        s: s.removeprefix(APP).replace("_", " ").capitalize()
        for s in sorted(hass.services.async_services_for_domain(NOTIFY))
        if s.startswith(APP)
    }


def _address(hass: HomeAssistant, server: GazeCoordinator, name: str) -> str:
    """Where a phone fetches it, for a day."""
    return async_sign_path(
        hass,
        f"/api/gaze/{server.config_entry.entry_id}/notice/{name}",
        timedelta(days=1),
        use_content_user=True,
    )


def message(
    hass: HomeAssistant, server: GazeCoordinator, notice: dict[str, Any]
) -> dict[str, Any]:
    """The notification, for iPhones and Android phones alike: each takes what it knows."""
    camera = notice.get("camera") or ""
    page = page_of(hass, server, camera)
    urgent = bool(notice.get("urgent"))
    data: dict[str, Any] = {
        # Tapped: that camera, live.
        "url": page,
        "clickAction": page,
        # (GAZE's own name for the alert: more of the same alert replaces it.)
        "tag": notice.get("tag") or "gaze",
        "group": "GAZE",
        "channel": "GAZE",
        # Android: at once, also while the phone sleeps.
        "ttl": 0,
        "priority": "high",
        "push": {"interruption-level": "time-sensitive" if urgent else "active"},
    }
    if picture := notice.get("picture"):
        name = server.pictures.add(base64.b64decode(picture))
        data["image"] = _address(hass, server, name)
    if entity_id := server.camera_entity(camera):
        # iPhone: held down, it shows the live video in the notification itself.
        data["entity_id"] = entity_id
        data["actions"] = [{"action": "URI", "title": "Watch live", "uri": page}]
    if str(url := notice.get("url") or "").startswith(("https://", "http://")):
        data.setdefault("actions", []).append(
            {"action": "URI", "title": "Open in GAZE", "uri": url}
        )
    return {"title": notice["title"], "message": notice["message"], "data": data}


def with_video(
    hass: HomeAssistant, server: GazeCoordinator, text: dict[str, Any], video: bytes
) -> dict[str, Any]:
    """The same notification, now with the alert's video: it takes the first one's place, silently."""
    address = _address(hass, server, server.videos.add(video, ".mp4"))
    data = {
        **text["data"],
        # Android shows it as moving pictures, an iPhone plays it.
        "video": address,
        "attachment": {"url": address, "content-type": "mpeg4"},
        # Android: no sound, whatever the phone does with the first.
        "alert_once": True,
        "channel": "GAZE video",
        "importance": "low",
        "push": {"interruption-level": "passive", "sound": "none"},
    }
    # (An iPhone would show the camera live instead.)
    data.pop("entity_id", None)
    if has_page(hass):
        play = f"/{PATH}/alerts?play={quote(data['tag'], safe='~')}"
        data["actions"] = [
            {"action": "URI", "title": "Play video", "uri": play},
            *data.get("actions", []),
        ]
    return {**text, "data": data}


async def tell(
    hass: HomeAssistant, server: GazeCoordinator, notice: dict[str, Any]
) -> None:
    """Send it to each phone chosen, and the alert's video when there is one."""
    chosen = server.config_entry.options.get(CONF_PHONES, [])
    if not chosen:
        return
    text = message(hass, server, notice)
    await _send(hass, chosen, text)
    tag = text["data"]["tag"]
    if "~" not in tag:
        return
    if before := server.waiting.pop(tag, None):
        before.cancel()
    task = server.config_entry.async_create_background_task(
        hass, _follow(hass, server, chosen, text), f"GAZE video {tag}"
    )
    server.waiting[tag] = task

    @callback
    def over(task: asyncio.Task[None]) -> None:
        if server.waiting.get(tag) is task:
            del server.waiting[tag]

    task.add_done_callback(over)


async def _follow(
    hass: HomeAssistant,
    server: GazeCoordinator,
    chosen: list[str],
    text: dict[str, Any],
) -> None:
    """Wait for the alert's video, and send it to those who still have the notification."""
    tag = text["data"]["tag"]
    away: set[str | None] = set()

    @callback
    def cleared(event: Event) -> None:
        if event.data.get("tag") == tag:
            away.add(event.context.user_id)

    stop = hass.bus.async_listen(CLEARED, cleared)
    try:
        video = await _video(server, *tag.split("~", 1))
    finally:
        stop()
    left = [p for p in chosen if _owner(hass, p) not in away] if away else chosen
    if video and left:
        await _send(hass, left, with_video(hass, server, text, video))


async def _video(server: GazeCoordinator, camera: str, alert: str) -> bytes | None:
    for _ in range(ASK_TIMES):
        await asyncio.sleep(ASK_EVERY)
        try:
            return await server.client.phone_video(camera, alert)
        except (GazeNotFound, GazeForbidden, GazeAuthError) as err:
            # (GAZE is older than 1.0.76, or has no recording of it.)
            _LOGGER.debug("No video for the notification: %s", err)
            return None
        except GazeError as err:
            _LOGGER.debug("No video for the notification yet: %s", err)
    return None


@callback
def _owner(hass: HomeAssistant, phone: str) -> str | None:
    """Whose phone it is."""
    for entry in hass.config_entries.async_entries("mobile_app"):
        if slugify(f"{APP}{entry.data.get('device_name')}") == phone:
            return entry.data.get("user_id")
    return ""


async def _send(hass: HomeAssistant, chosen: list[str], text: dict[str, Any]) -> None:
    for phone in chosen:
        if not hass.services.has_service(NOTIFY, phone):
            _LOGGER.warning(
                "%s isn't there any more: choose the phones again under Configure",
                phone,
            )
            continue
        try:
            await hass.services.async_call(NOTIFY, phone, text)
        except HomeAssistantError as err:
            _LOGGER.warning("Not sent to %s: %s", phone, err)
