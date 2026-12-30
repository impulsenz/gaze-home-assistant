"""GAZE's cameras, with live video."""

from __future__ import annotations

from typing import Any

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import GazeError
from .const import DOMAIN
from .coordinator import GazeConfigEntry, GazeCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GazeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the cameras GAZE has, and later those that it gets."""
    coordinator = entry.runtime_data
    known: set[tuple[str, bool]] = set()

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
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{camera}")},
            name=self._now.get("name", camera),
            manufacturer="GAZE",
            model="Camera",
            sw_version=coordinator.data.version,
            configuration_url=coordinator.client.base,
        )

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
