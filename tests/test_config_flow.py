"""Connecting a GAZE server."""

import pytest

from custom_components.gaze.config_flow import tidy
from custom_components.gaze.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import TOKEN


@pytest.mark.parametrize(
    ("typed", "host", "port"),
    [
        ("192.168.1.20", "192.168.1.20", 8443),
        (" https://192.168.1.20:9443/#live ", "192.168.1.20", 9443),
        ("https://cabin.ts.net/", "cabin.ts.net", 8443),
        ("gaze-pc:9443", "gaze-pc", 9443),
        ("fd00::5", "fd00::5", 8443),
        ("https://[fd00::5]:9443", "fd00::5", 9443),
        ("https://x:notaport/", "", 8443),
    ],
)
def test_address_as_typed(typed: str, host: str, port: int) -> None:
    """The address can be pasted from a browser."""
    got = tidy({"host": typed, "port": 8443, "token": " t ", "verify_ssl": False})
    assert (got["host"], got["port"], got["token"]) == (host, port, "t")


async def test_connect(hass: HomeAssistant, gaze) -> None:
    """Wrong token, wrong port, then right; and not a second time."""
    data = {"host": "127.0.0.1", "port": gaze.port, "token": TOKEN, "verify_ssl": False}
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] is FlowResultType.FORM and not flow["errors"]
    # (The stand-in GAZE runs here too, and says so when Home Assistant refuses its certificate.)
    told = hass.loop.get_exception_handler()
    hass.loop.set_exception_handler(
        lambda loop, context: (
            None
            if isinstance(context.get("exception"), ConnectionResetError)
            else told(loop, context)
        )
    )
    for wrong, errors in (
        ({"token": "gaze_bad"}, {"token": "invalid_auth"}),
        ({"port": 1}, {"base": "cannot_connect"}),
        # (Its certificate is its own: refused if it is to be checked.)
        ({"verify_ssl": True}, {"base": "cannot_connect"}),
        ({"host": "https://"}, {"host": "bad_host"}),
    ):
        flow = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {**data, **wrong}
        )
        assert flow["errors"] == errors
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], data)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert (
        flow["title"] == "Home GAZE"
        and {
            **data,
            "fingerprint": flow["data"]["fingerprint"],
        }
        == flow["data"]
    )
    assert flow["data"]["fingerprint"]
    await hass.async_block_till_done()
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=data
    )
    assert flow["reason"] == "already_configured"


async def test_new_token(hass: HomeAssistant, gaze, entry) -> None:
    """The token was removed in GAZE: Home Assistant asks for another."""
    gaze.token = "gaze_new"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"
    got = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "still wrong"}
    )
    assert got["errors"] == {"token": "invalid_auth"}
    got = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"token": "gaze_new"}
    )
    assert got["reason"] == "reauth_successful" and entry.data["token"] == "gaze_new"
    await hass.async_block_till_done()


async def test_new_address(hass: HomeAssistant, gaze, entry) -> None:
    """The form for another address doesn't give the token away."""
    flow = await entry.start_reconfigure_flow(hass)
    shown = {
        str(k): (k.description or {}).get("suggested_value")
        for k in flow["data_schema"].schema
    }
    assert shown["host"] == "127.0.0.1" and shown["token"] is None
    gaze.token = "gaze_new"
    data = {
        "host": f"https://127.0.0.1:{gaze.port}/",
        "port": 1,
        "token": "gaze_new",
        "verify_ssl": False,
    }
    got = await hass.config_entries.flow.async_configure(flow["flow_id"], data)
    assert got["reason"] == "reconfigure_successful"
    assert (entry.data["host"], entry.data["port"], entry.data["token"]) == (
        "127.0.0.1",
        gaze.port,
        "gaze_new",
    )
    await hass.async_block_till_done()
