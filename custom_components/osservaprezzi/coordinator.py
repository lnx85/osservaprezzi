"""Data update coordinator."""

from __future__ import annotations

from datetime import timedelta, tzinfo
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.exceptions import OsservaprezziError
from osservaprezzi.models import Fuel, Station

from .compare import station_device_id
from .const import (
    CONF_STATION_ID,
    CONF_TRACKED_FUELS,
    CONF_UPDATE_TIMES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENT_PRICE_CHANGED,
    STALE_PERIOD,
    STATION_GONE_AFTER,
    TIME_ZONE,
)
from .helpers import fuels_by_key
from .schedule import OpeningStatus, has_hours, opening_status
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
            # With chosen times the updates are scheduled in __init__.py
            update_interval=(
                None
                if entry.options.get(CONF_UPDATE_TIMES)
                else timedelta(
                    minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                )
            ),
        )
        self.station_id: int = entry.data[CONF_STATION_ID]
        self.storage = StationStorage(hass, entry.entry_id)
        self.from_cache = False
        self.compared = True
        self.time_zone: tzinfo = dt_util.UTC
        self._client = Osservaprezzi(async_get_clientsession(hass))

    # Return the fuels to track: none chosen means all
    @property
    def fuels(self) -> dict[str, Fuel]:
        return self._tracked(self.data)

    # Return the tracked fuels of a station
    def _tracked(self, station: Station | None) -> dict[str, Fuel]:
        if station is None:
            return {}
        tracked = self.config_entry.options.get(CONF_TRACKED_FUELS)
        return {
            key: fuel
            for key, fuel in fuels_by_key(station).items()
            if not tracked or key in tracked
        }

    # Tell whether the station publishes its opening hours
    @property
    def has_hours(self) -> bool:
        return has_hours(self.data.opening_hours)

    # Return the current opening status
    @property
    def opening_status(self) -> OpeningStatus:
        return opening_status(self.data.opening_hours, dt_util.utcnow(), self.time_zone)

    # Load the stored data and the time zone of the stations
    async def _async_setup(self) -> None:
        self.time_zone = await dt_util.async_get_time_zone(TIME_ZONE) or self.time_zone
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
            self._report_missing()
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="station_not_found"
            )
        self.from_cache = False
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        self._fire_price_changes(self.data or self.storage.station, station)
        await self.storage.async_update(station)
        return station

    # Fire an event for every tracked price that changed
    def _fire_price_changes(self, previous: Station | None, station: Station) -> None:
        before = self._tracked(previous)
        if not before:
            return
        device_id = station_device_id(self.hass, self.config_entry.entry_id)
        entities = er.async_get(self.hass)
        for key, fuel in self._tracked(station).items():
            old = before.get(key)
            if old is None or old.price == fuel.price:
                continue
            self.hass.bus.async_fire(
                EVENT_PRICE_CHANGED,
                {
                    "entity_id": entities.async_get_entity_id(
                        "sensor", DOMAIN, f"{self.station_id}_{key}"
                    ),
                    "device_id": device_id,
                    "station_id": self.station_id,
                    "station": self.config_entry.title,
                    "fuel": fuel.name,
                    "fuel_id": fuel.fuel_id,
                    "is_self": fuel.is_self,
                    "previous_price": old.price,
                    "price": fuel.price,
                    "delta": round(fuel.price - old.price, 3),
                },
            )

    @property
    def issue_id(self) -> str:
        return f"station_gone_{self.config_entry.entry_id}"

    # Suggest removing a station the service has not known for a while
    def _report_missing(self) -> None:
        fetched = self.storage.fetched
        if fetched is not None and dt_util.utcnow() - fetched < STATION_GONE_AFTER:
            return
        placeholders = {
            "station": self.config_entry.title,
            "station_id": str(self.station_id),
        }
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self.issue_id,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="station_gone",
            translation_placeholders=placeholders,
            data={"entry_id": self.config_entry.entry_id, **placeholders},
        )

    # Return the last data unless it is too old
    def _cached_station(self) -> Station | None:
        fetched = self.storage.fetched
        if fetched is None or dt_util.utcnow() - fetched > STALE_PERIOD:
            return None
        return self.storage.station
