"""Base entity for NeoClassic 450S entities."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Device, NeoClassicState
from .const import DOMAIN
from .coordinator import NeoClassicCoordinator


class NeoClassicEntity(CoordinatorEntity[NeoClassicCoordinator]):
    """An entity of one NeoClassic 450S."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NeoClassicCoordinator, device: Device, key: str) -> None:
        super().__init__(coordinator)
        self._cid = device.cid
        self._attr_unique_id = f"{device.cid}-{key}"
        info = DeviceInfo(
            identifiers={(DOMAIN, device.cid)},
            manufacturer="Levoit",
            model="NeoClassic 450S",
            model_id=device.model,
            name=device.name,
            sw_version=device.firmware,
        )
        if device.mac:
            info["connections"] = {(CONNECTION_NETWORK_MAC, device.mac.lower())}
        self._attr_device_info = info

    @property
    def state_data(self) -> NeoClassicState | None:
        return (self.coordinator.data or {}).get(self._cid)

    @property
    def available(self) -> bool:
        state = self.state_data
        return super().available and state is not None and state.available

    async def _send(
        self, command: tuple[str, dict] | list[tuple[str, dict]], **expected: Any
    ) -> None:
        await self.coordinator.async_command(self._cid, command, expected or None)
