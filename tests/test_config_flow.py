"""Config flow tests."""

from __future__ import annotations

from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.osservaprezzi.const import DOMAIN
from custom_components.osservaprezzi.registry import DATA_REGISTRY
from osservaprezzi.exceptions import ApiError, ApiTimeoutError
from osservaprezzi.models import GPSCoordinates

from .conftest import make_station


# Open a menu item
async def start(hass, step):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


# Submit a form
async def submit(hass, result, data):
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_identifier(hass, client):
    result = await start(hass, "identifier")
    result = await submit(hass, result, {"station_id": 11045})
    assert result["step_id"] == "confirm"
    result = await submit(hass, result, {"name": "Eni"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Eni"
    assert result["data"] == {"station_id": 11045}
    assert result["result"].unique_id == "11045"


@pytest.mark.parametrize(
    ("effect", "value", "error"),
    [
        (ApiError, None, "cannot_connect"),
        (ApiTimeoutError, None, "cannot_connect"),
        (None, None, "station_not_found"),
    ],
)
async def test_identifier_errors(hass, client, effect, value, error):
    client.get_station.side_effect = effect
    client.get_station.return_value = value
    result = await start(hass, "identifier")
    result = await submit(hass, result, {"station_id": 1})
    assert result["errors"] == {"base": error}


async def test_already_configured(hass, client, entry):
    entry.add_to_hass(hass)
    result = await start(hass, "identifier")
    result = await submit(hass, result, {"station_id": 11045})
    assert result["reason"] == "already_configured"


async def test_zone(hass, client):
    hass.states.async_set("zone.home", "0", {"latitude": 45.0, "longitude": 9.0})
    result = await start(hass, "zone")
    result = await submit(
        hass, result, {"zone": "zone.home", "radius": 5, "fuel_type": "1-x"}
    )
    assert result["step_id"] == "station"
    assert client.get_stations.call_args.kwargs == {"radius": 5, "fuel_type": "1-x"}
    options = result["data_schema"].schema["station_id"].config["options"]
    assert [option["value"] for option in options] == ["11045", "2"]
    assert "1.0 km" in options[0]["label"]
    result = await submit(hass, result, {"station_id": "11045"})
    result = await submit(hass, result, {"name": "Eni"})
    assert result["data"] == {
        "station_id": 11045,
        "latitude": 45.0,
        "longitude": 9.0,
    }


async def test_zone_hides_configured(hass, client, entry):
    entry.add_to_hass(hass)
    hass.states.async_set("zone.home", "0", {"latitude": 45.0, "longitude": 9.0})
    result = await start(hass, "zone")
    result = await submit(hass, result, {"zone": "zone.home", "radius": 5})
    options = result["data_schema"].schema["station_id"].config["options"]
    assert [option["value"] for option in options] == ["2"]


async def test_zone_errors(hass, client):
    client.get_fuels.side_effect = ApiError
    result = await start(hass, "zone")
    result = await submit(hass, result, {"zone": "zone.none", "radius": 5})
    assert result["errors"] == {"base": "zone_not_found"}
    hass.states.async_set("zone.home", "0", {"latitude": 45.0, "longitude": 9.0})
    client.get_stations.side_effect = ApiError
    result = await submit(hass, result, {"zone": "zone.home", "radius": 5})
    assert result["errors"] == {"base": "cannot_connect"}
    client.get_stations.side_effect = None
    client.get_stations.return_value = []
    result = await submit(hass, result, {"zone": "zone.home", "radius": 5})
    assert result["errors"] == {"base": "no_stations"}


async def test_options(hass, client, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 30, "tracked_fuels": ["1_self"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.update_interval.total_seconds() == 1800
    assert list(entry.runtime_data.fuels) == ["1_self"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    options = result["data_schema"].schema["tracked_fuels"].config["options"]
    assert {"value": "1_served", "label": "Benzina (Servito)"} in options


async def test_map(hass, client):
    result = await start(hass, "map")
    location = {"latitude": 45.5, "longitude": 9.1, "radius": 2500}
    result = await submit(hass, result, {"location": location, "fuel_type": "1-x"})
    assert result["step_id"] == "station"
    call = client.get_stations.call_args
    assert call.args == (GPSCoordinates(45.5, 9.1),)
    assert call.kwargs == {"radius": 3, "fuel_type": "1-x"}
    # The station at 3 km is outside the chosen radius
    options = result["data_schema"].schema["station_id"].config["options"]
    assert [option["value"] for option in options] == ["11045"]
    result = await submit(hass, result, {"station_id": "11045"})
    result = await submit(hass, result, {"name": "Eni"})
    assert result["data"] == {"station_id": 11045, "latitude": 45.0, "longitude": 9.0}


@pytest.mark.parametrize("radius", [0, -1, 50001, None])
async def test_map_invalid_radius(hass, client, radius):
    result = await start(hass, "map")
    location = {"latitude": 45.5, "longitude": 9.1}
    if radius is not None:
        location["radius"] = radius
    result = await submit(hass, result, {"location": location})
    assert result["errors"] == {"base": "invalid_radius"}
    client.get_stations.assert_not_called()


async def test_map_errors(hass, client):
    client.get_fuels.side_effect = ApiError
    client.get_stations.side_effect = ApiError
    result = await start(hass, "map")
    location = {"latitude": 45.5, "longitude": 9.1, "radius": 10000}
    result = await submit(hass, result, {"location": location})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_large_radius(hass, client, entry):
    entry.add_to_hass(hass)
    hass.states.async_set("zone.home", "0", {"latitude": 45.0, "longitude": 9.0})
    result = await start(hass, "zone")
    result = await submit(
        hass, result, {"zone": "zone.home", "radius": 20, "fuel_type": "1-x"}
    )
    assert result["errors"] == {"base": "fuel_radius"}
    result = await submit(hass, result, {"zone": "zone.home", "radius": 20})
    client.get_stations.assert_not_called()
    options = result["data_schema"].schema["station_id"].config["options"]
    # 11045 is configured, 3 is too far, 4 has no position
    assert [option["value"] for option in options] == ["2"]
    assert (
        options[0]["label"] == "Agip Eni Stazione 2 · VIA ROMA 2, MILANO (MI) · 2.2 km"
    )
    assert result["description_placeholders"] == {"count": "1", "total": "1"}
    client.get_station.return_value = make_station(id=2)
    result = await submit(hass, result, {"station_id": "2"})
    result = await submit(hass, result, {"name": "Eni"})
    assert result["data"] == {"station_id": 2, "latitude": 45.02, "longitude": 9.0}


async def test_large_radius_errors(hass, client):
    client.get_registry.side_effect = ApiError
    result = await start(hass, "map")
    location = {"latitude": 45.5, "longitude": 9.1, "radius": 50000}
    result = await submit(hass, result, {"location": location})
    assert result["errors"] == {"base": "cannot_connect"}
    client.get_registry.side_effect = None
    location = {"latitude": 40.0, "longitude": 15.0, "radius": 30000}
    result = await submit(hass, result, {"location": location})
    assert result["errors"] == {"base": "no_stations"}


async def test_place(hass, client, entry):
    entry.add_to_hass(hass)
    result = await start(hass, "place")
    result = await submit(hass, result, {"place": "milano"})
    options = result["data_schema"].schema["station_id"].config["options"]
    assert [option["label"] for option in options] == [
        "Agip Eni Stazione 4 · CORSO COMO 1, MILANO (MI)",
        "Agip Eni Stazione 2 · VIA ROMA 2, MILANO (MI)",
    ]
    client.get_station.return_value = make_station(id=4)
    result = await submit(hass, result, {"station_id": "4"})
    result = await submit(hass, result, {"name": "Eni"})
    assert result["data"] == {"station_id": 4}


@pytest.mark.parametrize(
    ("place", "text", "values"),
    [
        ("LO", None, ["3"]),
        ("santangelo", None, ["3"]),
        ("Sant'Angelo", None, ["3"]),
        ("Milano", "como", ["4"]),
        ("Milano", "eni", ["4", "11045", "2"]),
    ],
)
async def test_place_search(hass, client, place, text, values):
    result = await start(hass, "place")
    data = {"place": place} if text is None else {"place": place, "text": text}
    result = await submit(hass, result, data)
    options = result["data_schema"].schema["station_id"].config["options"]
    assert [option["value"] for option in options] == values


async def test_place_errors(hass, client, monkeypatch):
    result = await start(hass, "place")
    result = await submit(hass, result, {"place": "Torino"})
    assert result["errors"] == {"base": "no_stations"}
    monkeypatch.setattr("custom_components.osservaprezzi.config_flow.MAX_RESULTS", 1)
    hass.states.async_set("zone.home", "0", {"latitude": 45.3, "longitude": 9.0})
    result = await start(hass, "zone")
    result = await submit(hass, result, {"zone": "zone.home", "radius": 50})
    assert result["description_placeholders"] == {"count": "1", "total": "2"}
    result = await start(hass, "place")
    result = await submit(hass, result, {"place": "MI"})
    assert result["errors"] == {"base": "too_many_results"}
    client.get_registry.side_effect = ApiError
    hass.data.pop(DATA_REGISTRY)
    result = await submit(hass, result, {"place": "MI"})
    assert result["errors"] == {"base": "cannot_connect"}
