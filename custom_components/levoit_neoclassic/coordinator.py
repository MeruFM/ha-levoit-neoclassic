"""Polling coordinator for NeoClassic 450S humidifiers."""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    Device,
    DeviceOfflineError,
    NeoClassicClient,
    NeoClassicState,
    VeSyncApiError,
    VeSyncAuthError,
)
from .const import DOMAIN, PENDING_SECONDS

_LOGGER = logging.getLogger(__name__)

# Delay before reading status again after a command. The cloud often reports
# the old value for a few seconds, which is why pending values are kept.
REFRESH_AFTER_COMMAND = 5


class NeoClassicCoordinator(DataUpdateCoordinator[dict[str, NeoClassicState]]):
    """Poll every NeoClassic on the account and send their commands."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: NeoClassicClient,
        devices: list[Device],
        interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.devices = {device.cid: device for device in devices}
        # cid -> attribute -> (value, expires at)
        self._pending: dict[str, dict[str, tuple[Any, float]]] = {}
        self._unsub_refresh_later: Any = None

    async def _async_update_data(self) -> dict[str, NeoClassicState]:
        data: dict[str, NeoClassicState] = {}
        errors = 0
        for cid, device in self.devices.items():
            try:
                state = await self.client.get_status(device)
            except VeSyncAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except DeviceOfflineError:
                data[cid] = NeoClassicState(available=False)
                continue
            except VeSyncApiError as err:
                errors += 1
                _LOGGER.debug("Status of %s failed: %s", device.name, err)
                previous = (self.data or {}).get(cid)
                data[cid] = previous if previous else NeoClassicState(available=False)
                continue
            data[cid] = self._apply_pending(cid, state)
        if errors and errors == len(self.devices):
            raise UpdateFailed("Could not read any NeoClassic status from VeSync")
        return data

    def _apply_pending(self, cid: str, state: NeoClassicState) -> NeoClassicState:
        """Keep values we just set until the cloud reports them (or they expire)."""
        pending = self._pending.get(cid)
        if not pending:
            return state
        now = time.monotonic()
        for attr, (value, expires) in list(pending.items()):
            if now > expires or getattr(state, attr) == value:
                del pending[attr]
            else:
                setattr(state, attr, value)
        return state

    async def async_command(
        self,
        cid: str,
        command: tuple[str, dict] | list[tuple[str, dict]],
        expected: dict[str, Any] | None = None,
    ) -> None:
        """Send a command, show the expected state right away, then re-read."""
        device = self.devices[cid]
        try:
            await self.client.send(device, command)
        except VeSyncAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError("VeSync login expired") from err
        except VeSyncApiError as err:
            raise HomeAssistantError(f"{device.name}: {err}") from err

        if expected and self.data and cid in self.data:
            expires = time.monotonic() + PENDING_SECONDS
            self._pending.setdefault(cid, {}).update(
                {attr: (value, expires) for attr, value in expected.items()}
            )
            state = self.data[cid].copy()
            for attr, value in expected.items():
                setattr(state, attr, value)
            self.async_set_updated_data({**self.data, cid: state})

        if self._unsub_refresh_later:
            self._unsub_refresh_later()
        self._unsub_refresh_later = async_call_later(
            self.hass, REFRESH_AFTER_COMMAND, self._refresh_later
        )

    async def _refresh_later(self, _now: Any) -> None:
        self._unsub_refresh_later = None
        await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        """Cancel the pending re-read when the entry unloads."""
        if self._unsub_refresh_later:
            self._unsub_refresh_later()
            self._unsub_refresh_later = None
        await super().async_shutdown()
