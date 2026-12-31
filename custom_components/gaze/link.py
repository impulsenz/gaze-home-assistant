"""What GAZE tells by itself, the moment it changes: everything but the cameras' video.

GAZE describes what it has (`entities`), sends each value when it changes, and does what it is
told. So whatever a newer GAZE brings appears here without a change to this integration.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import logging
import re
from typing import TYPE_CHECKING, Any

import aiohttp

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .api import GazeAuthError, GazeError, GazeForbidden, GazeNotFound
from .const import CONF_PHONES, DOMAIN, LINK_SINCE
from .phones import tell

if TYPE_CHECKING:
    from .coordinator import GazeCoordinator
    from .entity import GazeEntity

_LOGGER = logging.getLogger(__name__)
# How long to wait before trying again: a moment at first, then longer.
PAUSES = (2, 5, 10, 30, 60)
# What only an update of GAZE, or another token, changes.
LONG_PAUSE = 300
ISSUE = "needs_update"


@dataclass(frozen=True)
class Described:
    """Something GAZE has, as it describes it."""

    kind: str
    # The camera it belongs to ("": GAZE itself).
    camera: str
    # What it is, whatever it is called: "motion", "siren".
    key: str
    config: dict[str, Any] = field(hash=False)


class GazeLink:
    """The open line to one GAZE server."""

    def __init__(self, hass: HomeAssistant, server: GazeCoordinator) -> None:
        """Set it up."""
        self.hass = hass
        self.server = server
        self.entry = server.config_entry
        self.connected = False
        self.described: dict[str, Described] = {}
        self.values: dict[str, str] = {}
        # When an alert was that a picture is of (topic → time).
        self.times: dict[str, str] = {}
        self.entities: dict[str, GazeEntity] = {}
        self._platforms: dict[str, Callable[[list[Described]], None]] = {}
        self._listeners: dict[str, set[Callable[[], None]]] = {}
        self._ws: aiohttp.ClientWebSocketResponse | None = None

    @callback
    def start(self) -> None:
        """Keep it open for as long as the integration is loaded."""
        self.entry.async_create_background_task(
            self.hass, self._run(), f"GAZE {self.server.client.host}"
        )

    async def _run(self) -> None:
        tries = 0
        while True:
            pause = PAUSES[min(tries, len(PAUSES) - 1)]
            tries += 1
            try:
                ws = await self.server.client.listen()
                try:
                    tries = 0
                    await self._listen(ws)
                finally:
                    await ws.close()
            except GazeNotFound:
                # (Cameras and alerts in the media browser work with it.)
                self._issue(True)
                pause = LONG_PAUSE
            except (GazeAuthError, GazeForbidden) as err:
                # (Said by the coordinator, which asks every few seconds.)
                _LOGGER.debug("No live connection: %s", err)
                pause = LONG_PAUSE
            except (GazeError, aiohttp.ClientError, ConnectionError) as err:
                _LOGGER.debug("No live connection: %s", err)
            finally:
                self._set_connected(False)
            await asyncio.sleep(pause)

    async def _listen(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self._ws = ws
        self._issue(False)
        await ws.send_json({"phones": bool(self.entry.options.get(CONF_PHONES))})
        self._set_connected(True)
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            try:
                await self._heard(json.loads(msg.data))
            except Exception:
                # (One message that makes no sense doesn't end the others.)
                _LOGGER.exception("A message from GAZE couldn't be used")

    async def _heard(self, msg: dict[str, Any]) -> None:
        if "entities" in msg:
            self._describe(msg["entities"])
        elif "topic" in msg:
            topic, value = msg["topic"], msg["value"]
            self.values[topic] = value
            if at := msg.get("at"):
                self.times[topic] = at
            for heard in list(self._listeners.get(topic, ())):
                heard()
            if topic.endswith("/private"):
                await self._private(topic.split("/")[1], value == "ON")
        elif "notice" in msg:
            await tell(self.hass, self.server, msg["notice"])

    async def _private(self, topic: str, private: bool) -> None:
        """Its video goes at once, not only at the next look at GAZE."""
        # (In a topic "front-door" is "front_door".)
        cameras = self.server.data.cameras.items()
        now = next((c for i, c in cameras if re.sub(r"\W", "_", i) == topic), None)
        if private and now and now.get("enabled"):
            now["enabled"] = False
            self.server.async_update_listeners()
        elif not private and now and not now.get("enabled"):
            await self.server.async_request_refresh()

    @callback
    def _set_connected(self, connected: bool) -> None:
        if not connected:
            self._ws = None
        if connected != self.connected:
            self.connected = connected
            for entity in self.entities.values():
                entity.async_write_ha_state()

    def _issue(self, old: bool) -> None:
        issue_id = f"{ISSUE}_{self.entry.entry_id}"
        if not old:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE,
            translation_placeholders={
                "host": self.server.client.host,
                "version": LINK_SINCE,
            },
        )

    def unique_id(self, what: Described) -> str:
        """Its id here. (A camera's video has "_", so the two are never mixed up.)"""
        return f"{self.entry.entry_id}|{what.camera}|{what.key}"

    @callback
    def platform(self, kind: str, add: Callable[[list[Described]], None]) -> None:
        """A platform is ready for its entities, now and later."""
        self._platforms[kind] = add
        self._add_new()

    @callback
    def _add_new(self) -> None:
        for kind, add in self._platforms.items():
            if new := [
                d
                for uid, d in self.described.items()
                if d.kind == kind and uid not in self.entities
            ]:
                add(new)

    @callback
    def _describe(self, entities: list[dict[str, Any]]) -> None:
        """GAZE says all it has: at the start, and whenever that changed."""
        now = [
            Described(e["kind"], e["camera"], e["key"], e["config"]) for e in entities
        ]
        self.described = {self.unique_id(d): d for d in now}
        # What it has no more goes, also what went while Home Assistant was off.
        registry = er.async_get(self.hass)
        for known in er.async_entries_for_config_entry(registry, self.entry.entry_id):
            if "|" in known.unique_id and known.unique_id not in self.described:
                self.entities.pop(known.unique_id, None)
                registry.async_remove(known.entity_id)
        for uid, entity in self.entities.items():
            if self.described[uid] != entity.what:
                entity.describe(self.described[uid])
                entity.async_write_ha_state()
        self._add_new()

    @callback
    def on(self, topic: str, heard: Callable[[], None]) -> Callable[[], None]:
        """Be told when this value comes. Gives what ends that."""
        listeners = self._listeners.setdefault(topic, set())
        listeners.add(heard)
        return lambda: listeners.discard(heard)

    async def send(self, topic: str, value: str) -> None:
        """Have GAZE do something."""
        try:
            if not self._ws:
                raise ConnectionError
            await self._ws.send_json({"topic": topic, "value": value})
        except (ConnectionError, aiohttp.ClientError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_connected"
            ) from err
