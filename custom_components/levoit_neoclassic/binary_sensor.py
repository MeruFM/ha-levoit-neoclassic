"""Water status."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .api import NeoClassicState
from .entity import NeoClassicEntity


@dataclass(frozen=True, kw_only=True)
class NeoClassicBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[NeoClassicState], bool | None]


DESCRIPTIONS = (
    NeoClassicBinaryDescription(
        key="water_lacks",
        translation_key="water_lacks",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda s: s.water_lacks,
    ),
    NeoClassicBinaryDescription(
        key="water_tank_lifted",
        translation_key="water_tank_lifted",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda s: s.water_tank_lifted,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    entities = []
    for device in coordinator.devices.values():
        state = (coordinator.data or {}).get(device.cid)
        for description in DESCRIPTIONS:
            # Only add sensors this unit actually reports.
            if state is not None and state.available and description.value(state) is None:
                continue
            entities.append(NeoClassicBinarySensor(coordinator, device, description))
    async_add_entities(entities)


class NeoClassicBinarySensor(NeoClassicEntity, BinarySensorEntity):
    """A water problem reported by the humidifier."""

    entity_description: NeoClassicBinaryDescription

    def __init__(self, coordinator, device, description: NeoClassicBinaryDescription) -> None:
        super().__init__(coordinator, device, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.state_data) if self.state_data else None
