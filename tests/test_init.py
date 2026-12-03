"""Setup and entity tests."""

from __future__ import annotations

import base64
from dataclasses import replace

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.osservaprezzi.const import CARD_URL, DOMAIN
from custom_components.osservaprezzi.helpers import (
    describe_hours,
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


async def test_update_failure(hass, client, entry):
    await setup(hass, entry)
    client.get_station.side_effect = ApiError
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "1_self").state == "unavailable"


async def test_station_removed(hass, client, entry):
    client.get_station.return_value = None
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


def test_helpers():
    assert normalize_brand("Agip Eni") == normalize_brand("AgipEni")
    assert suggested_name(make_station()) == "AgipEni CORSO SEMPIONE 35"
    assert suggested_name(make_station(name="Rossi")) == "Rossi"
    hours = make_station().opening_hours[0]
    assert describe_hours(replace(hours, is_closed=True)) == "closed"
    assert describe_hours(replace(hours, is_24h=True)) == "open_24h"
    assert describe_hours(replace(hours, is_unknown=True)) is None
