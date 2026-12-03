"""Config flow tests."""

from __future__ import annotations

from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.osservaprezzi.const import DOMAIN
from osservaprezzi.exceptions import ApiError, ApiTimeoutError
from osservaprezzi.models import GPSCoordinates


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


@pytest.mark.parametrize("radius", [0, -1, 10001, None])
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
