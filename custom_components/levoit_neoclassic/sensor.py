"""Humidity reported by the humidifier's built-in sensor."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .entity import NeoClassicEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NeoClassicHumiditySensor(coordinator, device) for device in coordinator.devices.values()
    )


class NeoClassicHumiditySensor(NeoClassicEntity, SensorEntity):
    """Humidity measured by the humidifier (reads high near the mist)."""

    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "humidity")

    @property
    def native_value(self) -> int | None:
        return self.state_data.humidity if self.state_data else None
