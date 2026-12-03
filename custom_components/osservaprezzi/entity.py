"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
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
