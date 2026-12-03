"""Data update coordinator."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.exceptions import OsservaprezziError
from osservaprezzi.models import Fuel, Station

from .const import (
    CONF_STATION_ID,
    CONF_TRACKED_FUELS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    STALE_PERIOD,
)
from .helpers import fuels_by_key
from .storage import StationStorage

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
        self.storage = StationStorage(hass, entry.entry_id)
        self.from_cache = False
        self._client = Osservaprezzi(async_get_clientsession(hass))

    # Return the fuels to track: none chosen means all
    @property
    def fuels(self) -> dict[str, Fuel]:
        tracked = self.config_entry.options.get(CONF_TRACKED_FUELS)
        return {
            key: fuel
            for key, fuel in fuels_by_key(self.data).items()
            if not tracked or key in tracked
        }

    # Load the stored data
    async def _async_setup(self) -> None:
        await self.storage.async_load()

    # Fetch the station, or keep its last data while the service is unreachable
    async def _async_update_data(self) -> Station:
        try:
            station = await self._client.get_station(self.station_id)
        except OsservaprezziError as err:
            if cached := self._cached_station():
                if not self.from_cache:
                    _LOGGER.warning(
                        "Unable to update station %s, keeping the last data: %r",
                        self.station_id,
                        err,
                    )
                self.from_cache = True
                return cached
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_connect"
            ) from err
        if station is None:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="station_not_found"
            )
        self.from_cache = False
        await self.storage.async_update(station)
        return station

    # Return the last data unless it is too old
    def _cached_station(self) -> Station | None:
        fetched = self.storage.fetched
        if fetched is None or dt_util.utcnow() - fetched > STALE_PERIOD:
            return None
        return self.storage.station
