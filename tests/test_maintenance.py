"""Diagnostics, repairs and scheduled updates tests."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.osservaprezzi.config_flow import parse_update_times
from custom_components.osservaprezzi.const import DOMAIN

from .conftest import make_station


# Set up the entry
async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_diagnostics(hass, client, entry, hass_client):
    assert await async_setup_component(hass, "diagnostics", {})
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert result["entry"] == {
        "title": "**REDACTED**",
        "data": {
            "station_id": 11045,
            "latitude": "**REDACTED**",
            "longitude": "**REDACTED**",
        },
        "options": {},
    }
    assert result["coordinator"]["last_update_success"] is True
    assert result["coordinator"]["tracked_fuels"] == ["1_self", "1_served", "3_served"]
    assert result["price_changes"] == {"1_self": 1, "1_served": 1, "3_served": 1}
    assert result["station"]["id"] == 11045


async def test_station_gone(hass, client, entry, freezer):
    assert await async_setup_component(hass, "repairs", {})
    await setup(hass, entry)
    issues = ir.async_get(hass)
    issue_id = f"station_gone_{entry.entry_id}"
    client.get_station.return_value = None
    # Missing for less than a day: no repair yet
    freezer.tick(timedelta(hours=12))
    await entry.runtime_data.async_refresh()
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    freezer.tick(timedelta(hours=13))
    await entry.runtime_data.async_refresh()
    issue = issues.async_get_issue(DOMAIN, issue_id)
    assert issue.is_fixable
    assert issue.translation_placeholders == {
        "station": "Eni Sempione",
        "station_id": "11045",
    }
    # Back again: the repair goes away
    client.get_station.return_value = make_station()
    await entry.runtime_data.async_refresh()
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    # Gone again, and removed through the repair
    client.get_station.return_value = None
    freezer.tick(timedelta(days=2))
    await entry.runtime_data.async_refresh()
    manager = repairs_flow_manager(hass)
    flow = await manager.async_init(DOMAIN, data={"issue_id": issue_id})
    assert flow["step_id"] == "confirm"
    flow = await manager.async_configure(flow["flow_id"], {})
    assert flow["type"] == "create_entry"
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(entry.entry_id) is None
    assert issues.async_get_issue(DOMAIN, issue_id) is None


async def test_update_times(hass, client, entry, freezer):
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "update_times": ["25:00"]}
    )
    assert result["errors"] == {"update_times": "invalid_time"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "update_times": ["19.00", "8:30", ""]}
    )
    await hass.async_block_till_done()
    assert entry.options["update_times"] == ["08:30", "19:00"]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval is None
    client.get_station.reset_mock()
    now = dt_util.now()
    target = now.replace(hour=8, minute=30, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    freezer.move_to(target)
    async_fire_time_changed(hass, target)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert client.get_station.call_count == 1


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([], []),
        (["7:05", "07:05", "23:59:00"], ["07:05", "23:59"]),
        (["24:00"], None),
        (["12:60"], None),
        (["noon"], None),
    ],
)
def test_parse_update_times(values, expected):
    assert parse_update_times(values) == expected
