"""Registry tests."""

from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.osservaprezzi.const import DOMAIN
from custom_components.osservaprezzi.registry import (
    distance,
    normalize_text,
    registry_cache,
)
from osservaprezzi.exceptions import ApiError
from osservaprezzi.models import GPSCoordinates, Registry

from .conftest import make_registry


# Create an entry added by its ID, without a position
def entry_without_location(station_id: int = 11045, **data) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Eni",
        unique_id=str(station_id),
        data={"station_id": station_id, **data},
    )


# Set up the entry and wait for the position lookup
async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_location_from_registry(hass, client):
    entry = entry_without_location()
    await setup(hass, entry)
    assert entry.data == {"station_id": 11045, "latitude": 45.48, "longitude": 9.16}
    assert hass.states.get("sensor.eni_address").attributes["latitude"] == 45.48
    client.get_registry.reset_mock()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client.get_registry.assert_not_called()


async def test_location_missing(hass, client):
    entry = entry_without_location()
    client.get_registry.return_value = Registry(stations=[], extraction_date=None)
    await setup(hass, entry)
    assert "latitude" not in entry.data
    assert "location_checked" in entry.data
    # Not looked up again before 30 days
    client.get_registry.reset_mock()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client.get_registry.assert_not_called()


async def test_location_error(hass, client):
    client.get_registry.side_effect = ApiError
    entry = entry_without_location()
    await setup(hass, entry)
    assert entry.data == {"station_id": 11045}


async def test_cache(hass, client, freezer):
    cache = registry_cache(hass)
    first = await cache.async_get()
    assert await cache.async_get() is first
    assert client.get_registry.call_count == 1
    # After 6 hours a conditional request keeps the registry when unchanged
    freezer.tick(timedelta(hours=5))
    await cache.async_get()
    freezer.tick(timedelta(hours=1, seconds=1))
    client.get_registry.return_value = None
    assert await cache.async_get() is first
    assert client.get_registry.call_args.kwargs == {"etag": "v1", "last_modified": None}
    # Unused for 15 minutes, it is released
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    client.get_registry.return_value = make_registry()
    await cache.async_get()
    assert client.get_registry.call_args.kwargs == {"etag": None, "last_modified": None}


def test_helpers():
    assert normalize_text("Sant'Angelo Lodigiano") == "santangelolodigiano"
    assert normalize_text("Forlì") == normalize_text("FORLI")
    milan, rome = GPSCoordinates(45.4642, 9.19), GPSCoordinates(41.9028, 12.4964)
    assert 475 < distance(milan, rome) < 480
    assert distance(milan, milan) == 0
