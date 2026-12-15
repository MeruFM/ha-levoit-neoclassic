"""Diagnostics without identifiers or credentials."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import NeoClassicConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: NeoClassicConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data.coordinator
    devices = []
    for index, (cid, device) in enumerate(coordinator.devices.items()):
        state = (coordinator.data or {}).get(cid)
        devices.append(
            {
                "device": index,
                "model": device.model,
                "firmware": device.firmware,
                "state": asdict(state) if state else None,
            }
        )
    return {
        "options": dict(entry.options),
        "shares_vesync_entry": "source_entry_id" in entry.data,
        "last_update_success": coordinator.last_update_success,
        "devices": devices,
    }
