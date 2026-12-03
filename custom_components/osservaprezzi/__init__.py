"""Osservaprezzi Carburanti integration for Home Assistant."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CARD_FILENAME, CARD_URL, DOMAIN, PLATFORMS
from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .logos import DATA_LOGOS, LogoCache

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


# Register the dashboard card and the logos cache
async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.data[DATA_LOGOS] = LogoCache(hass)
    path = Path(__file__).parent / "frontend" / CARD_FILENAME
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), True)]
    )
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    return True


# Set up a station
async def async_setup_entry(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> bool:
    coordinator = OsservaprezziCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


# Unload a station
async def async_unload_entry(
    hass: HomeAssistant, entry: OsservaprezziConfigEntry
) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
