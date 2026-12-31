"""What Home Assistant's repairs can put right by themselves."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import entity_registry as er


class EnableCameras(RepairsFlow):
    """Switches the cameras' video on again. (Home Assistant loads it within a minute.)"""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> FlowResult:
        """Ask first."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> FlowResult:
        """Do it."""
        data = self.data or {}
        if user_input is None:
            return self.async_show_form(
                step_id="confirm",
                description_placeholders={"cameras": str(data.get("cameras", ""))},
            )
        entry = self.hass.config_entries.async_get_entry(str(data.get("entry_id")))
        if entry and (server := getattr(entry, "runtime_data", None)):
            registry = er.async_get(self.hass)
            for entities in server.disabled(server.data.cameras).values():
                for entity_id in entities:
                    registry.async_update_entity(entity_id, disabled_by=None)
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """The way to put it right."""
    return EnableCameras() if data else ConfirmRepairFlow()
