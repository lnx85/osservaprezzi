"""Brand logos cache."""

from __future__ import annotations

import asyncio
import base64
import binascii
from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from osservaprezzi.client import Osservaprezzi
from osservaprezzi.exceptions import OsservaprezziError

from .const import DOMAIN
from .helpers import normalize_brand

_LOGGER = logging.getLogger(__name__)

CACHE_LIFETIME = timedelta(days=30)
RETRY_INTERVAL = timedelta(hours=6)


class LogoCache:
    """Keep only the needed logos: the full list weighs about 10 MB."""

    # Initialize the cache
    def __init__(self, hass: HomeAssistant) -> None:
        self._client = Osservaprezzi(async_get_clientsession(hass))
        self._store: Store[dict[str, dict]] = Store(hass, 1, f"{DOMAIN}.logos")
        self._lock = asyncio.Lock()
        self._logos: dict[str, dict] | None = None
        self._last_failure = None

    # Return the PNG logo of a brand, downloading it when needed
    async def async_get(self, brand: str | None) -> bytes | None:
        key = normalize_brand(brand)
        if not key:
            return None
        async with self._lock:
            if self._logos is None:
                self._logos = await self._store.async_load() or {}
            if self._is_expired(key):
                await self._async_download(key)
            content = self._logos.get(key, {}).get("content")
        try:
            return base64.b64decode(content) if content else None
        except binascii.Error:
            return None

    # Tell whether a logo must be downloaded
    def _is_expired(self, key: str) -> bool:
        logo = self._logos.get(key)
        fetched = dt_util.parse_datetime(logo["fetched"]) if logo else None
        return fetched is None or dt_util.utcnow() - fetched > CACHE_LIFETIME

    # Download the brands and store the requested logo with the known ones
    async def _async_download(self, key: str) -> None:
        now = dt_util.utcnow()
        if self._last_failure and now - self._last_failure < RETRY_INTERVAL:
            return
        try:
            brands = await self._client.get_brands()
        except OsservaprezziError as err:
            self._last_failure = now
            _LOGGER.warning("Unable to download the brand logos: %r", err)
            return
        self._last_failure = None
        contents = {
            normalize_brand(brand.name): marker.content
            for brand in brands
            for marker in brand.markers
            if marker.type == "logo"
        }
        for name in {key, *self._logos}:
            self._logos[name] = {
                "content": contents.get(name),
                "fetched": now.isoformat(),
            }
        await self._store.async_save(self._logos)


DATA_LOGOS: HassKey[LogoCache] = HassKey(f"{DOMAIN}_logos")
