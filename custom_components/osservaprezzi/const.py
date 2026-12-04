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
CONF_LOCATION_CHECKED = "location_checked"
CONF_PLACE = "place"
CONF_TEXT = "text"
CONF_STATION_ID = "station_id"
CONF_TRACKED_FUELS = "tracked_fuels"
CONF_UPDATE_TIMES = "update_times"

DEFAULT_RADIUS = 5
MAX_RADIUS = 50
# The zone search of the API stops near 10 km; beyond it the registry is used
API_MAX_RADIUS = 10
MAX_RESULTS = 300
# How long to wait before looking again for the position of a station
LOCATION_RETRY = timedelta(days=30)

DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 15
MAX_SCAN_INTERVAL = 1440

# Prices older than this are stale, and cached data is no longer used
STALE_PERIOD = timedelta(days=7)
HISTORY_PERIOD = timedelta(days=30)

# Metano, L-GNC and GNL are sold by weight
FUELS_BY_WEIGHT = {3, 323, 324}

# A station the service has not known for this long gets a repair
STATION_GONE_AFTER = timedelta(days=1)

EVENT_PRICE_CHANGED = f"{DOMAIN}_price_changed"

CARD_FILENAME = "osservaprezzi-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
