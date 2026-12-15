"""Display switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NeoClassicConfigEntry
from .api import cmd_display
from .entity import NeoClassicEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeoClassicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NeoClassicDisplay(coordinator, device) for device in coordinator.devices.values()
    )


class NeoClassicDisplay(NeoClassicEntity, SwitchEntity):
    """The front display."""

    _attr_translation_key = "display"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "display")

    @property
    def is_on(self) -> bool | None:
        return self.state_data.display if self.state_data else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(cmd_display(True), display=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(cmd_display(False), display=False)
