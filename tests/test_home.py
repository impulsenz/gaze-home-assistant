"""What comes over the open line: states, commands, notifications; and the page in the sidebar."""

import asyncio
import base64

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.gaze import phones
from custom_components.gaze.const import DOMAIN
from custom_components.gaze.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from .conftest import ENTITIES, TOKEN, VIDEO, alert, camera, settled

NOTICE = {
    "title": "Person",
    "message": "Front door",
    "camera": "front",
    "tag": "front~1",
    "urgent": True,
    "picture": base64.b64encode(b"a picture").decode(),
}


def state(hass: HomeAssistant, entity_id: str) -> str:
    """Its state."""
    return hass.states.get(entity_id).state


async def test_states(hass: HomeAssistant, gaze, entry) -> None:
    """Values arrive as they change. What GAZE has no more goes; without a connection nothing is known."""
    await gaze.say(
        hass,
        {"topic": "gaze/front/motion", "value": "ON"},
        {"topic": "gaze/front/person_count", "value": "2"},
        {"topic": "gaze/x/mode", "value": "night"},
        {"nonsense": 1},
        {"topic": "gaze/unheard/of", "value": "1"},
    )
    assert state(hass, "binary_sensor.front_door_motion") == "on"
    assert state(hass, "sensor.front_door_person_count") == "2"
    assert state(hass, "select.home_gaze_mode") == "night"
    await gaze.say(hass, {"entities": ENTITIES[1:]})
    assert hass.states.get("binary_sensor.front_door_motion") is None
    assert not er.async_get(hass).async_get("binary_sensor.front_door_motion")
    await gaze.lines[-1].close()
    await settled(hass)
    assert state(hass, "sensor.front_door_person_count") == "unavailable"


async def test_private_at_once(hass: HomeAssistant, gaze, entry) -> None:
    """A camera made private has no picture from that moment."""
    await gaze.say(hass, {"topic": "gaze/front/private", "value": "ON"})
    assert state(hass, "camera.front_door") == "unavailable"


async def test_private_at_once_whatever_its_id(
    hass: HomeAssistant, gaze, entry
) -> None:
    """In a topic the id "back-door" is "back_door"."""
    gaze.cameras.append(camera("back-door", "Back door", False, "h264"))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "camera.back_door") == "recording"
    await gaze.say(hass, {"topic": "gaze/back_door/private", "value": "ON"})
    assert state(hass, "camera.back_door") == "unavailable"


@pytest.mark.parametrize(
    ("domain", "service", "entity", "more", "sent"),
    [
        ("switch", "turn_on", "front_door_private", {}, ("private", "ON")),
        ("siren", "turn_on", "front_door_siren", {}, ("siren", "ON")),
        ("button", "press", "front_door_turn_left", {}, ("ptz_left", "left")),
        ("text", "set_value", "front_door_say", {"value": "Hi"}, ("say", "Hi")),
        ("select", "select_option", "home_gaze_mode", {"option": "away"}, None),
    ],
)
async def test_commands(
    hass: HomeAssistant, gaze, entry, domain, service, entity, more, sent
) -> None:
    """What is done in Home Assistant is done in GAZE; if it can't be, it says so."""
    data = {"entity_id": f"{domain}.{entity}", **more}
    await hass.services.async_call(domain, service, data, blocking=True)
    await settled(hass)
    topic, value = (
        (f"gaze/front/{sent[0]}/set", sent[1]) if sent else ("gaze/x/mode/set", "away")
    )
    assert gaze.heard[-1] == {"topic": topic, "value": value}
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.link.__class__(hass, entry.runtime_data).send("a", "b")


async def test_phones(hass: HomeAssistant, gaze, entry, hass_client_no_auth) -> None:
    """An alert goes to the phones that were chosen, with a picture only they can fetch."""
    assert gaze.heard == [{"phones": False}]
    calls = async_mock_service(hass, "notify", "mobile_app_mine")
    other = async_mock_service(hass, "notify", "mobile_app_other")
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "phones": ["mobile_app_mine"],
            "sidebar": True,
            "grid_quality": "sd",
            "open_quality": "sd",
        },
    )
    await settled(hass)
    assert entry.options["show"] == []
    assert gaze.heard[-1] == {"phones": True}
    await gaze.say(hass, {"notice": NOTICE})
    assert not other
    (call,) = calls
    assert (call.data["title"], call.data["message"]) == ("Person", "Front door")
    data = call.data["data"]
    assert data["entity_id"] == "camera.front_door" and data["tag"] == "front~1"
    assert data["push"]["interruption-level"] == "time-sensitive"
    client = await hass_client_no_auth()
    got = await client.get(data["image"])
    assert await got.read() == b"a picture"
    assert (await client.get(data["image"].split("?")[0])).status == 401


async def test_boxes(hass: HomeAssistant, gaze, entry, hass_ws_client) -> None:
    """The AI's boxes for live video; a GAZE that doesn't give them says so."""
    client = await hass_ws_client(hass)
    ask = {"type": "gaze/boxes", "server": entry.entry_id, "cameras": ["front"]}
    await client.send_json_auto_id(ask)
    assert (await client.receive_json())["error"]["code"] == "too_old"
    gaze.boxes = [{"id": 1, "label": "person", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.5}]
    await client.send_json_auto_id(ask)
    assert (await client.receive_json())["result"] == {"front": gaze.boxes}
    await client.send_json_auto_id({**ask, "server": "gone"})
    assert (await client.receive_json())["result"] == {}


