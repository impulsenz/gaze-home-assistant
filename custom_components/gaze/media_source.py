"""GAZE's alerts in Home Assistant's media browser: server → camera → day → alert."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.media_player import BrowseError, MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import GazeError, part
from .const import DOMAIN
from .coordinator import GazeConfigEntry

DAYS = 30
MOST = 500
# "Every camera", where a camera's id would be. (No id has a star.)
ALL = "*"


async def async_get_media_source(hass: HomeAssistant) -> GazeMediaSource:
    """Set up GAZE's alerts."""
    return GazeMediaSource(hass)


class GazeMediaSource(MediaSource):
    """GAZE's alerts."""

    name = "GAZE"

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up GAZE's alerts."""
        super().__init__(DOMAIN)
        self.hass = hass

    def _entry(self, entry_id: str) -> GazeConfigEntry:
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            if entry.entry_id == entry_id:
                return entry
        raise BrowseError("This GAZE server isn't connected")

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Where an alert's video is."""
        parts = item.identifier.split("/")
        if len(parts) != 4:
            raise Unresolvable("This isn't an alert")
        entry_id, camera, start, alert = parts
        try:
            self._entry(entry_id)
        except BrowseError as err:
            raise Unresolvable(str(err)) from err
        return PlayMedia(
            f"/api/gaze/{part(entry_id)}/video/{part(camera)}/{part(start)}/{part(alert)}",
            "video/mp4",
        )

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """What is in a folder."""
        parts = item.identifier.split("/") if item.identifier else []
        if not parts:
            return self._servers()
        entry = self._entry(parts[0])
        if len(parts) == 1:
            return self._cameras(entry)
        cameras = entry.runtime_data.data.cameras
        if parts[1] != ALL and parts[1] not in cameras:
            raise BrowseError("GAZE doesn't have this camera")
        if len(parts) == 2:
            return self._days(entry, parts[1])
        day = dt_util.parse_date(parts[2])
        if len(parts) != 3 or not day:
            raise BrowseError("There is no such folder")
        return await self._alerts(entry, parts[1], day)

    def _folder(
        self, identifier: str | None, title: str, children: list | None = None
    ) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.DIRECTORY,
            media_content_type=MediaType.VIDEO,
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
        )

    def _servers(self) -> BrowseMediaSource:
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        if len(entries) == 1:
            return self._cameras(entries[0])
        return self._folder(
            None, "GAZE", [self._folder(e.entry_id, e.title) for e in entries]
        )

    def _cameras(self, entry: GazeConfigEntry) -> BrowseMediaSource:
        cameras = entry.runtime_data.data.cameras
        folders = [self._folder(f"{entry.entry_id}/{ALL}", "All cameras")]
        folders += [
            self._folder(f"{entry.entry_id}/{id_}", cam["name"])
            for id_, cam in cameras.items()
        ]
        return self._folder(entry.entry_id, entry.title, folders)

    def _title(self, entry: GazeConfigEntry, camera: str) -> str:
        if camera == ALL:
            return "All cameras"
        return entry.runtime_data.data.cameras[camera]["name"]

    def _days(self, entry: GazeConfigEntry, camera: str) -> BrowseMediaSource:
        today = dt_util.now().date()
        names = {0: "Today", 1: "Yesterday"}
        folders = []
        for back in range(DAYS):
            day = today - timedelta(days=back)
            folders.append(
                self._folder(
                    f"{entry.entry_id}/{camera}/{day.isoformat()}",
                    names.get(back, f"{day:%A} {day.day} {day:%B}"),
                )
            )
        return self._folder(
            f"{entry.entry_id}/{camera}", self._title(entry, camera), folders
        )

    async def _alerts(
        self, entry: GazeConfigEntry, camera: str, day: date
    ) -> BrowseMediaSource:
        start = dt_util.start_of_local_day(day)
        end = dt_util.start_of_local_day(day + timedelta(days=1))
        asked = "" if camera == ALL else camera
        try:
            items = await entry.runtime_data.client.alerts(asked, start, end, MOST)
        except GazeError as err:
            raise BrowseError(str(err)) from err
        found = []
        for item in items:
            at = dt_util.as_local(datetime.fromisoformat(item["start"]))
            # (One that began the evening before is in that day's folder.)
            if at < start or not item.get("play"):
                continue
            alert = item["event"]
            seen = [
                x["label"].capitalize()
                for x in alert.get("labels", [])
                if x["label"] != "event"
            ]
            # (What an automation told GAZE of, by its name.)
            told = "Home Assistant: "
            seen += [
                n.removeprefix(told)
                for n in alert.get("notes") or []
                if n.startswith(told)
            ]
            title = f"{at:%H:%M} · {', '.join(seen) or 'Motion'}"
            if camera == ALL:
                title += f" · {item['camera_name']}"
            thumb = alert.get("thumb")
            found.append(
                BrowseMediaSource(
                    domain=DOMAIN,
                    identifier=f"{entry.entry_id}/{item['camera']}/{int(at.timestamp())}/{alert['id']}",
                    media_class=MediaClass.VIDEO,
                    media_content_type="video/mp4",
                    title=title,
                    can_play=True,
                    can_expand=False,
                    thumbnail=thumb
                    and f"/api/gaze/{entry.entry_id}/picture/{part(item['camera'])}/{part(thumb)}",
                )
            )
        folder = self._folder(
            f"{entry.entry_id}/{camera}/{day.isoformat()}",
            f"{self._title(entry, camera)}, {day.day} {day:%B}",
            found,
        )
        folder.children_media_class = MediaClass.VIDEO
        return folder
