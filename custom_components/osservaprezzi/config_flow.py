"""Config flow."""

from __future__ import annotations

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
    CONF_FUEL_TYPE,
    CONF_STATION_ID,
    DEFAULT_RADIUS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_RADIUS,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .helpers import fuels_by_key, suggested_name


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


class OsservaprezziConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a station."""

    VERSION = 1

    # Initialize the flow
    def __init__(self) -> None:
        self._station: Station | None = None
        self._location: GPSCoordinates | None = None
        self._results: dict[str, Station] = {}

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
        return self.async_show_menu(step_id="user", menu_options=["zone", "identifier"])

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
            error = await self._async_search(user_input)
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
        # The fuel filter is optional: go on without it when unavailable
        if fuels := await self._async_fuel_options():
            schema[vol.Optional(CONF_FUEL_TYPE)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=fuels, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )
        return self.async_show_form(
            step_id="zone",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), user_input
            ),
            errors=errors,
        )

    # Choose one of the stations found
    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            found = self._results[user_input[CONF_STATION_ID]]
            error = await self._async_select(found.id)
            if error is None:
                self._location = found.location
                return await self.async_step_confirm()
            errors["base"] = error
        options = [
            selector.SelectOptionDict(value=key, label=station_label(station))
            for key, station in self._results.items()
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
            description_placeholders={"count": str(len(options))},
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
    async def _async_search(self, user_input: dict[str, Any]) -> str | None:
        zone = self.hass.states.get(user_input[CONF_ZONE])
        if zone is None:
            return "zone_not_found"
        try:
            stations = await self._client.get_stations(
                GPSCoordinates(
                    zone.attributes[ATTR_LATITUDE], zone.attributes[ATTR_LONGITUDE]
                ),
                radius=int(user_input[CONF_RADIUS]),
                fuel_type=user_input.get(CONF_FUEL_TYPE),
            )
        except OsservaprezziError:
            return "cannot_connect"
        configured = self._async_current_ids()
        stations.sort(key=lambda s: float("inf") if s.distance is None else s.distance)
        self._results = {
            str(station.id): station
            for station in stations
            if str(station.id) not in configured
        }
        return None if self._results else "no_stations"

    # Return the fuels that can filter the search
    async def _async_fuel_options(self) -> list[selector.SelectOptionDict]:
        try:
            fuels = await self._client.get_fuels()
        except OsservaprezziError:
            return []
        return [
            selector.SelectOptionDict(value=str(fuel.id), label=fuel.name)
            for fuel in fuels
        ]


class OsservaprezziOptionsFlow(OptionsFlowWithReload):
    """Change the options of a station."""

    # Choose how often to update the prices
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )
        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCAN_INTERVAL, default=current
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL,
                            max=MAX_SCAN_INTERVAL,
                            step=1,
                            unit_of_measurement="min",
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    )
                }
            ),
        )
