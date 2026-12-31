"""Connecting a GAZE server."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import GazeAuthError, GazeClient, GazeError, fingerprint
from .const import (
    CONF_FINGERPRINT,
    CONF_GRID_QUALITY,
    CONF_OPEN_QUALITY,
    CONF_PHONES,
    CONF_SHOW,
    CONF_SIDEBAR,
    DEFAULT_PORT,
    DEFAULTS,
    DOMAIN,
    HD,
    SD,
    SHOW,
)
from .coordinator import GazeConfigEntry
from .phones import phones

_LOGGER = logging.getLogger(__name__)

SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# What of it is shown again when it is changed.
SHOWN = (CONF_HOST, CONF_PORT, CONF_VERIFY_SSL)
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


def phone_choice(hass: HomeAssistant, saved: list[str]) -> SelectSelector:
    """The phones with the Home Assistant app. (One that is chosen and gone can be taken out.)"""
    there = {s: s for s in saved} | phones(hass)
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=k, label=v) for k, v in there.items()],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


def one_of(options: list[str], key: str, multiple: bool = False) -> SelectSelector:
    """A choice, with the words for it from the translations."""
    return SelectSelector(
        SelectSelectorConfig(
            options=options,
            translation_key=key,
            multiple=multiple,
            mode=SelectSelectorMode.LIST,
        )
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
        # (Found out anew by `_try`.)
        CONF_FINGERPRINT: None,
    }


class GazeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connecting a GAZE server."""

    _title = ""
    _data: dict[str, Any]

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: GazeConfigEntry) -> GazeOptionsFlow:
        """What can be chosen later."""
        return GazeOptionsFlow()

    async def _try(self, data: dict[str, Any]) -> tuple[str, dict[str, str]]:
        """Its name, and what is wrong. From here on its certificate has to stay the same."""
        if not data[CONF_HOST]:
            return "", {CONF_HOST: "bad_host"}
        if not data[CONF_VERIFY_SSL]:
            try:
                data[CONF_FINGERPRINT] = await fingerprint(
                    data[CONF_HOST], data[CONF_PORT]
                )
            except GazeError as err:
                _LOGGER.debug("Can't connect: %s", err)
                return "", {"base": "cannot_connect"}
        client = GazeClient(
            async_get_clientsession(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_TOKEN],
            data[CONF_VERIFY_SSL],
            data[CONF_FINGERPRINT],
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
                self._title, self._data = title, data
                if phones(self.hass):
                    return await self.async_step_phones()
                return self.async_create_entry(title=title, data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_phones(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Who gets GAZE's alerts."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._title, data=self._data, options={**DEFAULTS, **user_input}
            )
        return self.async_show_form(
            step_id="phones",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_PHONES, default=[]): phone_choice(self.hass, []),
                }
            ),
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
        shown = user_input or {k: v for k, v in entry.data.items() if k in SHOWN}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, shown),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The token doesn't work any more, or GAZE has another certificate."""
        if known := entry_data.get(CONF_FINGERPRINT):
            try:
                now = await fingerprint(entry_data[CONF_HOST], entry_data[CONF_PORT])
            except GazeError:
                now = known
            if now != known and not entry_data[CONF_VERIFY_SSL]:
                return await self.async_step_certificate()
        return await self.async_step_reauth_confirm()

    async def async_step_certificate(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Is that still the same GAZE?"""
        entry = self._get_reauth_entry()
        if user_input is None:
            return self.async_show_form(
                step_id="certificate",
                description_placeholders={"host": entry.data[CONF_HOST]},
            )
        data = tidy(dict(entry.data))
        _, errors = await self._try(data)
        if CONF_TOKEN in errors:
            return await self.async_step_reauth_confirm()
        if errors:
            return self.async_show_form(
                step_id="certificate",
                description_placeholders={"host": entry.data[CONF_HOST]},
                errors=errors,
            )
        return self.async_update_reload_and_abort(entry, data=data)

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


class GazeOptionsFlow(OptionsFlow):
    """Phones, the page in the sidebar, and the quality of the video there."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """All of it on one page."""
        if user_input is not None:
            # (A list with nothing chosen may not be sent at all.)
            return self.async_create_entry(
                data={CONF_PHONES: [], CONF_SHOW: [], **user_input}
            )
        now = {**DEFAULTS, **self.config_entry.options}
        quality = one_of([SD, HD], "quality")
        schema = vol.Schema(
            {
                vol.Optional(CONF_PHONES): phone_choice(self.hass, now[CONF_PHONES]),
                vol.Required(CONF_SIDEBAR): BooleanSelector(),
                vol.Required(CONF_GRID_QUALITY): quality,
                vol.Required(CONF_OPEN_QUALITY): quality,
                vol.Optional(CONF_SHOW): one_of(SHOW, "show", True),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, now)
        )
