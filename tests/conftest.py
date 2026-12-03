"""Common fixtures."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.osservaprezzi.const import DOMAIN
from osservaprezzi.models import (
    Brand,
    Fuel,
    GPSCoordinates,
    Marker,
    OpeningHours,
    Station,
)

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


# Create a fuel
def make_fuel(fuel_id: int, name: str, price: float, is_self: bool = True) -> Fuel:
    date = datetime(2026, 12, 3, 12, tzinfo=UTC)
    return Fuel(fuel_id * 10, price, name, fuel_id, is_self, date, date)


# Create a station
def make_station(**changes) -> Station:
    data = {
        "id": 11045,
        "name": "8052",
        "description": "8052",
        "fuels": [
            make_fuel(1, "Benzina", 1.915),
            make_fuel(1, "Benzina", 2.015, False),
            make_fuel(3, "Metano", 1.5, False),
        ],
        "location": None,
        "insert_date": None,
        "address": "CORSO SEMPIONE 35 - 20145 MILANO (MI)",
        "brand": "AgipEni",
        "email": "",
        "website": "",
        "phone": "02",
        "company": "Octan",
        "services": [],
        "opening_hours": [
            OpeningHours(
                id=day,
                day=day,
                morning_open="06:45",
                morning_close="12:30",
                afternoon_open="14:00",
                afternoon_close="19:00",
                is_continuous=False,
                continuous_open=None,
                continuous_close=None,
                is_24h=False,
                is_closed=False,
                is_unknown=False,
                is_served=False,
                is_self=True,
            )
            for day in range(1, 9)
        ],
    }
    return Station(**{**data, **changes})


# Load the integration from this repository
@pytest.fixture(autouse=True)
def enable_integration(enable_custom_integrations: None) -> None:
    return


# Replace the API client
@pytest.fixture
def client() -> Generator[AsyncMock]:
    path = "osservaprezzi.client.Osservaprezzi."
    mock = AsyncMock()
    mock.get_station.return_value = make_station()
    mock.get_stations.side_effect = lambda *args, **kwargs: [
        make_station(id=2, distance=3.0, address=None),
        make_station(
            id=11045, distance=1.0, address=None, location=GPSCoordinates(45.0, 9.0)
        ),
    ]
    mock.get_fuels.return_value = [Fuel("1-x", 0, "Benzina", 0, False, None, None)]
    mock.get_brands.return_value = [Brand(1, "Agip Eni", [Marker("logo", "png", PNG)])]
    names = ("get_station", "get_stations", "get_fuels", "get_brands")
    patches = [patch(path + name, getattr(mock, name)) for name in names]
    for item in patches:
        item.start()
    yield mock
    for item in patches:
        item.stop()


# Create a config entry
@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Eni Sempione",
        unique_id="11045",
        data={"station_id": 11045, "latitude": 45.0, "longitude": 9.0},
    )
