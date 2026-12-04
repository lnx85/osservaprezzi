"""Config flow."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
import re
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    CONF_NAME,
    CONF_RADIUS,
    CONF_SCAN_INTERVAL,
    CONF_ZONE,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.exceptions import OsservaprezziError
from osservaprezzi.models import GPSCoordinates, Station

from .const import (
    API_MAX_RADIUS,
    CONF_FUEL_TYPE,
    CONF_PLACE,
    CONF_STATION_ID,
    CONF_TEXT,
    CONF_TRACKED_FUELS,
    CONF_UPDATE_TIMES,
    DEFAULT_RADIUS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_RADIUS,
    MAX_RESULTS,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .helpers import fuels_by_key, suggested_name
from .registry import distance, find_by_place, registry_cache, registry_label


@dataclass(frozen=True)
class SearchResult:
    """A station found by a search."""

    label: str
    location: GPSCoordinates | None


# Describe a station in the search results
def station_label(station: Station) -> str:
    label = suggested_name(station)
    if station.brand and station.brand.lower() not in label.lower():
        label = f"{station.brand} {label}"
    if station.distance is not None:
        label += f" · {station.distance:.1f} km"
    prices: dict[str, float] = {}
    for fuel in fuels_by_key(station).values():
        prices[fuel.name] = min(fuel.price, prices.get(fuel.name, fuel.price))
    if prices:
        label += " · " + ", ".join(f"{n} {p:.3f}" for n, p in prices.items())
    return label


# Return the update times as sorted HH:MM values, or None if one is invalid
def parse_update_times(values: list[str]) -> list[str] | None:
    times: set[str] = set()
    for value in values:
        if not value.strip():
            continue
        match = re.fullmatch(r"(\d{1,2})[:.](\d{2})(?::00)?", value.strip())
        if match is None or int(match[1]) > 23 or int(match[2]) > 59:
            return None
        times.add(f"{int(match[1]):02d}:{match[2]}")
    return sorted(times)


class OsservaprezziConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a station."""

    VERSION = 1

    # Initialize the flow
    def __init__(self) -> None:
        self._station: Station | None = None
        self._location: GPSCoordinates | None = None
        self._results: dict[str, SearchResult] = {}
        self._found = 0

    @property
    def _client(self) -> Osservaprezzi:
        return Osservaprezzi(async_get_clientsession(self.hass))

    # Return the options flow
    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OsservaprezziOptionsFlow:
        return OsservaprezziOptionsFlow()

    # Choose how to find the station
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user", menu_options=["zone", "map", "place", "identifier"]
        )

    # Find the station by its ID
    async def async_step_identifier(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await self._async_select(int(user_input[CONF_STATION_ID]))
            if error is None:
                return await self.async_step_confirm()
            errors["base"] = error
        schema = vol.Schema(
            {
                vol.Required(CONF_STATION_ID): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, step=1, mode=selector.NumberSelectorMode.BOX
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="identifier",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    # Search the stations near a zone
    async def async_step_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            zone = self.hass.states.get(user_input[CONF_ZONE])
            if zone is None:
                error = "zone_not_found"
            else:
                error = await self._async_search(
                    GPSCoordinates(
                        zone.attributes[ATTR_LATITUDE], zone.attributes[ATTR_LONGITUDE]
                    ),
                    user_input[CONF_RADIUS],
                    user_input.get(CONF_FUEL_TYPE),
                )
            if error is None:
                return await self.async_step_station()
            errors["base"] = error
        schema: dict[vol.Marker, Any] = {
            vol.Required(CONF_ZONE, default="zone.home"): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
            vol.Required(CONF_RADIUS, default=DEFAULT_RADIUS): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=MAX_RADIUS, step=1, unit_of_measurement="km"
                )
            ),
        }
        schema.update(await self._async_fuel_field())
        return self.async_show_form(
            step_id="zone",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), user_input
            ),
            errors=errors,
        )

    # Search the stations near a point of the map
    async def async_step_map(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            location = user_input[CONF_LOCATION]
            # The map selector works in metres
            radius = location.get(CONF_RADIUS, 0) / 1000
            if not 0 < radius <= MAX_RADIUS:
                error = "invalid_radius"
            else:
                error = await self._async_search(
                    GPSCoordinates(location[CONF_LATITUDE], location[CONF_LONGITUDE]),
                    radius,
                    user_input.get(CONF_FUEL_TYPE),
                )
            if error is None:
                return await self.async_step_station()
            errors["base"] = error
        schema: dict[vol.Marker, Any] = {
            vol.Required(
                CONF_LOCATION,
                default={
                    CONF_LATITUDE: self.hass.config.latitude,
                    CONF_LONGITUDE: self.hass.config.longitude,
                    CONF_RADIUS: DEFAULT_RADIUS * 1000,
                },
            ): selector.LocationSelector(selector.LocationSelectorConfig(radius=True)),
            **await self._async_fuel_field(),
        }
        return self.async_show_form(
            step_id="map",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), user_input
            ),
            errors=errors,
            description_placeholders={"max_radius": str(MAX_RADIUS * 1000)},
        )

    # Search the stations of a municipality or province
    async def async_step_place(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await self._async_search_place(
                user_input[CONF_PLACE], user_input.get(CONF_TEXT)
            )
            if error is None:
                return await self.async_step_station()
            errors["base"] = error
        schema = vol.Schema(
            {
                vol.Required(CONF_PLACE): selector.TextSelector(),
                vol.Optional(CONF_TEXT): selector.TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="place",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
            description_placeholders={"max_results": str(MAX_RESULTS)},
        )

    # Choose one of the stations found
    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_STATION_ID]
            found = self._results[key]
            error = await self._async_select(int(key))
            if error is None:
                self._location = found.location
                return await self.async_step_confirm()
            errors["base"] = error
        options = [
            selector.SelectOptionDict(value=key, label=found.label)
            for key, found in self._results.items()
        ]
        return self.async_show_form(
            step_id="station",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_STATION_ID): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, mode=selector.SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders={
                "count": str(len(options)),
                "total": str(max(self._found, len(options))),
            },
        )

    # Confirm the station and choose its name
    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        station = self._station
        if user_input is not None:
            data: dict[str, Any] = {CONF_STATION_ID: station.id}
            if self._location is not None:
                data[CONF_LATITUDE] = self._location.latitude
                data[CONF_LONGITUDE] = self._location.longitude
            return self.async_create_entry(title=user_input[CONF_NAME], data=data)
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_NAME, default=suggested_name(station)): str}
            ),
            description_placeholders={
                "brand": station.brand or "-",
                "address": station.address or "-",
                "fuels": ", ".join(dict.fromkeys(f.name for f in station.fuels)) or "-",
            },
        )

    # Load a station, returning an error key on failure
    async def _async_select(self, station_id: int) -> str | None:
        await self.async_set_unique_id(str(station_id))
        self._abort_if_unique_id_configured()
        try:
            self._station = await self._client.get_station(station_id)
        except OsservaprezziError:
            return "cannot_connect"
        return None if self._station else "station_not_found"

    # Search the stations not yet added, returning an error key on failure
    async def _async_search(
        self, location: GPSCoordinates, radius: float, fuel_type: str | None
    ) -> str | None:
        if radius > API_MAX_RADIUS:
            if fuel_type:
                return "fuel_radius"
            return await self._async_search_registry(location, radius)
        try:
            stations = await self._client.get_stations(
                location, radius=ceil(radius), fuel_type=fuel_type
            )
        except OsservaprezziError:
            return "cannot_connect"
        configured = self._async_current_ids()
        stations.sort(key=lambda s: float("inf") if s.distance is None else s.distance)
        self._results = {
            str(station.id): SearchResult(station_label(station), station.location)
            for station in stations
            if str(station.id) not in configured
            and (station.distance is None or station.distance <= radius)
        }
        self._found = len(self._results)
        return None if self._results else "no_stations"

    # Search the registry around a point, keeping the closest stations
    async def _async_search_registry(
        self, location: GPSCoordinates, radius: float
    ) -> str | None:
        try:
            registry = await registry_cache(self.hass).async_get()
        except OsservaprezziError:
            return "cannot_connect"
        configured = self._async_current_ids()
        found = sorted(
            (
                (distance(location, station.location), station)
                for station in registry.stations
                if station.location is not None and str(station.id) not in configured
            ),
            key=lambda item: item[0],
        )
        self._results = {
            str(station.id): SearchResult(registry_label(station, km), station.location)
            for km, station in found[:MAX_RESULTS]
            if km <= radius
        }
        self._found = sum(1 for km, _ in found if km <= radius)
        return None if self._results else "no_stations"

    # Search the registry by municipality or province
    async def _async_search_place(self, place: str, text: str | None) -> str | None:
        try:
            registry = await registry_cache(self.hass).async_get()
        except OsservaprezziError:
            return "cannot_connect"
        configured = self._async_current_ids()
        stations = [
            station
            for station in find_by_place(registry.stations, place, text)
            if str(station.id) not in configured
        ]
        if len(stations) > MAX_RESULTS:
            return "too_many_results"
        self._results = {
            str(station.id): SearchResult(registry_label(station), station.location)
            for station in stations
        }
        self._found = len(self._results)
        return None if self._results else "no_stations"

    # Return the optional fuel filter, or no field when the fuels are unavailable
    async def _async_fuel_field(self) -> dict[vol.Marker, Any]:
        try:
            fuels = await self._client.get_fuels()
        except OsservaprezziError:
            return {}
        options = [
            selector.SelectOptionDict(value=str(fuel.id), label=fuel.name)
            for fuel in fuels
        ]
        return {
            vol.Optional(CONF_FUEL_TYPE): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )
        }


