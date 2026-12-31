"""GAZE's alerts on phones, through the Home Assistant app: with the picture, and live video a tap away.

Which alerts, how often and in which mode is decided in GAZE (Settings → Notifications).
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from datetime import timedelta
import logging
import secrets
from typing import TYPE_CHECKING, Any

from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_PHONES
from .dashboard import page_of

if TYPE_CHECKING:
    from .coordinator import GazeCoordinator

_LOGGER = logging.getLogger(__name__)
NOTIFY = "notify"
APP = "mobile_app_"
# Pictures kept for phones to fetch: the last ones.
KEEP = 30


class Pictures:
    """The last notifications' pictures, each under a name that can't be guessed."""

    def __init__(self) -> None:
        """None yet."""
        self._all: OrderedDict[str, bytes] = OrderedDict()

    def add(self, picture: bytes) -> str:
        """Keep one."""
        name = secrets.token_urlsafe(16)
        self._all[name] = picture
        while len(self._all) > KEEP:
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
        data["image"] = async_sign_path(
            hass,
            f"/api/gaze/{server.config_entry.entry_id}/notice/{name}",
            timedelta(days=1),
            use_content_user=True,
        )
    if entity_id := server.camera_entity(camera):
        # iPhone: held down, it shows the live video in the notification itself.
        data["entity_id"] = entity_id
        data["actions"] = [{"action": "URI", "title": "Watch live", "uri": page}]
    if str(url := notice.get("url") or "").startswith(("https://", "http://")):
        data.setdefault("actions", []).append(
            {"action": "URI", "title": "Open in GAZE", "uri": url}
        )
    return {"title": notice["title"], "message": notice["message"], "data": data}


async def tell(
    hass: HomeAssistant, server: GazeCoordinator, notice: dict[str, Any]
) -> None:
    """Send it to each phone chosen."""
    chosen = server.config_entry.options.get(CONF_PHONES, [])
    if not chosen:
        return
    text = message(hass, server, notice)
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
