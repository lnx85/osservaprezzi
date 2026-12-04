"""Guided fixes."""

from __future__ import annotations

from typing import Any

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
import voluptuous as vol


class StationGoneFlow(RepairsFlow):
    """Remove a station that the service no longer knows."""

    # Initialize the flow
    def __init__(self, entry_id: str, placeholders: dict[str, str]) -> None:
        self._entry_id = entry_id
        self._placeholders = placeholders

    # Start from the confirmation
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    # Remove the station once the user confirms
    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        if user_input is not None:
            if self.hass.config_entries.async_get_entry(self._entry_id):
                await self.hass.config_entries.async_remove(self._entry_id)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=self._placeholders,
        )


# Create the fix of an issue
async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    data = data or {}
    placeholders = {
        "station": str(data.get("station", "")),
        "station_id": str(data.get("station_id", "")),
    }
    return StationGoneFlow(str(data.get("entry_id", "")), placeholders)
