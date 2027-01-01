"""Asks GAZE how its cameras are doing."""

from __future__ import annotations

import asyncio
from collections.abc import Container
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    GazeAuthError,
    GazeCertificateError,
    GazeClient,
    GazeError,
    GazeForbidden,
    GazeNotFound,
)
from .const import DOMAIN, SCAN_INTERVAL, STREAMS_SINCE
from .link import GazeLink
from .phones import Pictures

_LOGGER = logging.getLogger(__name__)

type GazeConfigEntry = ConfigEntry[GazeCoordinator]

ISSUES = ("streams_off", "not_admin", "too_old")
# Cameras whose video is disabled in Home Assistant: its pages then leave them out without a word.
DISABLED = "cameras_disabled"
# The token's account sees only some of GAZE's cameras.
LIMITED = "limited"


@dataclass
class GazeData:
    """What GAZE said last."""

    name: str
    version: str
    cameras: dict[str, dict[str, Any]]
    # Camera id → {"main": address, "sub": address or None}.
    streams: dict[str, dict[str, str | None]]
    # How its Live page is laid out: each camera's place, in twelfths of the width.
    tiles: list[dict[str, Any]]
    # The groups of cameras made in GAZE: id → {"name", "cameras": [ids], "tiles"}.
    groups: dict[str, dict[str, Any]]
    # A newer version, if there is one.
    newer: str | None


def _tiles(view: dict[str, Any], cameras: Container[str]) -> list[dict[str, Any]]:
    """The places of these cameras in a view, as GAZE has them."""
    return [
        {"camera": t["camera"], **{k: int(t[k]) for k in "xywh"}}
        for t in view.get("tiles") or []
        if t.get("camera") in cameras
    ]


class GazeCoordinator(DataUpdateCoordinator[GazeData]):
    """Asks GAZE how its cameras are doing."""

    config_entry: GazeConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: GazeConfigEntry, client: GazeClient
    ) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"GAZE {client.host}",
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.link = GazeLink(hass, self)
        self.pictures = Pictures(30)
        self.videos = Pictures(10)
        # Alerts whose video is waited for: GAZE's name for the alert → what waits.
        self.waiting: dict[str, asyncio.Task[None]] = {}
        # GAZE itself among Home Assistant's devices.
        self.device_id = ""
        # What GAZE says of cameras its token doesn't show: {"account", "cameras": how many}.
        self._limited: dict[str, Any] | None = None
        self._without: set[str] = set()
        # How many cameras GAZE has that it doesn't show here (Repairs says why).
        self.missing = 0

    def camera_entity(self, camera: str, sub: bool = False) -> str | None:
        """The entity of a camera's video, unless it is disabled here."""
        entry = self._video(camera, sub)
        return entry.entity_id if entry and not entry.disabled_by else None

    def is_h264(self, camera: str) -> bool:
        """Every browser plays what this camera records."""
        info = self.data.cameras.get(camera, {}).get("info") or {}
        return (info.get("main") or {}).get("codec") == "h264"

    def without_video(self, camera: str) -> str:
        """Why the page has no video of a camera: "" (it has), "disabled" here, or "none" was made."""
        found = [e for sub in (False, True) if (e := self._video(camera, sub))]
        if any(not e.disabled_by for e in found):
            return ""
        return "disabled" if found else "none"

    def _video(self, camera: str, sub: bool) -> er.RegistryEntry | None:
        uid = f"{self.config_entry.entry_id}_{camera}_{'sub' if sub else 'main'}"
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("camera", DOMAIN, uid)
        return registry.async_get(entity_id) if entity_id else None

    def disabled(self, cameras: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
        """Cameras with no video here because it is disabled: name → entities."""
        out = {}
        for id_, cam in cameras.items():
            found = [e for sub in (False, True) if (e := self._video(id_, sub))]
            if found and all(e.disabled_by for e in found):
                out[cam.get("name", id_)] = [e.entity_id for e in found]
        return out

    def _tell_disabled(self, cameras: dict[str, dict[str, Any]]) -> None:
        entry_id = self.config_entry.entry_id
        issue_id = f"{DISABLED}_{entry_id}"
        if not (off := self.disabled(cameras)):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        names = {"cameras": ", ".join(off)}
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            data={"entry_id": entry_id, **names},
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=DISABLED,
            translation_placeholders=names,
        )

    def _tell_limited(self, cameras: dict[str, dict[str, Any]]) -> None:
        """Some cameras are missing here: say why, and what to do."""
        # (GAZE before 1.0.75 doesn't say it, but describes what such cameras have. Twice in a
        # row: one that was just deleted isn't meant.)
        now = {d.camera for d in self.link.described.values()} - {"", *cameras}
        without, self._without = now & self._without, now
        said = self._limited or {}
        count = said.get("cameras") or len(without)
        self.missing = count
        issue_id = f"{LIMITED}_{self.config_entry.entry_id}"
        if not count:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=LIMITED,
            translation_placeholders={
                "host": self.client.host,
                "count": str(count),
                "account": said.get("account") or "the account that made the token",
            },
        )

    async def _async_update_data(self) -> GazeData:
        try:
            status = await self.client.status()
            streams = await self._streams()
        except GazeAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="bad_token"
            ) from err
        except GazeCertificateError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="other_certificate"
            ) from err
        except GazeError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"error": str(err)},
            ) from err
        cameras = {c["id"]: c for c in status["cameras"]}
        self._tell_disabled(cameras)
        self._tell_limited(cameras)
        update = status.get("update") or {}
        board = status.get("dashboard") or {}
        return GazeData(
            name=status.get("name") or "GAZE",
            version=status.get("version", ""),
            cameras=cameras,
            streams=streams,
            tiles=_tiles(board, cameras),
            groups={
                g["id"]: {
                    "name": g["name"],
                    "cameras": [c for c in g["cameras"] if c in cameras],
                    "tiles": _tiles(g, g["cameras"]),
                }
                for g in board.get("groups") or []
            },
            newer=update.get("latest") if update.get("available") else None,
        )

    async def _streams(self) -> dict[str, dict[str, str | None]]:
        """The streams' addresses. Without them, a repair says what to do."""
        issue, found = None, {}
        try:
            got = await self.client.streams()
            self._limited = got.get("limited")
            if got.get("enabled"):
                base = f"rtsp://{self.client.url_host}:{got['port']}/"
                found = {
                    c["id"]: {k: c[k] and base + c[k] for k in ("main", "sub")}
                    for c in got["cameras"]
                }
            else:
                issue = "streams_off"
        except GazeForbidden:
            issue = "not_admin"
        except GazeNotFound:
            issue = "too_old"
        for name in ISSUES:
            issue_id = f"{name}_{self.config_entry.entry_id}"
            if name != issue:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                continue
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=name,
                translation_placeholders={
                    "host": self.client.host,
                    "version": STREAMS_SINCE,
                },
            )
        return found
