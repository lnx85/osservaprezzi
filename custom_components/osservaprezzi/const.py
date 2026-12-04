"""Module constants."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "osservaprezzi"
PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SENSOR,
]

# The opening hours are in Italian time, wherever Home Assistant is
TIME_ZONE = "Europe/Rome"

CONF_FUEL_TYPE = "fuel_type"
CONF_STATION_ID = "station_id"
CONF_TRACKED_FUELS = "tracked_fuels"

DEFAULT_RADIUS = 5
MAX_RADIUS = 10

DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 15
MAX_SCAN_INTERVAL = 1440

# Prices older than this are stale, and cached data is no longer used
STALE_PERIOD = timedelta(days=7)
HISTORY_PERIOD = timedelta(days=30)

# Metano, L-GNC and GNL are sold by weight
FUELS_BY_WEIGHT = {3, 323, 324}

CARD_FILENAME = "osservaprezzi-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
