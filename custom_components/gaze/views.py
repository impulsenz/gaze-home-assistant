"""Alerts' pictures and videos, passed on from GAZE to whoever is signed in to Home Assistant."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus

import aiohttp
from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util

from .api import GazeError, GazeNotFound, part
from .const import DOMAIN
from .coordinator import GazeCoordinator

# A video goes on for as long as it is watched.
WHILE_WATCHED = aiohttp.ClientTimeout(total=None, connect=20, sock_read=60)
PASS_ON = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")


def coordinator_of(request: web.Request, entry_id: str) -> GazeCoordinator:
    """The GAZE server that an address is about."""
    entry = request.app[KEY_HASS].config_entries.async_get_entry(entry_id)
    if not entry or entry.domain != DOMAIN or entry.state != ConfigEntryState.LOADED:
        raise web.HTTPNotFound
    return entry.runtime_data


async def pass_on(
    request: web.Request, server: GazeCoordinator, path: str, params: dict[str, str]
) -> web.StreamResponse:
    """Answer with what GAZE has at this path."""
    wanted = {"Range": r} if (r := request.headers.get("Range")) else {}
    try:
        got = await server.client.open(path, params, wanted, WHILE_WATCHED)
    except GazeNotFound:
        return web.Response(status=HTTPStatus.NOT_FOUND)
    except GazeError:
        return web.Response(status=HTTPStatus.BAD_GATEWAY)
    try:
        res = web.StreamResponse(
            status=got.status,
            headers={k: got.headers[k] for k in PASS_ON if k in got.headers},
        )
        await res.prepare(request)
        async for chunk in got.content.iter_chunked(65536):
            await res.write(chunk)
        await res.write_eof()
        return res
    except (ConnectionResetError, aiohttp.ClientError, TimeoutError):
        # (Whoever watched is gone, or GAZE is: the answer has already begun.)
        return res
    finally:
        got.close()


class NoticeView(HomeAssistantView):
    """The picture of a notification on a phone, or its video."""

    url = "/api/gaze/{entry_id}/notice/{name}"
    name = "api:gaze:notice"

    async def get(
        self, request: web.Request, entry_id: str, name: str
    ) -> web.StreamResponse:
        """It is still there."""
        server, video = coordinator_of(request, entry_id), name.endswith(".mp4")
        file = (server.videos if video else server.pictures).get(name)
        if not file:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        kind = "video/mp4" if video else "image/jpeg"
        # (Players ask for a video in parts.)
        try:
            start, stop, _ = request.http_range.indices(len(file))
        except ValueError:
            start, stop = 0, len(file)
        headers = {"Accept-Ranges": "bytes"}
        if "Range" not in request.headers or start >= stop:
            return web.Response(body=file, content_type=kind, headers=headers)
        headers["Content-Range"] = f"bytes {start}-{stop - 1}/{len(file)}"
        return web.Response(
            status=HTTPStatus.PARTIAL_CONTENT,
            body=file[start:stop],
            content_type=kind,
            headers=headers,
        )


class PictureView(HomeAssistantView):
    """The picture of an alert."""

    url = "/api/gaze/{entry_id}/picture/{camera}/{name}"
    name = "api:gaze:picture"

    async def get(
        self, request: web.Request, entry_id: str, camera: str, name: str
    ) -> web.StreamResponse:
        """Pass it on."""
        server = coordinator_of(request, entry_id)
        return await pass_on(
            request, server, f"/media/{part(camera)}/events/{part(name)}", {}
        )


class VideoView(HomeAssistantView):
    """The video of an alert."""

    url = "/api/gaze/{entry_id}/video/{camera}/{start}/{alert}"
    name = "api:gaze:video"

    async def get(
        self, request: web.Request, entry_id: str, camera: str, start: str, alert: str
    ) -> web.StreamResponse:
        """Find out where it is, and pass it on."""
        server = coordinator_of(request, entry_id)
        try:
            at = dt_util.utc_from_timestamp(int(start))
        except (ValueError, OverflowError, OSError) as err:
            raise web.HTTPBadRequest from err
        try:
            items = await server.client.alerts(
                camera, at - timedelta(seconds=5), at + timedelta(seconds=5), 5, alert
            )
        except GazeError:
            return web.Response(status=HTTPStatus.BAD_GATEWAY)
        play = next((i["play"] for i in items if i["event"]["id"] == alert), None)
        if not play:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        clip = play["kind"] == "clip"
        file = part(play["name"])
        info = server.data.cameras.get(camera, {}).get("info") or {}
        h264 = (info.get("main") or {}).get("codec") == "h264"
        if clip and h264:
            return await pass_on(
                request, server, f"/media/{part(camera)}/events/{file}", {}
            )
        # H.265, which many browsers can't play, is converted by GAZE (also if the camera
        # is off, so that it isn't known what it sends). From a long
        # recording only the alert is taken.
        params = {"t": f"{play['offset']:.1f}"}
        if not clip:
            item = items[0]
            long = dt_util.parse_datetime(item["end"]) - dt_util.parse_datetime(
                item["start"]
            )
            params["len"] = f"{long.total_seconds() + 8:.0f}"
            if h264:
                params["copy"] = "true"
        kind = "clip" if clip else "rec"
        return await pass_on(
            request, server, f"/media/{part(camera)}/play/{kind}/{file}", params
        )