async def until(hass: HomeAssistant, true) -> None:
    """Wait for it, a few seconds at most."""
    for _ in range(300):
        await settled(hass)
        if true():
            return
    raise AssertionError


async def test_video_on_phones(
    hass: HomeAssistant, gaze, entry, hass_client_no_auth, monkeypatch
) -> None:
    """Once GAZE has the alert's video, it takes the notification's place, silently."""
    monkeypatch.setattr(phones, "ASK_EVERY", 0.05)
    mine = async_mock_service(hass, "notify", "mobile_app_mine")
    other = async_mock_service(hass, "notify", "mobile_app_other")
    MockConfigEntry(
        domain="mobile_app", data={"device_name": "Other", "user_id": "u2"}
    ).add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={"phones": ["mobile_app_mine", "mobile_app_other"]}
    )
    await settled(hass)
    await gaze.say(hass, {"notice": NOTICE})
    await until(hass, lambda: gaze.asked.count("/media/front/alert/1") > 1)
    assert len(mine) == 1 and "video" not in mine[0].data["data"]
    # The other person wiped it away: it doesn't come back.
    hass.bus.async_fire(
        phones.CLEARED, {"tag": "front~1"}, context=Context(user_id="u2")
    )
    gaze.video_ready = True
    await until(hass, lambda: len(mine) == 2)
    assert len(other) == 1
    first, second = (c.data["data"] for c in mine)
    assert second["tag"] == first["tag"] and second["alert_once"]
    assert second["push"]["sound"] == "none" and "entity_id" not in second
    assert second["attachment"]["url"] == second["video"]
    client = await hass_client_no_auth()
    got = await client.get(second["video"])
    assert got.content_type == "video/mp4" and await got.read() == VIDEO
    got = await client.get(second["video"], headers={"Range": "bytes=2-4"})
    assert got.status == 206 and await got.read() == VIDEO[2:5]
    assert got.headers["Content-Range"] == f"bytes 2-4/{len(VIDEO)}"
    assert (await client.get(second["video"].split("?")[0])).status == 401
    await until(hass, lambda: not entry.runtime_data.waiting)
    # One that isn't about an alert has none.
    asked = len(gaze.asked)
    await gaze.say(hass, {"notice": {**NOTICE, "tag": ""}})
    await asyncio.sleep(0.2)
    assert not [a for a in gaze.asked[asked:] if "/alert/" in a]


async def test_another_certificate(hass: HomeAssistant, gaze, entry, tmp_path) -> None:
    """Something else answers at GAZE's address: it doesn't get the token, and the person is asked."""
    known = entry.data["fingerprint"]
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "fingerprint": "00" * 32}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await settled(hass)
    asked = len(gaze.asked)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "certificate" and len(gaze.asked) == asked
    got = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert got["reason"] == "reauth_successful"
    assert entry.data["fingerprint"] == known
    await settled(hass)


async def test_diagnostics(hass: HomeAssistant, gaze, entry) -> None:
    """Nothing private is in them."""
    got = await async_get_config_entry_diagnostics(hass, entry)
    assert got["live_connection"] and len(got["cameras"]) == 2
    text = str(got)
    for private in (TOKEN, "127.0.0.1", "Front", "front", "Outside", "k1"):
        assert private not in text


async def test_page(hass: HomeAssistant, gaze, entry, hass_ws_client) -> None:
    """What the page and the cards are told."""
    from homeassistant.util import dt as dt_util

    gaze.items = [alert("front", "a1", dt_util.utcnow())]
    gaze.tiles = [
        {"camera": "front", "x": 0, "y": 0, "w": 8, "h": 8},
        {"camera": "gone", "x": 8, "y": 0, "w": 4, "h": 4},
    ]
    gaze.cameras[0]["info"]["main"].update(width=1920, height=1080)
    gaze.cameras[0]["rotate"] = 90
    await entry.runtime_data.async_refresh()
    assert await async_setup_component(hass, "websocket_api", {})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaze/dashboard"})
    (server,) = (await client.receive_json())["result"]["servers"]
    front, yard = server["cameras"]
    assert (front["name"], front["hd"], front["sd"]) == (
        "Front door",
        "camera.front_door",
        "camera.front_door_low_resolution",
    )
    assert yard["sd"] == yard["hd"]
    # As GAZE has it: turned, and each in its place.
    assert (front["shape"], yard["shape"]) == ([1080, 1920], None)
    assert server["tiles"] == gaze.tiles[:1]
    assert {e["key"]: e["part"] for e in front["entities"]} == {
        "motion": "state",
        "person_count": "count",
        "private": "control",
        "siren": "control",
        "ptz_left": "move",
        "say": "control",
    }
    assert server["groups"] == [
        {"id": "g1", "name": "Outside", "cameras": ["yard", "front"], "tiles": []}
    ]
    await client.send_json_auto_id({"type": "gaze/alerts", "camera": "front"})
    (got,) = (await client.receive_json())["result"]
    assert got["id"] == "front~a1"
    assert got["seen"] == ["person"] and "authSig=" in got["video"]
    assert TOKEN not in str(got)
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert not er.async_get(hass).entities.get_entries_for_config_entry_id(
        entry.entry_id
    )
    assert DOMAIN not in str(hass.states.async_all())
