"""Opening status and services of the stations."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from osservaprezzi.models import Service

from .coordinator import OsservaprezziConfigEntry, OsservaprezziCoordinator
from .entity import OsservaprezziEntity, OsservaprezziTimedEntity

PARALLEL_UPDATES = 0

SERVICE_KEYS = {
    "1": "food",
    "2": "workshop",
    "3": "parking",
    "4": "camper_dump",
    "5": "playground",
    "6": "atm",
    "7": "accessibility",
    "8": "wifi",
    "9": "tires",
    "10": "car_wash",
    "11": "ev_charging",
}


# Add the sensors, including the hours and the services that appear later
async def async_setup_entry(
    hass: HomeAssistant,
    entry: OsservaprezziConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    # Add the sensors that are not there yet
    @callback
    def add_new_sensors() -> None:
        entities: list[BinarySensorEntity] = []
        if coordinator.has_hours and "open" not in known:
            known.add("open")
            entities.append(OpenSensor(coordinator))
        for service in coordinator.data.services or []:
            if (key := str(service.id)) not in known:
                known.add(key)
                entities.append(ServiceSensor(coordinator, service))
        if entities:
            async_add_entities(entities)

    add_new_sensors()
    entry.async_on_unload(coordinator.async_add_listener(add_new_sensors))


class OpenSensor(OsservaprezziTimedEntity, BinarySensorEntity):
    """Tell whether the station is open."""

    _attr_translation_key = "open"
    _attr_device_class = BinarySensorDeviceClass.OPENING

    # Initialize the sensor
    def __init__(self, coordinator: OsservaprezziCoordinator) -> None:
        super().__init__(coordinator, "open")

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.opening_status.is_open

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Row 8 tells whether the hours only concern the served pumps
        return {
            "self_always_open": any(
                hours.day == 8 and hours.is_served
                for hours in self.coordinator.data.opening_hours
            )
        }


class ServiceSensor(OsservaprezziEntity, BinarySensorEntity):
    """Service offered by the station."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    # Initialize the sensor
    def __init__(self, coordinator: OsservaprezziCoordinator, service: Service) -> None:
        self._service_id = str(service.id)
        super().__init__(coordinator, f"service_{self._service_id}")
        if key := SERVICE_KEYS.get(self._service_id):
            self._attr_translation_key = f"service_{key}"
        else:
            self._attr_name = service.description

    @property
    def is_on(self) -> bool:
        services = self.coordinator.data.services or []
        return any(str(service.id) == self._service_id for service in services)
