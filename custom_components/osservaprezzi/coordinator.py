"""Data update coordinator."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.exceptions import OsservaprezziError
from osservaprezzi.models import Station

from .const import CONF_STATION_ID, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type OsservaprezziConfigEntry = ConfigEntry[OsservaprezziCoordinator]


class OsservaprezziCoordinator(DataUpdateCoordinator[Station]):
    """Keep a station up to date."""

    config_entry: OsservaprezziConfigEntry

    # Initialize the coordinator
    def __init__(self, hass: HomeAssistant, entry: OsservaprezziConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_STATION_ID]}",
            update_interval=timedelta(
                minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.station_id: int = entry.data[CONF_STATION_ID]
        self._client = Osservaprezzi(async_get_clientsession(hass))

    # Fetch the station
    async def _async_update_data(self) -> Station:
        try:
            station = await self._client.get_station(self.station_id)
        except OsservaprezziError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_connect"
            ) from err
        if station is None:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="station_not_found"
            )
        return station
