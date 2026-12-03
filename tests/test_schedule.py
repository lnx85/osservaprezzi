"""Opening hours tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.osservaprezzi.schedule import has_hours, opening_status
from osservaprezzi.models import Service

from .conftest import make_station
from .test_init import setup, state

ROME = ZoneInfo("Europe/Rome")
WEEK = make_station().opening_hours[:7]
# 7 December 2026 is a Monday
MONDAY = datetime(2026, 12, 7, tzinfo=ROME)


# Return a moment of the week that starts on Monday
def at(day: int, hour: int, minute: int = 0) -> datetime:
    return MONDAY + timedelta(days=day - 1, hours=hour, minutes=minute)


# Change the hours of some days
def week(changes: dict[int, dict]) -> list:
    return [replace(hours, **changes.get(hours.day, {})) for hours in WEEK]


@pytest.mark.parametrize(
    ("changes", "now", "is_open", "next_change"),
    [
        ({}, at(1, 5), False, at(1, 6, 45)),
        ({}, at(1, 6, 45), True, at(1, 12, 30)),
        ({}, at(1, 12, 30), False, at(1, 14)),
        ({}, at(1, 20), False, at(2, 6, 45)),
        ({2: {"is_closed": True}}, at(1, 20), False, at(3, 6, 45)),
        ({2: {"is_unknown": True}}, at(1, 20), False, None),
        ({1: {"is_unknown": True}}, at(1, 10), None, None),
        ({2: {"is_24h": True}}, at(2, 10), True, at(3, 0)),
        ({2: {"is_24h": True}, 3: {"is_unknown": True}}, at(2, 10), True, None),
        ({n: {"is_24h": True} for n in range(1, 8)}, at(2, 10), True, None),
        ({n: {"is_closed": True} for n in range(1, 8)}, at(2, 10), False, None),
        # Closing after midnight
        ({1: {"afternoon_close": "02:00"}}, at(2, 1), True, at(2, 2)),
        ({1: {"afternoon_close": "24:00"}}, at(1, 23), True, at(2, 0)),
        ({1: {"morning_open": "x"}}, at(1, 10), None, None),
        (
            {1: {"is_continuous": True, "continuous_open": "08:00"}},
            at(1, 10),
            None,
            None,
        ),
    ],
)
def test_opening_status(changes, now, is_open, next_change):
    status = opening_status(week(changes), now, ROME)
    assert (status.is_open, status.next_change) == (is_open, next_change)


def test_continuous_hours():
    hours = {"is_continuous": True, "continuous_open": "08:00"}
    status = opening_status(
        week({1: {**hours, "continuous_close": "20:00"}}), at(1, 13), ROME
    )
    assert (status.is_open, status.next_change) == (True, at(1, 20))


def test_has_hours():
    assert has_hours(WEEK)
    assert not has_hours([])
    assert not has_hours([replace(hours, is_unknown=True) for hours in WEEK])
    # Day 8 is not a day
    assert not has_hours([replace(WEEK[0], day=8)])


async def test_open_sensor(hass, client, entry, freezer):
    freezer.move_to(at(1, 12, 29))
    client.get_station.return_value = make_station(
        opening_hours=[
            replace(hours, is_served=hours.day == 8)
            for hours in make_station().opening_hours
        ]
    )
    await setup(hass, entry)
    sensor = state(hass, "open", "binary_sensor")
    assert sensor.state == "on"
    assert sensor.attributes["self_always_open"] is True
    change = state(hass, "next_change")
    assert datetime.fromisoformat(change.state) == at(1, 12, 30)
    assert change.attributes["change_type"] == "closes"


async def test_no_hours(hass, client, entry):
    client.get_station.return_value = make_station(opening_hours=[])
    await setup(hass, entry)
    registry = er.async_get(hass)
    keys = {
        item.unique_id
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert not keys & {"11045_open", "11045_next_change"}
    # The sensors appear once the hours are published
    client.get_station.return_value = make_station()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "open", "binary_sensor")
    assert state(hass, "next_change")


async def test_services(hass, client, entry):
    client.get_station.return_value = make_station(
        services=[Service("6", "Bancomat"), Service("99", "Novità")]
    )
    await setup(hass, entry)
    registry = er.async_get(hass)
    items = {
        item.unique_id: item
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert items["11045_service_6"].disabled
    assert items["11045_service_6"].translation_key == "service_atm"
    assert items["11045_service_99"].original_name == "Novità"
    registry.async_update_entity(items["11045_service_6"].entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "service_6", "binary_sensor").state == "on"
    client.get_station.return_value = make_station()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "service_6", "binary_sensor").state == "off"
