"""Diagnostics without personal data."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant

from .coordinator import OsservaprezziConfigEntry

# The coordinates and the name chosen by the user can tell where they live
TO_REDACT = {CONF_LATITUDE, CONF_LONGITUDE, "title"}


# Return the state of a station, without the user's data
async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    storage = coordinator.storage
    entry_data = {
        "title": entry.title,
        "data": dict(entry.data),
        "options": dict(entry.options),
    }
    return {
        "entry": async_redact_data(entry_data, TO_REDACT),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "from_cache": coordinator.from_cache,
            "update_interval": str(coordinator.update_interval),
            "fetched": storage.fetched.isoformat() if storage.fetched else None,
            "tracked_fuels": sorted(coordinator.fuels),
            "has_hours": coordinator.has_hours,
        },
        "price_changes": storage.counts(),
        "station": asdict(coordinator.data) if coordinator.data else None,
    }
