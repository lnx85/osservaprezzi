"""Setup and entity tests."""

from __future__ import annotations

import base64
from dataclasses import replace
from datetime import timedelta
import json

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import JSONEncoder
import pytest

from custom_components.osservaprezzi.const import CARD_URL, DOMAIN
from custom_components.osservaprezzi.helpers import (
    describe_hours,
    fuel_unit,
    normalize_brand,
    suggested_name,
)
from osservaprezzi.exceptions import ApiError

from .conftest import PNG, make_fuel, make_station


# Set up the entry
async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


# Return the state of an entity given its key
def state(hass, key, domain="sensor"):
    registry = er.async_get(hass)
    return hass.states.get(registry.async_get_entity_id(domain, DOMAIN, f"11045_{key}"))


async def test_entities(hass, client, entry):
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    price = state(hass, "1_self")
    assert float(price.state) == 1.915
    assert price.name == "Eni Sempione Benzina (Self)"
    assert price.attributes["unit_of_measurement"] == "€/L"
    assert state(hass, "1_served").name == "Eni Sempione Benzina (Served)"
    assert state(hass, "3_served").attributes["unit_of_measurement"] == "€/kg"
    address = state(hass, "address")
    assert address.state.startswith("CORSO SEMPIONE")
    assert address.attributes["latitude"] == 45.0
    assert state(hass, "opening_hours").state == "06:45-12:30, 14:00-19:00"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [device.name for device in devices] == ["Eni Sempione"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_logo(hass, client, entry, hass_client):
    await setup(hass, entry)
    logo = state(hass, "logo", "image")
    http = await hass_client()
    response = await http.get(logo.attributes["entity_picture"])
    assert await response.read() == base64.b64decode(PNG)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert client.get_brands.call_count == 1


async def test_logo_failure(hass, client, entry):
    client.get_brands.side_effect = ApiError
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, "logo", "image").state == "unavailable"


async def test_card(hass, client, entry, hass_client):
    await setup(hass, entry)
    response = await (await hass_client()).get(CARD_URL)
    assert response.status == 200
    assert "osservaprezzi-card" in await response.text()


async def test_fuels_change(hass, client, entry):
    await setup(hass, entry)
    client.get_station.return_value = make_station(
        fuels=[make_fuel(1, "Benzina", 1.8), make_fuel(404, "HVO", 2.1)]
    )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert float(state(hass, "1_self").state) == 1.8
    assert float(state(hass, "404_self").state) == 2.1
    assert state(hass, "3_served").state == "unavailable"


async def test_update_failure_keeps_prices(hass, client, entry, freezer):
    await setup(hass, entry)
    client.get_station.side_effect = ApiError
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert float(state(hass, "1_self").state) == 1.915
    assert state(hass, "1_self").attributes["from_cache"] is True
    # Cached data is dropped after 7 days
    freezer.tick(timedelta(days=7, seconds=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "1_self").state == "unavailable"
    client.get_station.side_effect = None
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "1_self").attributes["from_cache"] is False


async def test_restart_without_service(hass, client, entry, hass_storage):
    await setup(hass, entry)
    original = entry.runtime_data.data
    await hass.config_entries.async_unload(entry.entry_id)
    client.get_station.side_effect = ApiError
    # Read the data as it is written on disk
    key = f"osservaprezzi.station.{entry.entry_id}"
    hass_storage[key] = json.loads(json.dumps(hass_storage[key], cls=JSONEncoder))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data == original
    assert float(state(hass, "1_self").state) == 1.915


async def test_unreadable_storage(hass, client, entry, hass_storage):
    key = f"osservaprezzi.station.{entry.entry_id}"
    hass_storage[key] = {
        "version": 1,
        "key": key,
        "data": {"station": {"id": 1}, "fetched": "x", "prices": [1]},
    }
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED


async def test_remove_entry(hass, client, entry, hass_storage):
    await setup(hass, entry)
    key = f"osservaprezzi.station.{entry.entry_id}"
    assert key in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    assert key not in hass_storage


async def test_price_change(hass, client, entry, freezer):
    freezer.move_to("2026-12-03T12:00:00+00:00")
    await setup(hass, entry)
    attributes = state(hass, "1_self").attributes
    assert "price_direction" not in attributes
    assert attributes["avg_30d"] == 1.915
    assert attributes["price_is_stale"] is False
    freezer.tick(timedelta(days=10))
    client.get_station.return_value = make_station(
        fuels=[make_fuel(1, "Benzina", 1.815)]
    )
    await entry.runtime_data.async_refresh()
    freezer.tick(timedelta(days=10))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    attributes = state(hass, "1_self").attributes
    assert attributes["previous_price"] == 1.915
    assert attributes["price_delta"] == -0.1
    assert attributes["price_direction"] == "down"
    assert attributes["price_changed_at"].isoformat() == "2026-12-13T12:00:00+00:00"
    assert attributes["price_is_stale"] is True
    assert (attributes["min_30d"], attributes["max_30d"]) == (1.815, 1.915)
    assert attributes["avg_30d"] == 1.865
    # After 30 more days only the last price counts, but the change is still known
    freezer.tick(timedelta(days=30))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    attributes = state(hass, "1_self").attributes
    assert (attributes["min_30d"], attributes["max_30d"]) == (1.815, 1.815)
    assert attributes["price_direction"] == "down"


async def test_tracked_fuels(hass, client, entry):
    await setup(hass, entry)
    registry = er.async_get(hass)
    hass.config_entries.async_update_entry(entry, options={"tracked_fuels": ["1_self"]})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    keys = {
        item.unique_id
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert keys == {
        f"11045_{key}"
        for key in (
            "1_self",
            "address",
            "logo",
            "next_change",
            "open",
            "opening_hours",
            "refresh",
        )
    }


async def test_refresh_button(hass, client, entry):
    await setup(hass, entry)
    target = {"entity_id": state(hass, "refresh", "button").entity_id}
    client.get_station.return_value = make_station(fuels=[make_fuel(1, "Benzina", 1.7)])
    await hass.services.async_call("button", "press", target, blocking=True)
    assert float(state(hass, "1_self").state) == 1.7
    client.get_station.side_effect = ApiError
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", target, blocking=True)


async def test_station_removed(hass, client, entry):
    client.get_station.return_value = None
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


def test_helpers():
    assert fuel_unit(make_fuel(99, "BioMetano", 1)) == "€/kg"
    assert fuel_unit(make_fuel(3, "x", 1)) == "€/kg"
    assert fuel_unit(make_fuel(4, "GPL", 1)) == "€/L"
    assert normalize_brand("Agip Eni") == normalize_brand("AgipEni")
    assert suggested_name(make_station()) == "AgipEni CORSO SEMPIONE 35"
    assert suggested_name(make_station(name="Rossi")) == "Rossi"
    hours = make_station().opening_hours[0]
    assert describe_hours(replace(hours, is_closed=True)) == "closed"
    assert describe_hours(replace(hours, is_24h=True)) == "open_24h"
    assert describe_hours(replace(hours, is_unknown=True)) is None
