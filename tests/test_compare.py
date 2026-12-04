"""Price comparison, event and actions tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from homeassistant.exceptions import ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.osservaprezzi.compare import station_device_id
from custom_components.osservaprezzi.const import DOMAIN, EVENT_PRICE_CHANGED

from .conftest import cheap_station, make_fuel, make_station

OLD = datetime(2026, 11, 1, tzinfo=UTC)


async def test_ranking(hass, entry, stations):
    data, other = stations
    price = hass.states.get("sensor.eni_sempione_benzina_self")
    assert price.attributes["rank"] == 2
    assert price.attributes["stations_compared"] == 2
    assert price.attributes["lowest_price"] == 1.799
    assert price.attributes["lowest_station"] == "Tamoil"
    assert price.attributes["average_price"] == 1.857
    assert hass.states.get("sensor.tamoil_benzina_self").attributes["rank"] == 1
    # A fuel sold by one station only is not compared
    assert "rank" not in hass.states.get("sensor.tamoil_gpl_self").attributes
    # A stale price is left out
    stale = replace(make_fuel(1, "Benzina", 1.7), insert_date=OLD, validity_date=OLD)
    data[2] = make_station(id=2, fuels=[stale])
    await other.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert "rank" not in hass.states.get("sensor.eni_sempione_benzina_self").attributes
    # Unloading a station updates the others
    data[2] = cheap_station()
    await other.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.eni_sempione_benzina_self").attributes["rank"] == 2
    await hass.config_entries.async_unload(other.entry_id)
    await hass.async_block_till_done()
    assert "rank" not in hass.states.get("sensor.eni_sempione_benzina_self").attributes


async def test_price_event(hass, entry, stations):
    data, _other = stations
    events = async_capture_events(hass, EVENT_PRICE_CHANGED)
    await entry.runtime_data.async_refresh()
    assert events == []
    data[11045] = make_station(
        fuels=[make_fuel(1, "Benzina", 1.899), make_fuel(3, "Metano", 1.5, False)]
    )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(events) == 1
    device_id = station_device_id(hass, entry.entry_id)
    assert events[0].data == {
        "entity_id": "sensor.eni_sempione_benzina_self",
        "device_id": device_id,
        "station_id": 11045,
        "station": "Eni Sempione",
        "fuel": "Benzina",
        "fuel_id": 1,
        "is_self": True,
        "previous_price": 1.915,
        "price": 1.899,
        "delta": -0.016,
    }


async def test_compare_action(hass, stations):
    response = await hass.services.async_call(
        DOMAIN,
        "compare_stations",
        {"fuel": " benzina "},
        blocking=True,
        return_response=True,
    )
    assert response["lowest_price"] == 1.799
    assert [(s["station"], s["price"]) for s in response["stations"]] == [
        ("Tamoil", 1.799),
        ("Eni Sempione", 1.915),
        ("Eni Sempione", 2.015),
    ]
    assert response["stations"][0]["updated"] == "2026-12-03T12:00:00+00:00"
    response = await hass.services.async_call(
        DOMAIN,
        "compare_stations",
        {"fuel": "Benzina", "mode": "served"},
        blocking=True,
        return_response=True,
    )
    assert [s["price"] for s in response["stations"]] == [2.015]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "compare_stations",
            {"fuel": "Idrogeno"},
            blocking=True,
            return_response=True,
        )


async def test_refresh_action(hass, client, stations):
    client.get_station.reset_mock()
    await hass.services.async_call(DOMAIN, "refresh_prices", {}, blocking=True)
    assert client.get_station.call_count == 2
    _data, other = stations
    device_id = station_device_id(hass, other.entry_id)
    client.get_station.reset_mock()
    await hass.services.async_call(
        DOMAIN, "refresh_prices", {"device_id": device_id}, blocking=True
    )
    assert [call.args for call in client.get_station.call_args_list] == [(2,)]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "refresh_prices", {"device_id": "missing"}, blocking=True
        )
