"""Night light: on/off, brightness and white colour temperature."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .api import cmd_night_light
from .const import MAX_KELVIN, MIN_KELVIN
from .entity import NeoClassicEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NeoClassicNightLight(coordinator, device) for device in coordinator.devices.values()
    )


def _to_ha(percent: int) -> int:
    return max(1, round(percent * 255 / 100))


def _to_device(brightness: int) -> int:
    return max(1, min(100, round(brightness * 100 / 255)))


class NeoClassicNightLight(NeoClassicEntity, LightEntity):
    """The tunable-white night light. Works whether misting is on or off."""

    _attr_translation_key = "night_light"
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "night_light")

    @property
    def is_on(self) -> bool | None:
        return self.state_data.light_on if self.state_data else None

    @property
    def brightness(self) -> int | None:
        state = self.state_data
        if state is None or not state.light_brightness:
            return None
        return _to_ha(state.light_brightness)

    @property
    def color_temp_kelvin(self) -> int | None:
        return self.state_data.light_kelvin if self.state_data else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        state = self.state_data
        level = (state.light_level if state else None) or 1
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        device_brightness = _to_device(brightness) if brightness is not None else None
        expected: dict[str, Any] = {"light_on": True}
        if device_brightness is not None:
            expected["light_level"] = level
            expected["light_brightness_l1" if level == 1 else "light_brightness_l2"] = (
                device_brightness
            )
        command = cmd_night_light(
            True,
            level=level if device_brightness is not None else None,
            brightness=device_brightness,
            kelvin=kelvin,
        )
        if kelvin is not None:
            expected["light_kelvin"] = command[1]["colorTemperature"]
        await self._send(command, **expected)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(cmd_night_light(False), light_on=False)
