"""Module constants."""

from homeassistant.const import Platform

DOMAIN = "osservaprezzi"
PLATFORMS = [Platform.IMAGE, Platform.SENSOR]

CONF_FUEL_TYPE = "fuel_type"
CONF_STATION_ID = "station_id"

DEFAULT_RADIUS = 5
MAX_RADIUS = 10

DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 15
MAX_SCAN_INTERVAL = 1440

# Metano, L-GNC and GNL are sold by weight
FUELS_BY_WEIGHT = {3, 323, 324}

CARD_FILENAME = "osservaprezzi-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
