"""The cameras."""

import asyncio

import pytest

from custom_components.gaze import async_remove_config_entry_device
from custom_components.gaze.const import DOMAIN
from custom_components.gaze.dashboard import describe
from custom_components.gaze.repairs import async_create_fix_flow
from homeassistant.components.camera import async_get_image, async_get_stream_source
from homeassistant.components.camera.webrtc import (
    CameraWebRTCProvider,
    async_register_webrtc_provider,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.setup import async_setup_component

from .conftest import camera, connect


async def again(hass: HomeAssistant, entry) -> None:
    """Ask GAZE again."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_cameras(hass: HomeAssistant, gaze, entry) -> None:
    """Each camera in full quality, and in low resolution if it has that."""
    assert sorted(hass.states.async_entity_ids("camera")) == [
        "camera.front_door",
        "camera.front_door_low_resolution",
        "camera.home_gaze_all_cameras",
        "camera.home_gaze_outside",
        "camera.yard",
    ]
    assert hass.states.get("camera.front_door").state == "recording"
    base = "rtsp://127.0.0.1:8554/"
    assert await async_get_stream_source(hass, "camera.front_door") == base + "front/k1"
    assert (
        await async_get_stream_source(hass, "camera.front_door_low_resolution")
        == base + "front/k1/sub"
    )
    assert (await async_get_image(hass, "camera.front_door")).content == b"jpeg main"
    assert (
        await async_get_image(hass, "camera.front_door_low_resolution")
    ).content == b"jpeg sub"
    assert not ir.async_get(hass).issues


async def test_changes(hass: HomeAssistant, gaze, entry) -> None:
    """A camera goes private, one is added, one is removed; GAZE is away for a while."""
    gaze.cameras[0]["enabled"] = False
    gaze.cameras.append(camera("shed", "Shed", False, "h264"))
    await again(hass, entry)
    assert hass.states.get("camera.front_door").state == "unavailable"
    assert hass.states.get("camera.shed").state == "recording"
    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, "camera.front_door")
    del gaze.cameras[1]
    await again(hass, entry)
    assert hass.states.get("camera.yard").state == "unavailable"
    # Only the one that GAZE no longer has can be deleted.
    devices = {
        d.name: d
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    assert await async_remove_config_entry_device(hass, entry, devices["Yard"])
    assert not await async_remove_config_entry_device(hass, entry, devices["Shed"])
    app, gaze.cameras = gaze.cameras, "nonsense"
    await again(hass, entry)
    assert hass.states.get("camera.shed").state == "unavailable"
    gaze.cameras = app
    await again(hass, entry)
    assert hass.states.get("camera.shed").state == "recording"


@pytest.mark.parametrize(
    ("change", "issue"),
    [
        ({"sharing": False}, "streams_off"),
        ({"admin": False}, "not_admin"),
        ({"old": True}, "too_old"),
    ],
)
async def test_without_streams(
    hass: HomeAssistant, gaze, entry, change: dict, issue: str
) -> None:
    """Without the streams there are still pictures, and a repair says why. It goes by itself."""
    before = {k: getattr(gaze, k) for k in change}
    for k, v in change.items():
        setattr(gaze, k, v)
    await again(hass, entry)
    assert (DOMAIN, f"{issue}_{entry.entry_id}") in ir.async_get(hass).issues
    assert await async_get_stream_source(hass, "camera.front_door") is None
    assert (await async_get_image(hass, "camera.front_door")).content == b"jpeg main"
    for k, v in before.items():
        setattr(gaze, k, v)
    await again(hass, entry)
    assert not ir.async_get(hass).issues
    assert await async_get_stream_source(hass, "camera.front_door")


async def test_unload(hass: HomeAssistant, gaze, entry) -> None:
    """Disconnected."""
    gaze.sharing = False
    await again(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not [i for d, i in ir.async_get(hass).issues if d == DOMAIN]


async def test_groups(hass: HomeAssistant, gaze, entry) -> None:
    """GAZE's groups: one picture of the cameras that are on, and which those are."""
    outside = hass.states.get("camera.home_gaze_outside")
    assert outside.attributes["cameras"] == ["camera.yard", "camera.front_door"]
    image = await async_get_image(hass, "camera.home_gaze_outside")
    assert image.content == b"all yard,front"
    gaze.cameras[1]["enabled"] = False
    gaze.groups = [{"id": "g2", "name": "Shed", "cameras": ["front", "gone"]}]
    await again(hass, entry)
    assert hass.states.get("camera.home_gaze_outside") is None
    image = await async_get_image(hass, "camera.home_gaze_shed")
    assert image.content == b"all front"
    image = await async_get_image(hass, "camera.home_gaze_all_cameras")
    assert image.content == b"all front"


async def test_disabled(hass: HomeAssistant, gaze, entry) -> None:
    """A camera without any video here because that is disabled: a repair says so, and switches it on."""
    registry, issue = er.async_get(hass), (DOMAIN, f"cameras_disabled_{entry.entry_id}")
    off = er.RegistryEntryDisabler.USER
    # (One quality of two is a choice.)
    registry.async_update_entity("camera.front_door", disabled_by=off)
    await again(hass, entry)
    assert issue not in ir.async_get(hass).issues
    registry.async_update_entity("camera.front_door_low_resolution", disabled_by=off)
    await again(hass, entry)
    told = ir.async_get(hass).issues[issue]
    assert told.is_fixable and told.translation_placeholders == {
        "cameras": "Front door"
    }
    flow = await async_create_fix_flow(hass, issue[1], told.data)
    flow.hass, flow.data = hass, told.data
    assert (await flow.async_step_init())["type"] == "form"
    assert registry.async_get("camera.front_door").disabled_by
    assert (await flow.async_step_confirm({}))["type"] == "create_entry"
    assert registry.async_get("camera.front_door").disabled_by is None
    await again(hass, entry)
    assert issue not in ir.async_get(hass).issues


async def test_limited(hass: HomeAssistant, gaze, entry) -> None:
    """The token's account doesn't see every camera: a repair says so, and goes when it does."""
    issue = (DOMAIN, f"limited_{entry.entry_id}")
    gaze.limited = {"account": "anna", "cameras": 2}
    await again(hass, entry)
    told = ir.async_get(hass).issues[issue].translation_placeholders
    assert (told["account"], told["count"]) == ("anna", "2")
    assert entry.runtime_data.missing == 2
    gaze.limited = None
    await again(hass, entry)
    assert issue not in ir.async_get(hass).issues
    # An older GAZE doesn't say it, but tells of the camera's sensors. (Once can be one just deleted.)
    away = gaze.cameras.pop(0)
    await again(hass, entry)
    assert issue not in ir.async_get(hass).issues
    await again(hass, entry)
    assert ir.async_get(hass).issues[issue].translation_placeholders["count"] == "1"
    gaze.cameras.append(away)
    await again(hass, entry)
    assert issue not in ir.async_get(hass).issues


async def test_many(hass: HomeAssistant, gaze, entry) -> None:
    """Forty cameras, some called the same: each has its video, and the page shows each."""
    gaze.cameras += [
        camera(f"c-{n}", f"Camera {n // 2}", n % 3 == 0, "h264") for n in range(40)
    ]
    await again(hass, entry)
    server = entry.runtime_data
    shown = describe(hass, server)["cameras"]
    assert len(shown) == 42
    assert all(c["hd"] and not c["without"] for c in shown)
    assert len({c["hd"] for c in shown}) == 42


async def test_never_left_out(hass: HomeAssistant, gaze, entry) -> None:
    """A camera without video here is on the page too, and it says why."""
    registry = er.async_get(hass)
    registry.async_update_entity(
        "camera.yard", disabled_by=er.RegistryEntryDisabler.USER
    )
    registry.async_remove("camera.front_door")
    registry.async_remove("camera.front_door_low_resolution")
    shown = describe(hass, entry.runtime_data)["cameras"]
    assert [(c["name"], c["hd"], c["without"]) for c in shown] == [
        ("Front door", None, "none"),
        ("Yard", None, "disabled"),
    ]


class Helper(CameraWebRTCProvider):
    """Like Home Assistant's go2rtc: it is asked about each camera over the network."""

    domain = "helper"

    def async_is_supported(self, stream_source: str) -> bool:
        """Any."""
        return True

    async def async_register_camera(self, camera) -> None:
        """What takes a moment: the next camera is then added on its own."""
        await asyncio.sleep(0.01)

    async def async_unregister_camera(self, camera) -> None:
        """Nothing."""

    async def async_handle_async_webrtc_offer(self, *args) -> None:
        """Nothing."""

    async def async_on_webrtc_candidate(self, *args) -> None:
        """Nothing."""


async def test_all_with_go2rtc(hass: HomeAssistant, gaze, caplog) -> None:
    """Every camera is added, not only the first, and nothing that Home Assistant will end is used."""
    assert await async_setup_component(hass, "camera", {})
    async_register_webrtc_provider(hass, Helper())
    gaze.cameras += [camera(f"c{n}", f"Camera {n}", True, "h264") for n in range(8)]
    entry = await connect(hass, gaze)
    shown = describe(hass, entry.runtime_data)["cameras"]
    assert [c["without"] for c in shown] == [""] * 10
    states = {hass.states.get(c[q]).state for c in shown for q in ("hd", "sd")}
    assert states == {"recording"}
    through = {dr.async_get(hass).async_get(c["path"]).via_device_id for c in shown}
    assert through == {entry.runtime_data.device_id}
    assert "Error adding" not in caplog.text
    assert "Detected" not in caplog.text
