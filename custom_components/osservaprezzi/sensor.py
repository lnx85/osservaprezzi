"""Price and detail sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    CONF_LATITUDE,
    CONF_LONGITUDE,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from osservaprezzi.models import Fuel

from .compare import SIGNAL_PRICES, is_stale, rank_prices
from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .entity import OsservaprezziEntity, OsservaprezziTimedEntity
from .helpers import describe_hours, fuel_unit

PARALLEL_UPDATES = 0


# Add the sensors, including the fuels that appear later
async def async_setup_entry(
    hass: HomeAssistant,
    entry: OsservaprezziConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    # Add the sensors of the new fuels
    @callback
    def add_new_fuels() -> None:
        fuels = coordinator.fuels
        new = [key for key in fuels if key not in known]
        known.update(new)
        if new:
            async_add_entities(
                FuelPriceSensor(coordinator, key, fuels[key]) for key in new
            )

    # Add the next change once the hours are known
    @callback
    def add_next_change() -> None:
        if coordinator.has_hours and "next_change" not in known:
            known.add("next_change")
            async_add_entities([NextChangeSensor(coordinator)])

    async_add_entities([AddressSensor(coordinator), OpeningHoursSensor(coordinator)])
    add_new_fuels()
    add_next_change()
    entry.async_on_unload(coordinator.async_add_listener(add_next_change))
    entry.async_on_unload(coordinator.async_add_listener(add_new_fuels))


class FuelPriceSensor(OsservaprezziEntity, SensorEntity):
    """Price of a fuel."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 3
    _unrecorded_attributes = frozenset(
        {
            "from_cache",
            "min_30d",
            "max_30d",
            "avg_30d",
            "price_is_stale",
            "rank",
            "stations_compared",
            "lowest_price",
            "lowest_station",
            "average_price",
        }
    )

    # Initialize the sensor
    def __init__(
        self, coordinator: OsservaprezziCoordinator, key: str, fuel: Fuel
    ) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = (
            "fuel_price_self" if fuel.is_self else "fuel_price_served"
        )
        self._attr_translation_placeholders = {"fuel": fuel.name}
        self._attr_native_unit_of_measurement = fuel_unit(fuel)

    # Write the state again when another station changes its prices
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_PRICES, self._async_write_if_added
            )
        )

    # Write the state unless the sensor is being removed
    @callback
    def _async_write_if_added(self) -> None:
        if self.hass is not None and self.enabled:
            self.async_write_ha_state()

    @property
    def _fuel(self) -> Fuel | None:
        return self.coordinator.fuels.get(self._key)

    @property
    def available(self) -> bool:
        return super().available and self._fuel is not None

    @property
    def native_value(self) -> float | None:
        return self._fuel.price if self._fuel else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if (fuel := self._fuel) is None:
            return {}
        attributes = {
            "fuel_id": fuel.fuel_id,
            "fuel_name": fuel.name,
            "is_self": fuel.is_self,
            "insert_date": fuel.insert_date,
            "validity_date": fuel.validity_date,
            "price_is_stale": is_stale(fuel),
            "from_cache": self.coordinator.from_cache,
        }
        if stats := self.coordinator.storage.stats(self._key):
            attributes |= {
                "min_30d": stats.minimum,
                "max_30d": stats.maximum,
                "avg_30d": stats.average,
            }
            if stats.previous is not None:
                delta = round(fuel.price - stats.previous, 3)
                attributes |= {
                    "previous_price": stats.previous,
                    "price_delta": delta,
                    "price_direction": "up" if delta > 0 else "down",
                    "price_changed_at": stats.changed_at,
                }
        return attributes | self._comparison()

    # Compare the price with the same fuel at the other stations
    def _comparison(self) -> dict[str, Any]:
        ranking = rank_prices(self.hass, lambda key, _fuel: key == self._key)
        rank = ranking.rank(self.coordinator)
        if rank is None or len(ranking.prices) < 2:
            return {}
        return {
            "rank": rank,
            "stations_compared": len(ranking.prices),
            "lowest_price": ranking.lowest.fuel.price,
            "lowest_station": ranking.lowest.name,
            "average_price": ranking.average,
        }


class AddressSensor(OsservaprezziEntity, SensorEntity):
    """Address and details of the station."""

    _attr_translation_key = "address"

    # Initialize the sensor
    def __init__(self, coordinator: OsservaprezziCoordinator) -> None:
        super().__init__(coordinator, "address")

    @property
    def native_value(self) -> str | None:
        return (self.coordinator.data.address or "")[:255] or None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        station = self.coordinator.data
        data = self.coordinator.config_entry.data
        attributes = {
            "station_id": station.id,
            "station_name": station.name,
            "brand": station.brand,
            "company": station.company,
            "phone": station.phone,
            "email": station.email,
            "website": station.website,
            "services": [service.description for service in station.services or []],
            ATTR_LATITUDE: data.get(CONF_LATITUDE),
            ATTR_LONGITUDE: data.get(CONF_LONGITUDE),
        }
        return {key: value for key, value in attributes.items() if value}


class OpeningHoursSensor(OsservaprezziTimedEntity, SensorEntity):
    """Opening hours of the current day."""

    _attr_translation_key = "opening_hours"

    # Initialize the sensor
    def __init__(self, coordinator: OsservaprezziCoordinator) -> None:
        super().__init__(coordinator, "opening_hours")

    @property
    def _week(self) -> dict[int, str | None]:
        return {
            hours.day: describe_hours(hours)
            for hours in self.coordinator.data.opening_hours
        }

    @property
    def native_value(self) -> str | None:
        return self._week.get(dt_util.now(self.coordinator.time_zone).isoweekday())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        days = (
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
        )
        return {day: self._week.get(number) for number, day in enumerate(days, 1)}


class NextChangeSensor(OsservaprezziTimedEntity, SensorEntity):
    """Next time the station opens or closes."""

    _attr_translation_key = "next_change"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    # Initialize the sensor
    def __init__(self, coordinator: OsservaprezziCoordinator) -> None:
        super().__init__(coordinator, "next_change")

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.opening_status.next_change

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        status = self.coordinator.opening_status
        if status.next_change is None:
            return {"change_type": None}
        return {"change_type": "closes" if status.is_open else "opens"}
