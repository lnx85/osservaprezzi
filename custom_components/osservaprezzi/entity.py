"""Base entity."""

from __future__ import annotations

from datetime import datetime

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import OsservaprezziCoordinator


class OsservaprezziEntity(CoordinatorEntity[OsservaprezziCoordinator]):
    """Entity that belongs to a station."""

    _attr_has_entity_name = True

    # Initialize the entity and its device
    def __init__(self, coordinator: OsservaprezziCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.station_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(coordinator.station_id))},
            name=coordinator.config_entry.title,
            manufacturer=coordinator.data.brand,
            entry_type=DeviceEntryType.SERVICE,
        )


class OsservaprezziTimedEntity(OsservaprezziEntity):
    """Entity whose state depends on the time."""

    # Update the state every minute: nothing is written when it does not change
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        # Write the current state
        @callback
        def update(_now: datetime) -> None:
            self.async_write_ha_state()

        self.async_on_remove(async_track_time_change(self.hass, update, second=0))
