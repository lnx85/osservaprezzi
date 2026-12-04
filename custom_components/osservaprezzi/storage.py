"""Storage of the last station data and of the price history."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from osservaprezzi.models import Fuel, GPSCoordinates, OpeningHours, Service, Station

from .const import DOMAIN, HISTORY_PERIOD
from .helpers import fuels_by_key

_LOGGER = logging.getLogger(__name__)

type PricePoint = tuple[datetime, float]


@dataclass(frozen=True)
class PriceStats:
    """Statistics of a price."""

    previous: float | None
    changed_at: datetime | None
    minimum: float
    maximum: float
    average: float


# Return the storage of a station
def station_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.station.{entry_id}")


# Parse a date, refusing the ones without a time zone
def parse_date(value: str) -> datetime:
    date = dt_util.parse_datetime(value, raise_on_error=True)
    if date.tzinfo is None:
        raise ValueError("Missing time zone")
    return date


# Rebuild a station from its stored data
def station_from_storage(data: dict[str, Any]) -> Station:
    # Rebuild a fuel
    def fuel(item: dict[str, Any]) -> Fuel:
        dates = {
            key: parse_date(item[key]) if item[key] else None
            for key in ("insert_date", "validity_date")
        }
        return Fuel(**{**item, **dates})

    return Station(
        **{
            **data,
            "fuels": [fuel(item) for item in data["fuels"]],
            "location": (
                GPSCoordinates(**data["location"]) if data["location"] else None
            ),
            "insert_date": (
                parse_date(data["insert_date"]) if data["insert_date"] else None
            ),
            "services": [Service(**item) for item in data["services"] or []],
            "opening_hours": [OpeningHours(**item) for item in data["opening_hours"]],
        }
    )


class StationStorage:
    """Keep the last station data and the changes of its prices."""

    # Initialize the storage
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = station_store(hass, entry_id)
        self.station: Station | None = None
        self.fetched: datetime | None = None
        self._points: dict[str, list[PricePoint]] = {}

    # Load the stored data, ignoring the parts that cannot be read
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        try:
            self._points = {
                key: [(parse_date(date), float(price)) for date, price in points]
                for key, points in data["prices"].items()
            }
        except AttributeError, KeyError, TypeError, ValueError:
            self._points = {}
        try:
            self.station = station_from_storage(data["station"])
            self.fetched = parse_date(data["fetched"])
        except AttributeError, KeyError, TypeError, ValueError:
            self.station = self.fetched = None

    # Store a station and the changes of its prices
    async def async_update(self, station: Station) -> None:
        now = dt_util.utcnow()
        self.station = station
        self.fetched = now
        for key, fuel in fuels_by_key(station).items():
            points = self._points.setdefault(key, [])
            if fuel.price > 0 and (not points or points[-1][1] != fuel.price):
                points.append((now, fuel.price))
        self._prune(now)
        await self._store.async_save(
            {
                "station": asdict(station),
                "fetched": now.isoformat(),
                "prices": {
                    key: [(date.isoformat(), price) for date, price in points]
                    for key, points in self._points.items()
                },
            }
        )

    # Drop the old prices, keeping the last two and the one valid at the start
    def _prune(self, now: datetime) -> None:
        start = now - HISTORY_PERIOD
        for key, points in self._points.items():
            old = sum(date <= start for date, _price in points)
            first = max(0, min(old - 1, len(points) - 2))
            self._points[key] = points[first:]

    # Return how many prices are stored for each fuel
    def counts(self) -> dict[str, int]:
        return {key: len(points) for key, points in self._points.items()}

    # Return the statistics of a fuel
    def stats(self, key: str) -> PriceStats | None:
        points = self._points.get(key)
        if not points:
            return None
        now = dt_util.utcnow()
        start = now - HISTORY_PERIOD
        ends = [date for date, _price in points[1:]] + [now]
        weights: list[tuple[float, timedelta]] = []
        for (date, price), end in zip(points, ends, strict=True):
            if end > start or date == points[-1][0]:
                weights.append((price, max(end - max(date, start), timedelta())))
        total = sum((time for _price, time in weights), timedelta())
        prices = [price for price, _time in weights]
        average = (
            sum(price * (time / total) for price, time in weights)
            if total
            else prices[-1]
        )
        changed = len(points) > 1
        return PriceStats(
            previous=points[-2][1] if changed else None,
            changed_at=points[-1][0] if changed else None,
            minimum=min(prices),
            maximum=max(prices),
            average=round(average, 3),
        )
