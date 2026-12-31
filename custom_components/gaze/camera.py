"""GAZE's cameras, with live video."""

from __future__ import annotations

from typing import Any

from aiohttp import web

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import GazeError
from .const import DOMAIN
from .coordinator import GazeConfigEntry, GazeCoordinator
from .entity import camera_device, server_device
from .views import pass_on

PARALLEL_UPDATES = 0
# "All cameras", where a group's id would be.
ALL = "*"


def group_id(entry_id: str, group: str) -> str:
    """The unique id of a group's entity."""
    return f"{entry_id}~group~{group}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the cameras GAZE has, and later those that it gets."""
    coordinator = entry.runtime_data
    known: set[tuple[str, bool]] = set()
    registry = er.async_get(hass)
    # (Also those that went while Home Assistant was off.)
    before = group_id(entry.entry_id, "")
    shown = {
        e.unique_id.removeprefix(before)
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.unique_id.startswith(before)
    }
    shown -= {ALL, *coordinator.data.groups}

    @callback
    def add_new() -> None:
        there = {
            (id_, sub)
            for id_, cam in coordinator.data.cameras.items()
            for sub in ((False, True) if cam.get("has_sub") else (False,))
        }
        new = there - known
        # (One that is gone and comes back is added again.)
        known.intersection_update(there)
        known.update(new)
        async_add_entities(GazeCamera(coordinator, *key) for key in sorted(new))
        groups = {ALL, *coordinator.data.groups}
        async_add_entities(GazeGroup(coordinator, g) for g in sorted(groups - shown))
        for gone in shown - groups:
            if entity_id := registry.async_get_entity_id(
                "camera", DOMAIN, group_id(entry.entry_id, gone)
            ):
                registry.async_remove(entity_id)
        shown.clear()
        shown.update(groups)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class GazeCamera(CoordinatorEntity[GazeCoordinator], Camera):
    """One camera: in full quality, or its low resolution."""

    _attr_has_entity_name = True
    _attr_brand = "GAZE"

    def __init__(self, coordinator: GazeCoordinator, camera: str, sub: bool) -> None:
        """Set up the camera."""
        CoordinatorEntity.__init__(self, coordinator)
        Camera.__init__(self)
        self._camera, self._sub = camera, sub
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{camera}_{'sub' if sub else 'main'}"
        if sub:
            self._attr_translation_key = "sub"
        else:
            # (The camera itself: called like its device.)
            self._attr_name = None
        self._attr_device_info = camera_device(coordinator, camera)

    @property
    def _now(self) -> dict[str, Any]:
        return self.coordinator.data.cameras.get(self._camera, {})

    @property
    def _address(self) -> str | None:
        both = self.coordinator.data.streams.get(self._camera, {})
        return both.get("sub" if self._sub else "main")

    @property
    def available(self) -> bool:
        """Off or private in GAZE, or not there: no picture."""
        return super().available and self.is_on

    @property
    def is_on(self) -> bool:
        """Home Assistant asks a camera that is off for nothing."""
        return bool(self._now.get("enabled"))

    @property
    def supported_features(self) -> CameraEntityFeature:
        """Live video, while GAZE offers it."""
        return CameraEntityFeature.STREAM if self._address else CameraEntityFeature(0)

    @property
    def is_recording(self) -> bool:
        """GAZE is recording it."""
        return (self._now.get("recorder") or {}).get("state") == "recording"

    async def stream_source(self) -> str | None:
        """Where the live video is."""
        return self._address

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """The newest picture."""
        try:
            return await self.coordinator.client.picture(self._camera, self._sub)
        except GazeError:
            return None

    @callback
    def _handle_coordinator_update(self) -> None:
        # (A new address, or none any more: what plays the old one ends.)
        if self.stream and self.stream.source != self._address:
            self.hass.async_create_task(self._end_stream())
        super()._handle_coordinator_update()

    async def _end_stream(self) -> None:
        stream, self.stream = self.stream, None
        if stream:
            await stream.stop()


class GazeGroup(CoordinatorEntity[GazeCoordinator], Camera):
    """A group of cameras made in GAZE, as one moving picture. (Each camera live: the GAZE card.)"""

    _attr_has_entity_name = True
    _attr_brand = "GAZE"
    _attr_icon = "mdi:view-grid"

    def __init__(self, server: GazeCoordinator, group: str) -> None:
        """Set up the group."""
        CoordinatorEntity.__init__(self, server)
        Camera.__init__(self)
        self._group = group
        self._attr_unique_id = group_id(server.config_entry.entry_id, group)
        self._attr_device_info = server_device(server)
        if group == ALL:
            self._attr_translation_key = "all"

    @property
    def name(self) -> str | None:
        """As it is called in GAZE."""
        if self._group == ALL:
            return super().name
        return self.coordinator.data.groups.get(self._group, {}).get("name")

    @property
    def _cameras(self) -> list[str]:
        """Those of it that are on."""
        data = self.coordinator.data
        ids = data.groups.get(self._group, {}).get("cameras", [])
        if self._group == ALL:
            ids = list(data.cameras)
        return [c for c in ids if data.cameras[c].get("enabled")]

    @property
    def available(self) -> bool:
        """There is a camera to show."""
        return super().available and bool(self._cameras)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Its cameras' own entities, for a click to open."""
        of = self.coordinator.camera_entity
        found = (of(c) or of(c, True) for c in self._cameras)
        return {"cameras": [e for e in found if e]}

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """All of them in one picture."""
        try:
            return await self.coordinator.client.bytes(
                "/overview.jpg",
                {"cams": ",".join(self._cameras), "w": str(width or 1280)},
            )
        except GazeError:
            return None

    async def handle_async_mjpeg_stream(
        self, request: web.Request
    ) -> web.StreamResponse | None:
        """The same, moving."""
        return await pass_on(
            request,
            self.coordinator,
            "/overview.mjpeg",
            {"cams": ",".join(self._cameras), "w": "1280", "fps": "5"},
        )
