"""The alerts in the media browser."""

from datetime import timedelta

import pytest
from yarl import URL

from homeassistant.components import media_source
from homeassistant.components.media_player import BrowseError
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .conftest import VIDEO, alert

ROOT = "media-source://gaze"


async def test_browse_and_play(
    hass: HomeAssistant, gaze, entry, hass_client, hass_client_no_auth
) -> None:
    """From the server down to an alert, its picture and its video."""
    assert await async_setup_component(hass, "media_source", {})
    noon = dt_util.start_of_local_day() + timedelta(hours=12)
    gaze.items = [
        alert("front", "a1", noon, ("person", "dog")),
        alert("yard", "a2", noon + timedelta(hours=1), ()),
        alert("front", "a3", noon + timedelta(hours=2), clip=False),
        # (One that began yesterday, and went on after midnight.)
        alert("front", "a4", noon - timedelta(hours=13)),
    ]
    top = await media_source.async_browse_media(hass, ROOT)
    assert [c.title for c in top.children] == ["All cameras", "Front door", "Yard"]
    days = await media_source.async_browse_media(hass, top.children[1].media_content_id)
    assert [c.title for c in days.children[:2]] == ["Today", "Yesterday"] and len(
        days.children
    ) == 30
    today = await media_source.async_browse_media(
        hass, days.children[0].media_content_id
    )
    assert [c.title for c in today.children] == [
        "12:00 · Person, Dog",
        "14:00 · Person",
    ]
    everything = await media_source.async_browse_media(
        hass, f"{ROOT}/{entry.entry_id}/*/{noon.date()}"
    )
    assert [c.title for c in everything.children][1] == "13:00 · Motion · Yard"

    client = await hass_client()
    res = await client.get(everything.children[0].thumbnail)
    assert res.status == 200 and await res.read() == VIDEO
    # H.264 as it is, also from the middle; H.265 and long recordings through GAZE's converter.
    for child, path in zip(
        everything.children,
        [
            "/media/front/events/a1.mp4",
            "/media/yard/play/clip/a2.mp4?t=0.0",
            "/media/front/play/rec/long%20file.mp4?t=61.5&len=28&copy=true",
        ],
        strict=True,
    ):
        found = await media_source.async_resolve_media(
            hass, child.media_content_id, None
        )
        assert found.mime_type == "video/mp4"
        res = await client.get(found.url, headers={"Range": "bytes=100-199"})
        assert res.status == 206 and await res.read() == VIDEO[100:200]
        assert res.headers["Content-Range"] == f"bytes 100-199/{len(VIDEO)}"
        assert gaze.asked[-1] == path
    # Nobody who isn't signed in to Home Assistant.
    nobody = await hass_client_no_auth()
    for url in (found.url, everything.children[0].thumbnail):
        assert (await nobody.get(url)).status == 401


async def test_video_as_the_camera_sent_it(
    hass: HomeAssistant, gaze, entry, hass_ws_client, hass_client_no_auth
) -> None:
    """H.265 is there unconverted too, for a browser that plays it; H.264 needs no other way."""
    client, nobody = await hass_ws_client(hass), await hass_client_no_auth()
    now = dt_util.utcnow()
    gaze.items = [
        alert("front", "a1", now),
        alert("yard", "a2", now),
        alert("yard", "a3", now, clip=False),
    ]
    found = {}
    for camera in ("front", "yard"):
        await client.send_json_auto_id({"type": "gaze/alerts", "camera": camera})
        found[camera] = (await client.receive_json())["result"]
    assert all(a["original"] is None for a in found["front"])
    assert len(found["yard"]) == 2
    for item in found["yard"]:
        assert (await nobody.get(item["original"])).status == 200
        as_it_is = gaze.asked[-1]
        assert "/events/" in as_it_is or "copy=true" in as_it_is
        assert (await nobody.get(item["video"])).status == 200
        assert "/play/" in gaze.asked[-1] and "copy=" not in gaze.asked[-1]
        # (The address is good for exactly this.)
        other = item["original"].replace("original=1", "original=2")
        assert (await nobody.get(other)).status == 401


async def test_wrong_addresses(hass: HomeAssistant, gaze, entry, hass_client) -> None:
    """What isn't there, and what leads elsewhere."""
    assert await async_setup_component(hass, "media_source", {})
    for wrong in (
        "nobody",
        f"{entry.entry_id}/nobody",
        f"{entry.entry_id}/front/someday",
        f"{entry.entry_id}/front/2026-01-01/x/y",
    ):
        with pytest.raises(BrowseError):
            await media_source.async_browse_media(hass, f"{ROOT}/{wrong}")
    for wrong in ("nobody/front/1/a", entry.entry_id):
        with pytest.raises(media_source.Unresolvable):
            await media_source.async_resolve_media(hass, f"{ROOT}/{wrong}", None)
    client = await hass_client()
    base = f"/api/gaze/{entry.entry_id}"
    for path, status in (
        (f"{base}/picture/front/missing.jpg", 404),
        ("/api/gaze/nobody/picture/front/a.jpg", 404),
        (f"{base}/video/front/123/gone", 404),
        (f"{base}/video/front/soon/a1", 400),
    ):
        assert (await client.get(path)).status == status, path
    # Whatever is in a name stays in that name.
    port = client.server.port
    await client.session.get(
        URL(
            f"http://127.0.0.1:{port}{base}/picture/front/..%2F..%2F..%2Fapi%2Fsettings",
            encoded=True,
        )
    )
    assert not any(a.startswith("/api/settings") for a in gaze.asked)
