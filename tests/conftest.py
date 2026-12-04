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
    Registry,
    RegistryStation,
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


# Create a station of the registry
def make_registry_station(station_id: int, municipality: str, **changes):
    data = {
        "id": station_id,
        "operator": "Octan",
        "brand": "Agip Eni",
        "type": "Stradale",
        "name": f"Stazione {station_id}",
        "address": f"VIA ROMA {station_id}",
        "municipality": municipality,
        "province": "MI",
        "location": GPSCoordinates(45.0 + station_id / 100, 9.0),
    }
    return RegistryStation(**{**data, **changes})


# Create the registry: station 2 is 2.2 km away, 11045 is far, 4 has no position
def make_registry() -> Registry:
    return Registry(
        stations=[
            make_registry_station(
                11045, "MILANO", location=GPSCoordinates(45.48, 9.16)
            ),
            make_registry_station(2, "MILANO"),
            make_registry_station(
                3,
                "SANT'ANGELO LODIGIANO",
                province="LO",
                location=GPSCoordinates(41.9, 12.5),
            ),
            make_registry_station(4, "MILANO", location=None, address="CORSO COMO 1"),
        ],
        extraction_date=None,
        etag="v1",
    )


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
    mock.get_registry.return_value = make_registry()
    names = ("get_station", "get_stations", "get_fuels", "get_brands", "get_registry")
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


# Create a second station, cheaper for Benzina self
def cheap_station(**changes):
    fuels = [make_fuel(1, "Benzina", 1.799), make_fuel(4, "GPL", 0.7)]
    return make_station(id=2, fuels=fuels, **changes)


# Set up the two stations
@pytest.fixture
async def stations(hass, client, entry, freezer):
    freezer.move_to("2026-12-04 10:00:00+00:00")
    data = {11045: make_station(), 2: cheap_station()}
    client.get_station.side_effect = lambda station_id: data[station_id]
    other = MockConfigEntry(
        domain=DOMAIN,
        title="Tamoil",
        unique_id="2",
        data={"station_id": 2, "latitude": 45.1, "longitude": 9.1},
    )
    for item in (entry, other):
        item.add_to_hass(hass)
        await hass.config_entries.async_setup(item.entry_id)
    await hass.async_block_till_done()
    return data, other
