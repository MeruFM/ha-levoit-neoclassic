"""Mist level."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .api import cmd_mist_level
from .const import MAX_MIST_LEVEL, MIN_MIST_LEVEL
from .entity import NeoClassicEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NeoClassicMistLevel(coordinator, device) for device in coordinator.devices.values()
    )


class NeoClassicMistLevel(NeoClassicEntity, NumberEntity):
    """Mist level 1-5. Setting it puts the humidifier in manual mode."""

    _attr_translation_key = "mist_level"
    _attr_native_min_value = MIN_MIST_LEVEL
    _attr_native_max_value = MAX_MIST_LEVEL
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "mist_level")

    @property
    def native_value(self) -> float | None:
        state = self.state_data
        if state is None or not state.mist_level:
            return None
        return state.mist_level

    async def async_set_native_value(self, value: float) -> None:
        await self._send(cmd_mist_level(int(value)), mist_level=int(value))
