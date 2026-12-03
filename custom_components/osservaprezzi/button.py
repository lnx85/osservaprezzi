"""Button that updates the prices."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .entity import OsservaprezziEntity

PARALLEL_UPDATES = 1


# Add the button of the station
async def async_setup_entry(
    hass: HomeAssistant,
    entry: OsservaprezziConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([RefreshButton(entry.runtime_data)])


class RefreshButton(OsservaprezziEntity, ButtonEntity):
    """Update the prices now."""

    _attr_translation_key = "refresh"

    # Initialize the button
    def __init__(self, coordinator: OsservaprezziCoordinator) -> None:
        super().__init__(coordinator, "refresh")

    @property
    def available(self) -> bool:
        return True

    # Update the prices, reporting a failure
    async def async_press(self) -> None:
        await self.coordinator.async_refresh()
        if not self.coordinator.last_update_success or self.coordinator.from_cache:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="refresh_failed"
            )