class OsservaprezziOptionsFlow(OptionsFlowWithReload):
    """Change the options of a station."""

    # Choose how often to update the prices and which fuels to track
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            times = parse_update_times(user_input.get(CONF_UPDATE_TIMES, []))
            if times is not None:
                return self.async_create_entry(
                    data={
                        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                        CONF_TRACKED_FUELS: user_input.get(CONF_TRACKED_FUELS, []),
                        CONF_UPDATE_TIMES: times,
                    }
                )
            errors[CONF_UPDATE_TIMES] = "invalid_time"
        options = self.config_entry.options
        tracked = options.get(CONF_TRACKED_FUELS, [])
        schema: dict[vol.Marker, Any] = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    unit_of_measurement="min",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(CONF_TRACKED_FUELS, default=tracked): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=self._fuel_options(tracked),
                    multiple=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                CONF_UPDATE_TIMES, default=options.get(CONF_UPDATE_TIMES, [])
            ): selector.TextSelector(selector.TextSelectorConfig(multiple=True)),
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), user_input
            ),
            errors=errors,
        )

    # Return the fuels of the station, plus the chosen ones it no longer sells
    def _fuel_options(self, tracked: list[str]) -> list[selector.SelectOptionDict]:
        labels = {key: key for key in tracked}
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is not None and coordinator.data is not None:
            for key, fuel in fuels_by_key(coordinator.data).items():
                mode = "Self" if fuel.is_self else "Servito"
                labels[key] = f"{fuel.name} ({mode})"
        return [
            selector.SelectOptionDict(value=key, label=label)
            for key, label in sorted(labels.items(), key=lambda item: item[1])
        ]
