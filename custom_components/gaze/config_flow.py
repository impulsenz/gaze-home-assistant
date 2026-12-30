"""Connecting a GAZE server."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, CONF_VERIFY_SSL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import GazeAuthError, GazeClient, GazeError
from .const import DEFAULT_PORT, DOMAIN

_LOGGER = logging.getLogger(__name__)

SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_TOKEN): SECRET,
        vol.Required(CONF_VERIFY_SSL, default=False): bool,
    }
)


def tidy(data: dict[str, Any]) -> dict[str, Any]:
    """The address as it may be pasted from a browser: https://192.168.1.20:8443/#live."""
    host, port = data[CONF_HOST].strip(), data[CONF_PORT]
    if "://" in host or "/" in host:
        url = urlsplit(host if "://" in host else f"//{host}")
        try:
            host, port = url.hostname or "", url.port or port
        except ValueError:
            host = ""
    elif host.count(":") == 1 and host.rpartition(":")[2].isdigit():
        host, _, given = host.partition(":")
        port = int(given)
    return {
        **data,
        CONF_HOST: host.strip("[]"),
        CONF_PORT: port,
        CONF_TOKEN: data[CONF_TOKEN].strip(),
    }


class GazeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connecting a GAZE server."""

    async def _try(self, data: dict[str, Any]) -> tuple[str, dict[str, str]]:
        """Its name, and what is wrong."""
        if not data[CONF_HOST]:
            return "", {CONF_HOST: "bad_host"}
        client = GazeClient(
            async_get_clientsession(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_TOKEN],
            data[CONF_VERIFY_SSL],
        )
        try:
            status = await client.status()
        except GazeAuthError:
            return "", {CONF_TOKEN: "invalid_auth"}
        except GazeError as err:
            _LOGGER.debug("Can't connect: %s", err)
            return "", {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected")
            return "", {"base": "unknown"}
        return status.get("name") or "GAZE", {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Its address and a token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = tidy(user_input)
            self._async_abort_entries_match(
                {CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT]}
            )
            title, errors = await self._try(data)
            if not errors:
                return self.async_create_entry(title=title, data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """It has another address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = tidy(user_input)
            _, errors = await self._try(data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        # (The saved token isn't sent to the browser.)
        shown = user_input or {k: v for k, v in entry.data.items() if k != CONF_TOKEN}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, shown),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The token doesn't work any more."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Another token."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = tidy({**entry.data, **user_input})
            _, errors = await self._try(data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): SECRET}),
            errors=errors,
        )
