"""Integration tests inside Home Assistant."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.levoit_neoclassic.api import VeSyncAuthError
from custom_components.levoit_neoclassic.const import CONF_SOURCE_ENTRY, DOMAIN

from .conftest import DEVICE


async def _setup(hass: HomeAssistant, data=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="user@example.com",
        data=data or {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "pw"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_entities(hass: HomeAssistant, mock_client):
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    h = hass.states.get("humidifier.plant_humidifier")
    assert h.state == "on"
    assert h.attributes["humidity"] == 50
    assert h.attributes["current_humidity"] == 58
    assert h.attributes["mode"] == "auto"
    assert h.attributes["device_mode"] == "autoPro"
    assert h.attributes["action"] == "humidifying"
    assert hass.states.get("sensor.plant_humidifier_humidity").state == "58"
    assert hass.states.get("number.plant_humidifier_mist_level").state == "4"
    assert hass.states.get("switch.plant_humidifier_display").state == "off"
    assert hass.states.get("binary_sensor.plant_humidifier_water_low").state == "off"
    light = hass.states.get("light.plant_humidifier_night_light")
    assert light.state == "on"
    assert light.attributes["color_temp_kelvin"] == 3000
    assert light.attributes["brightness"] == 128


async def test_commands(hass: HomeAssistant, mock_client):
    await _setup(hass)
    await hass.services.async_call(
        "humidifier", "set_humidity",
        {"entity_id": "humidifier.plant_humidifier", "humidity": 45}, blocking=True,
    )
    mock_client.send.assert_awaited_with(
        DEVICE, ("setTargetHumidity", {"targetHumidity": 45, "id": 0})
    )
    # The new target shows immediately even though the cloud still says 50.
    assert hass.states.get("humidifier.plant_humidifier").attributes["humidity"] == 45

    await hass.services.async_call(
        "humidifier", "turn_off", {"entity_id": "humidifier.plant_humidifier"}, blocking=True
    )
    mock_client.send.assert_awaited_with(DEVICE, ("setSwitch", {"powerSwitch": 0, "id": 0}))
    assert hass.states.get("humidifier.plant_humidifier").state == "off"

    await hass.services.async_call(
        "humidifier", "set_mode",
        {"entity_id": "humidifier.plant_humidifier", "mode": "sleep"}, blocking=True,
    )
    mock_client.send.assert_awaited_with(DEVICE, [("setHumidityMode", {"workMode": "sleep"})])
    await hass.services.async_call(
        "humidifier", "set_mode",
        {"entity_id": "humidifier.plant_humidifier", "mode": "auto"}, blocking=True,
    )
    assert mock_client.send.await_args.args[1][0] == ("setHumidityMode", {"workMode": "autoPro"})

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.plant_humidifier_mist_level", "value": 4}, blocking=True,
    )
    mock_client.send.assert_awaited_with(
        DEVICE, ("setVirtualLevel", {"levelIdx": 0, "virtualLevel": 4, "levelType": "mist"})
    )

    await hass.services.async_call(
        "light", "turn_on",
        {
            "entity_id": "light.plant_humidifier_night_light",
            "brightness": 255,
            "color_temp_kelvin": 4000,
        },
        blocking=True,
    )
    mock_client.send.assert_awaited_with(
        DEVICE,
        (
            "setLightStatus",
            {
                "nightLightSwitch": 1,
                "colorMode": "white",
                "nightLightLevel": 1,
                "brightness": 100,
                "colorTemperature": 4000,
            },
        ),
    )
    light = hass.states.get("light.plant_humidifier_night_light")
    assert light.attributes["brightness"] == 255

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.plant_humidifier_display"}, blocking=True
    )
    mock_client.send.assert_awaited_with(DEVICE, ("setDisplay", {"screenSwitch": 1, "id": 0}))


async def test_pending_value_survives_stale_poll(hass: HomeAssistant, mock_client):
    entry = await _setup(hass)
    await hass.services.async_call(
        "humidifier", "set_humidity",
        {"entity_id": "humidifier.plant_humidifier", "humidity": 60}, blocking=True,
    )
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("humidifier.plant_humidifier").attributes["humidity"] == 60


async def test_auth_failure_starts_reauth(hass: HomeAssistant, mock_client):
    mock_client.login.side_effect = VeSyncAuthError("bad")
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_USERNAME: "u", CONF_PASSWORD: "p"}, unique_id="u"
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_flow_reuses_vesync_entry(hass: HomeAssistant, mock_client):
    vesync = MockConfigEntry(
        domain="vesync", title="user@example.com",
        data={CONF_USERNAME: "user@example.com", CONF_PASSWORD: "pw"},
    )
    vesync.add_to_hass(hass)
    with patch("custom_components.levoit_neoclassic.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert result["type"] is FlowResultType.MENU
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "existing"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_SOURCE_ENTRY: vesync.entry_id}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_SOURCE_ENTRY: vesync.entry_id}
    assert CONF_PASSWORD not in result["data"]


async def test_shared_entry_credentials_used(hass: HomeAssistant, mock_client):
    vesync = MockConfigEntry(
        domain="vesync", data={CONF_USERNAME: "user@example.com", CONF_PASSWORD: "pw"}
    )
    vesync.add_to_hass(hass)
    with patch("custom_components.levoit_neoclassic.NeoClassicClient") as cls:
        cls.return_value = mock_client
        entry = await _setup(hass, {CONF_SOURCE_ENTRY: vesync.entry_id})
        assert cls.call_args.args[1:3] == ("user@example.com", "pw")
    assert entry.state is ConfigEntryState.LOADED


async def test_flow_no_devices(hass: HomeAssistant, mock_client):
    mock_client.get_devices.return_value = []
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "credentials"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "a@b.c", CONF_PASSWORD: "p"}
    )
    assert result["errors"] == {"base": "no_devices"}
