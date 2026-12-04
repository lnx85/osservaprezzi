"""Official registry of the stations."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt
import re
import unicodedata

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.models import GPSCoordinates, Registry, RegistryStation

from .const import DOMAIN

# The registry is published once a day and weighs about 17 MB in memory
REFRESH_INTERVAL = timedelta(hours=6)
KEEP_UNUSED = timedelta(minutes=15)
EARTH_RADIUS = 6371.0


class RegistryCache:
    """Keep the registry in memory only while it is being used."""

    # Initialize the cache
    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._client = Osservaprezzi(async_get_clientsession(hass))
        self._lock = asyncio.Lock()
        self._registry: Registry | None = None
        self._fetched: datetime | None = None
        self._release: CALLBACK_TYPE | None = None
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._stop)

    # Return the registry, downloading it when needed; raise OsservaprezziError
    async def async_get(self) -> Registry:
        async with self._lock:
            now = dt_util.utcnow()
            if self._registry is None or now - self._fetched > REFRESH_INTERVAL:
                registry = await self._client.get_registry(
                    etag=self._registry.etag if self._registry else None,
                    last_modified=(
                        self._registry.last_modified if self._registry else None
                    ),
                )
                self._registry = registry or self._registry
                self._fetched = now
            self._schedule_release()
            return self._registry

    # Forget the registry when nobody used it for a while
    def _schedule_release(self) -> None:
        if self._release is not None:
            self._release()
        self._release = async_call_later(self._hass, KEEP_UNUSED, self._clear)

    # Stop the release timer when Home Assistant stops
    @callback
    def _stop(self, _event: Event) -> None:
        if self._release is not None:
            self._release()
            self._release = None

    # Free the memory taken by the registry
    @callback
    def _clear(self, _now: datetime) -> None:
        self._registry = None
        self._fetched = None
        self._release = None


# Return the distance between two points in km
def distance(first: GPSCoordinates, second: GPSCoordinates) -> float:
    lat1, lon1 = radians(first.latitude), radians(first.longitude)
    lat2, lon2 = radians(second.latitude), radians(second.longitude)
    half = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS * asin(sqrt(half))


# Make names comparable: no case, accents, spaces or apostrophes
def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[\W_]", "", text).casefold()


# Find the stations of a municipality or of a province code
def find_by_place(
    stations: list[RegistryStation], place: str, text: str | None = None
) -> list[RegistryStation]:
    key = normalize_text(place)
    found = [
        station
        for station in stations
        if normalize_text(station.municipality) == key
        or normalize_text(station.province) == key
    ]
    if not found:
        found = [
            station
            for station in stations
            if key and key in normalize_text(station.municipality)
        ]
    if text := normalize_text(text):
        found = [
            station
            for station in found
            if text in normalize_text(f"{station.address} {station.name}")
            or text in normalize_text(station.brand)
        ]
    return sorted(found, key=lambda s: (s.municipality, s.address, s.id))


# Describe a station of the registry in the search results
def registry_label(station: RegistryStation, km: float | None = None) -> str:
    label = " ".join(part for part in (station.brand, station.name) if part)
    place = f"{station.address}, {station.municipality} ({station.province})"
    label = f"{label} · {place}" if label else place
    if km is not None:
        label += f" · {km:.1f} km"
    return label


DATA_REGISTRY: HassKey[RegistryCache] = HassKey(f"{DOMAIN}_registry")


# Return the shared registry cache: config flows can run before async_setup
def registry_cache(hass: HomeAssistant) -> RegistryCache:
    if DATA_REGISTRY not in hass.data:
        hass.data[DATA_REGISTRY] = RegistryCache(hass)
    return hass.data[DATA_REGISTRY]
