"""Levoit NeoClassic 450S humidifier integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NeoClassicClient, VeSyncApiError, VeSyncAuthError
from .const import (
    CONF_POLL_INTERVAL,
    CONF_SOURCE_ENTRY,
    DEFAULT_POLL_INTERVAL,
    PLATFORMS,
)
from .coordinator import NeoClassicCoordinator


@dataclass
class RuntimeData:
    """Objects shared by the platforms."""

    coordinator: NeoClassicCoordinator


type NeoClassicConfigEntry = ConfigEntry[RuntimeData]


def credentials(hass: HomeAssistant, entry: ConfigEntry) -> tuple[str, str]:
    """Credentials for the entry, read from the VeSync entry it shares if any."""
    source_id = entry.data.get(CONF_SOURCE_ENTRY)
    if source_id:
        source = hass.config_entries.async_get_entry(source_id)
        if source is None:
            raise ConfigEntryAuthFailed(
                "The VeSync integration entry this account was shared from was removed"
            )
        return source.data[CONF_USERNAME], source.data[CONF_PASSWORD]
    return entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]


async def async_setup_entry(hass: HomeAssistant, entry: NeoClassicConfigEntry) -> bool:
    """Log in, find the humidifiers and set up their entities."""
    username, password = credentials(hass, entry)
    client = NeoClassicClient(
        async_get_clientsession(hass), username, password, hass.config.time_zone
    )
    try:
        await client.login()
        devices = await client.get_devices()
    except VeSyncAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except VeSyncApiError as err:
        raise ConfigEntryNotReady(str(err)) from err

    interval = entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
    coordinator = NeoClassicCoordinator(hass, entry, client, devices, interval)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = RuntimeData(coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: NeoClassicConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: NeoClassicConfigEntry) -> bool:
    """Unload the entities."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
