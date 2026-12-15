"""Humidifier entity: power, mode and target humidity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.humidifier import (
    HumidifierAction,
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .api import cmd_mode, cmd_power, cmd_target_humidity
from .const import MAX_HUMIDITY, MIN_HUMIDITY, MODES
from .entity import NeoClassicEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NeoClassicHumidifier(coordinator, device) for device in coordinator.devices.values()
    )


class NeoClassicHumidifier(NeoClassicEntity, HumidifierEntity):
    """The humidifier itself."""

    _attr_name = None
    _attr_device_class = HumidifierDeviceClass.HUMIDIFIER
    _attr_supported_features = HumidifierEntityFeature.MODES
    _attr_available_modes = list(MODES)
    _attr_min_humidity = MIN_HUMIDITY
    _attr_max_humidity = MAX_HUMIDITY
    _attr_translation_key = "humidifier"

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "humidifier")

    @property
    def is_on(self) -> bool | None:
        return self.state_data.is_on if self.state_data else None

    @property
    def mode(self) -> str | None:
        return self.state_data.mode if self.state_data else None

    @property
    def current_humidity(self) -> float | None:
        return self.state_data.humidity if self.state_data else None

    @property
    def target_humidity(self) -> float | None:
        return self.state_data.target_humidity if self.state_data else None

    @property
    def action(self) -> HumidifierAction | None:
        state = self.state_data
        if state is None or state.is_on is None:
            return None
        if not state.is_on:
            return HumidifierAction.OFF
        if state.target_reached or state.water_lacks:
            return HumidifierAction.IDLE
        return HumidifierAction.HUMIDIFYING

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        state = self.state_data
        if state is None or state.reported_mode is None:
            return None
        # e.g. "autoPro" when the app shows Auto with the Smart sub-mode.
        return {"device_mode": state.reported_mode}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(cmd_power(True), is_on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(cmd_power(False), is_on=False)

    async def async_set_humidity(self, humidity: int) -> None:
        await self._send(cmd_target_humidity(humidity), target_humidity=int(round(humidity)))

    async def async_set_mode(self, mode: str) -> None:
        await self._send(cmd_mode(mode), reported_mode=mode)
