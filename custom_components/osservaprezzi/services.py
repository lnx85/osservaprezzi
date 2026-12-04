"""Actions of the integration."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
import voluptuous as vol

from osservaprezzi.models import Fuel

from .compare import normalize_fuel, rank_prices, station_device_id
from .const import DOMAIN

SERVICE_COMPARE = "compare_stations"
SERVICE_REFRESH = "refresh_prices"
ATTR_FUEL = "fuel"
ATTR_MODE = "mode"
MODES = ("any", "self", "served")

COMPARE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_FUEL): cv.string,
        vol.Optional(ATTR_MODE, default="any"): vol.In(MODES),
    }
)
REFRESH_SCHEMA = vol.Schema(
    {vol.Optional(ATTR_DEVICE_ID, default=[]): vol.All(cv.ensure_list, [cv.string])}
)


# Register the actions
@callback
def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(
        DOMAIN,
        SERVICE_COMPARE,
        _async_compare,
        schema=COMPARE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_REFRESH, _async_refresh, schema=REFRESH_SCHEMA
    )


# Return the stations sorted by the price of a fuel
async def _async_compare(call: ServiceCall) -> ServiceResponse:
    name = normalize_fuel(call.data[ATTR_FUEL])
    mode = call.data[ATTR_MODE]

    # Tell whether a fuel is the requested one
    def match(_key: str, fuel: Fuel) -> bool:
        if mode != "any" and fuel.is_self != (mode == "self"):
            return False
        return normalize_fuel(fuel.name) == name

    ranking = rank_prices(call.hass, match)
    if not ranking.prices:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="fuel_not_found",
            translation_placeholders={ATTR_FUEL: call.data[ATTR_FUEL]},
        )
    stations: list[dict[str, Any]] = []
    for item in ranking.prices:
        station_id = item.coordinator.station_id
        updated = item.fuel.insert_date or item.fuel.validity_date
        stations.append(
            {
                "station": item.name,
                "station_id": station_id,
                "device_id": station_device_id(
                    call.hass, item.coordinator.config_entry.entry_id
                ),
                "fuel": item.fuel.name,
                "is_self": item.fuel.is_self,
                "price": item.fuel.price,
                "updated": updated.isoformat() if updated else None,
            }
        )
    return {
        "lowest_price": ranking.lowest.fuel.price,
        "average_price": ranking.average,
        "stations": stations,
    }


# Update the prices of some stations, or of all of them
async def _async_refresh(call: ServiceCall) -> None:
    devices = dr.async_get(call.hass)
    entry_ids: set[str] | None = None
    if call.data[ATTR_DEVICE_ID]:
        entry_ids = set()
        for device_id in call.data[ATTR_DEVICE_ID]:
            device = devices.async_get(device_id)
            if device is None or not any(
                domain == DOMAIN for domain, _ in device.identifiers
            ):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="device_not_found",
                    translation_placeholders={ATTR_DEVICE_ID: device_id},
                )
            entry_ids.update(device.config_entries)
    coordinators = [
        entry.runtime_data
        for entry in call.hass.config_entries.async_loaded_entries(DOMAIN)
        if entry_ids is None or entry.entry_id in entry_ids
    ]
    await asyncio.gather(*(coordinator.async_refresh() for coordinator in coordinators))
