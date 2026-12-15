"""Fixtures."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from custom_components.levoit_neoclassic.api import Device, parse_status

DEVICE = Device(
    cid="cid-1",
    name="Plant Humidifier",
    model="LUH-N451S-WUS",
    config_module="WFON_UHD_LUH-N451S-WUS_US",
    region="US",
    firmware="1.0.0",
    mac="aa:bb:cc:dd:ee:ff",
)

STATUS = {
    "powerSwitch": 1,
    "workMode": "autoPro",
    "humidity": 58,
    "targetHumidity": 50,
    "virtualLevel": 4,
    "screenSwitch": 0,
    "waterLacksState": 0,
    "waterTankLifted": 0,
    "autoStopState": 0,
    "nightLight": {
        "nightLightSwitch": 1,
        "brightness": 50,
        "brightnessLevel2": 100,
        "nightLightLevel": 1,
        "colorTemperature": 3000,
    },
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_client():
    with patch(
        "custom_components.levoit_neoclassic.NeoClassicClient", autospec=True
    ) as cls, patch(
        "custom_components.levoit_neoclassic.config_flow.NeoClassicClient", new=cls
    ):
        client = cls.return_value
        client.login = AsyncMock()
        client.get_devices = AsyncMock(return_value=[DEVICE])
        client.get_status = AsyncMock(side_effect=lambda d: parse_status(STATUS))
        client.send = AsyncMock()
        yield client
