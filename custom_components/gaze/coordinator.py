"""Asks GAZE how its cameras are doing."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import GazeAuthError, GazeClient, GazeError, GazeForbidden, GazeNotFound
from .const import DOMAIN, SCAN_INTERVAL, STREAMS_SINCE

_LOGGER = logging.getLogger(__name__)

type GazeConfigEntry = ConfigEntry[GazeCoordinator]

ISSUES = ("streams_off", "not_admin", "too_old")


@dataclass
class GazeData:
    """What GAZE said last."""

    name: str
    version: str
    cameras: dict[str, dict[str, Any]]
    # Camera id → {"main": address, "sub": address or None}.
    streams: dict[str, dict[str, str | None]]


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

    async def _async_update_data(self) -> GazeData:
        try:
            status = await self.client.status()
            streams = await self._streams()
        except GazeAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="bad_token"
            ) from err
        except GazeError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"error": str(err)},
            ) from err
        return GazeData(
            name=status.get("name") or "GAZE",
            version=status.get("version", ""),
            cameras={c["id"]: c for c in status["cameras"]},
            streams=streams,
        )

    async def _streams(self) -> dict[str, dict[str, str | None]]:
        """The streams' addresses. Without them, a repair says what to do."""
        issue, found = None, {}
        try:
            got = await self.client.streams()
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
