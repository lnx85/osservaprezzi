"""Distributori Carburanti Italia integration for Home Assistant."""

from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from osservaprezzi.exceptions import OsservaprezziError

from .compare import SIGNAL_PRICES
from .const import (
    CARD_FILENAME,
    CARD_URL,
    CONF_LOCATION_CHECKED,
    CONF_TRACKED_FUELS,
    CONF_UPDATE_TIMES,
    DOMAIN,
    LOCATION_RETRY,
    PLATFORMS,
)
from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .logos import DATA_LOGOS, LogoCache
from .registry import registry_cache
from .services import async_setup_services
from .storage import station_store

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


# Register the dashboard card and the logos cache
async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.data[DATA_LOGOS] = LogoCache(hass)
    async_setup_services(hass)
    path = Path(__file__).parent / "frontend" / CARD_FILENAME
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), True)]
    )
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    return True


# Set up a station
async def async_setup_entry(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> bool:
    coordinator = OsservaprezziCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    remove_untracked_fuels(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Let the other stations compare their prices again
    entry.async_on_unload(
        coordinator.async_add_listener(
            lambda: async_dispatcher_send(hass, SIGNAL_PRICES)
        )
    )
    async_dispatcher_send(hass, SIGNAL_PRICES)
    schedule_updates(hass, entry)
    if needs_location(entry):
        entry.async_create_background_task(
            hass, async_find_location(hass, entry), f"{DOMAIN} location"
        )
    return True


# Update the prices at the times chosen in the options
def schedule_updates(hass: HomeAssistant, entry: OsservaprezziConfigEntry) -> None:
    coordinator = entry.runtime_data

    # Start an update
    @callback
    def refresh(_now: datetime) -> None:
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), f"{DOMAIN} scheduled update"
        )

    for value in entry.options.get(CONF_UPDATE_TIMES, []):
        hour, minute = (int(part) for part in value.split(":"))
        entry.async_on_unload(
            async_track_time_change(hass, refresh, hour=hour, minute=minute, second=0)
        )


# Tell whether to look for the position of a station added by its ID
def needs_location(entry: OsservaprezziConfigEntry) -> bool:
    if CONF_LATITUDE in entry.data:
        return False
    checked = dt_util.parse_datetime(entry.data.get(CONF_LOCATION_CHECKED, ""))
    return checked is None or dt_util.utcnow() - checked > LOCATION_RETRY


# Save the position of the station from the official registry
async def async_find_location(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> None:
    try:
        registry = await registry_cache(hass).async_get()
    except OsservaprezziError as err:
        _LOGGER.debug("Unable to read the stations registry: %r", err)
        return
    station_id = entry.runtime_data.station_id
    found = next((s for s in registry.stations if s.id == station_id), None)
    data = {**entry.data, CONF_LOCATION_CHECKED: dt_util.utcnow().isoformat()}
    if found is not None and found.location is not None:
        data.pop(CONF_LOCATION_CHECKED)
        data[CONF_LATITUDE] = found.location.latitude
        data[CONF_LONGITUDE] = found.location.longitude
    hass.config_entries.async_update_entry(entry, data=data)
    entry.runtime_data.async_update_listeners()


# Remove the sensors of the fuels that are no longer tracked
def remove_untracked_fuels(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> None:
    tracked = entry.options.get(CONF_TRACKED_FUELS)
    if not tracked:
        return
    registry = er.async_get(hass)
    prefix = f"{entry.runtime_data.station_id}_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.removeprefix(prefix)
        if key.endswith(("_self", "_served")) and key not in tracked:
            registry.async_remove(entity.entity_id)


# Delete the stored data of a removed station
async def async_remove_entry(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> None:
    await station_store(hass, entry.entry_id).async_remove()
    ir.async_delete_issue(hass, DOMAIN, f"station_gone_{entry.entry_id}")


# Unload a station
async def async_unload_entry(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> bool:
    entry.runtime_data.compared = False
    async_dispatcher_send(hass, SIGNAL_PRICES)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
