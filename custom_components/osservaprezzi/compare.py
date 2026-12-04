"""Comparison of the prices among the stations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from statistics import fmean
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from osservaprezzi.models import Fuel

from .const import DOMAIN, STALE_PERIOD

if TYPE_CHECKING:
    from .coordinator import OsservaprezziCoordinator

SIGNAL_PRICES = f"{DOMAIN}_prices"


@dataclass(frozen=True)
class StationPrice:
    """Price of a fuel at one of the stations."""

    coordinator: OsservaprezziCoordinator
    key: str
    fuel: Fuel

    @property
    def name(self) -> str:
        return self.coordinator.config_entry.title


@dataclass(frozen=True)
class Ranking:
    """Prices of a fuel at the stations, the lowest first."""

    prices: list[StationPrice]

    @property
    def lowest(self) -> StationPrice:
        return self.prices[0]

    @property
    def average(self) -> float:
        return round(fmean(item.fuel.price for item in self.prices), 3)

    # Return the position of a station, starting from 1
    def rank(self, coordinator: OsservaprezziCoordinator) -> int | None:
        prices = [item.fuel.price for item in self.prices]
        for item in self.prices:
            if item.coordinator is coordinator:
                return prices.index(item.fuel.price) + 1
        return None


# Tell whether a price was reported too long ago to be compared
def is_stale(fuel: Fuel, now: datetime | None = None) -> bool:
    date = fuel.insert_date or fuel.validity_date
    return date is not None and (now or dt_util.utcnow()) - date > STALE_PERIOD


# Rank the recent prices of the loaded stations that match a fuel
def rank_prices(hass: HomeAssistant, match: Callable[[str, Fuel], bool]) -> Ranking:
    now = dt_util.utcnow()
    prices = [
        StationPrice(coordinator, key, fuel)
        for coordinator in active_coordinators(hass)
        for key, fuel in coordinator.fuels.items()
        if match(key, fuel) and not is_stale(fuel, now)
    ]
    prices.sort(key=lambda item: (item.fuel.price, item.name))
    return Ranking(prices)


# Return the stations with data, including one that is finishing its setup
def active_coordinators(hass: HomeAssistant) -> list[OsservaprezziCoordinator]:
    coordinators = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator is not None and coordinator.compared and coordinator.data:
            coordinators.append(coordinator)
    return coordinators


# Return the device of a station
def station_device_id(hass: HomeAssistant, entry_id: str) -> str | None:
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry_id)
    return devices[0].id if devices else None


# Make fuel names comparable
def normalize_fuel(name: str) -> str:
    return " ".join(name.split()).casefold()
