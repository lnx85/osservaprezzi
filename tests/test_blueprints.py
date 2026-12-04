"""Blueprint tests."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import shutil

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
)

BLUEPRINTS = Path(__file__).parent.parent / "blueprints"
DONE = {"event": "blueprint_done", "event_data": {"text": "{{ station }} {{ price }}"}}


# Copy the blueprints into a configuration folder of the test
@pytest.fixture
def blueprints(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    shutil.copytree(BLUEPRINTS, tmp_path / "blueprints")


# Add an automation from a blueprint
async def add_automation(hass, path, inputs):
    blueprint = {"path": f"osservaprezzi/{path}", "input": inputs}
    automation = {"automation": [{"use_blueprint": blueprint}]}
    assert await async_setup_component(hass, "automation", automation)
    await hass.async_block_till_done()


# Fire a price change
async def change(hass, delta, fuel="Benzina", device_id="device"):
    data = {
        "station": "Tamoil",
        "fuel": fuel,
        "device_id": device_id,
        "price": 1.8,
        "previous_price": round(1.8 - delta, 3),
        "delta": delta,
    }
    hass.bus.async_fire("osservaprezzi_price_changed", data)
    await hass.async_block_till_done()


async def test_price_drop(hass, blueprints):
    events = async_capture_events(hass, "blueprint_done")
    inputs = {"fuel": " benzina ", "min_drop": 0.01, "actions": [DONE]}
    await add_automation(hass, "price_drop.yaml", inputs)
    await change(hass, -0.016)
    await change(hass, -0.005)
    await change(hass, 0.02)
    await change(hass, -0.03, fuel="Gasolio")
    assert [event.data["text"] for event in events] == ["Tamoil 1.8"]


async def test_price_drop_stations(hass, blueprints):
    events = async_capture_events(hass, "blueprint_done")
    inputs = {"stations": ["device"], "actions": [DONE]}
    await add_automation(hass, "price_drop.yaml", inputs)
    await change(hass, -0.02, fuel="Gasolio")
    await change(hass, -0.02, device_id="other")
    assert len(events) == 1


async def test_cheapest_station(hass, blueprints, stations, freezer):
    events = async_capture_events(hass, "blueprint_done")
    now = dt_util.now()
    at = (now + timedelta(minutes=1)).strftime("%H:%M:00")
    inputs = {"fuel": "Benzina", "mode": "self", "time": at, "actions": [DONE]}
    await add_automation(hass, "cheapest_station.yaml", inputs)
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [event.data["text"] for event in events] == ["Tamoil 1.799"]
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )
