"""Brand logo of the stations."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .entity import OsservaprezziEntity
from .logos import DATA_LOGOS

PARALLEL_UPDATES = 0


# Add the logo of the station
async def async_setup_entry(
    hass: HomeAssistant,
    entry: OsservaprezziConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([LogoImage(hass, entry.runtime_data)])


class LogoImage(OsservaprezziEntity, ImageEntity):
    """Brand logo."""

    _attr_translation_key = "logo"
    _attr_content_type = "image/png"

    # Initialize the image
    def __init__(
        self, hass: HomeAssistant, coordinator: OsservaprezziCoordinator
    ) -> None:
        OsservaprezziEntity.__init__(self, coordinator, "logo")
        ImageEntity.__init__(self, hass)
        self._logo: bytes | None = None

    # Load the logo without delaying the setup
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._schedule_load()

    # Check the logo again after each update
    @callback
    def _handle_coordinator_update(self) -> None:
        self._schedule_load()
        super()._handle_coordinator_update()

    # Load the logo in background
    @callback
    def _schedule_load(self) -> None:
        self.coordinator.config_entry.async_create_background_task(
            self.hass, self._async_load(), f"{self.entity_id} logo"
        )

    # Load the logo and notify only when it changes
    async def _async_load(self) -> None:
        logo = await self.hass.data[DATA_LOGOS].async_get(self.coordinator.data.brand)
        if logo is None or logo == self._logo:
            return
        self._logo = logo
        self._cached_image = None
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._logo is not None

    # Return the image
    async def async_image(self) -> bytes | None:
        return self._logo
