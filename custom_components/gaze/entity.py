"""What GAZE's own descriptions become."""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import GazeConfigEntry, GazeCoordinator
from .link import Described, GazeLink

# Home Assistant 2026.8 and newer want the device's own id, and refuse the old way ("via_device") while they
# add a camera after another one: only the first would be there.
BY_ID = "via_device_id" in DeviceInfo.__annotations__


def server_device(server: GazeCoordinator) -> DeviceInfo:
    """GAZE itself."""
    return DeviceInfo(
        identifiers={(DOMAIN, server.config_entry.entry_id)},
        name=server.data.name,
        manufacturer="GAZE",
        model="Recorder",
        sw_version=server.data.version,
        configuration_url=server.client.base,
    )


def camera_device(server: GazeCoordinator, camera: str) -> DeviceInfo:
    """One of its cameras."""
    entry_id = server.config_entry.entry_id
    through: dict[str, Any] = (
        {"via_device_id": server.device_id}
        if BY_ID
        else {"via_device": (DOMAIN, entry_id)}
    )
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{camera}")},
        name=server.data.cameras.get(camera, {}).get("name", camera),
        manufacturer="GAZE",
        model="Camera",
        configuration_url=server.client.base,
        **through,
    )


@callback
def add_server_device(hass: HomeAssistant, server: GazeCoordinator) -> None:
    """GAZE itself, before its cameras: they are said to be connected through it."""
    info = server_device(server)
    known = info.as_dict() if hasattr(info, "as_dict") else info
    server.device_id = (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=server.config_entry.entry_id, **known)
        .id
    )


def find(value: Any, path: str) -> Any:
    """What is at "drives.c.health" in some JSON (None: nothing)."""
    for step in path.split("."):
        value = value.get(step) if isinstance(value, dict) else None
    return value


def known[T](kind: Callable[[Any], T], value: Any) -> T | None:
    """A word that Home Assistant has a meaning for, or None."""
    try:
        return kind(value) if value else None
    except ValueError:
        return None


@callback
def set_up(
    entry: GazeConfigEntry,
    kind: str,
    make: type[GazeEntity],
    add: AddConfigEntryEntitiesCallback,
) -> None:
    """A platform's entities: those that GAZE describes, now and later."""
    link = entry.runtime_data.link

    @callback
    def add_new(new: list[Described]) -> None:
        made = [make(link, what) for what in new]
        link.entities.update({e.unique_id: e for e in made if e.unique_id})
        add(made)

    link.platform(kind, add_new)


class GazeEntity(Entity):
    """Something GAZE has."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, link: GazeLink, what: Described) -> None:
        """Set it up."""
        self.link = link
        self._attr_unique_id = link.unique_id(what)
        self._attr_device_info = (
            camera_device(link.server, what.camera)
            if what.camera
            else server_device(link.server)
        )
        self.describe(what)

    @callback
    def describe(self, what: Described) -> None:
        """What GAZE says of it. (Again whenever that changes.)"""
        self.what = what
        self.config = config = what.config
        self._attr_name = config["name"]
        self._attr_icon = config.get("icon")
        self._attr_entity_category = known(
            EntityCategory, config.get("entity_category")
        )

    async def async_added_to_hass(self) -> None:
        """Follow its values."""
        topics = {
            self.config.get("state_topic"),
            self.config.get("json_attributes_topic"),
            *(a["topic"] for a in self.config.get("availability", [])),
        }
        for topic in topics - {None}:
            self.async_on_remove(self.link.on(topic, self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """GAZE is there, and what this depends on too (the camera)."""
        return self.link.connected and all(
            self.link.values.get(a["topic"]) == a["payload_available"]
            for a in self.config.get("availability", [])
            # (GAZE itself: as long as there is a connection.)
            if "payload_available" in a
        )

    @property
    def value(self) -> Any:
        """Its value now; None if it isn't known."""
        raw = self.link.values.get(self.config.get("state_topic", ""))
        if raw is not None and (path := self.config.get("at")):
            try:
                raw = find(json.loads(raw), path)
            except ValueError:
                raw = None
        return None if raw in (None, "None") else raw

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """More about it."""
        topic = self.config.get("json_attributes_topic")
        raw = self.link.values.get(topic) if topic else None
        if raw is None:
            return None
        try:
            value = json.loads(raw)
        except ValueError:
            return None
        path = self.config.get("attributes_at")
        if path == "count":
            return {"count": value}
        if path:
            value = find(value, path)
        return value if isinstance(value, dict) else None

    async def command(self, value: str) -> None:
        """Have GAZE do it."""
        if key := self.config.get("command_key"):
            value = json.dumps({key: value})
        await self.link.send(self.config["command_topic"], value)
