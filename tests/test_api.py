"""Protocol tests that need no Home Assistant instance."""

from __future__ import annotations

import pytest

from custom_components.levoit_neoclassic import api
from custom_components.levoit_neoclassic.api import (
    DeviceOfflineError,
    NeoClassicClient,
    VeSyncApiError,
    VeSyncAuthError,
    cmd_mist_level,
    cmd_night_light,
    cmd_target_humidity,
    is_supported_model,
    parse_status,
    unwrap,
)

from .conftest import DEVICE, STATUS


def test_parse_status():
    s = parse_status(STATUS)
    assert s.is_on is True
    assert s.mode == "auto"
    assert s.reported_mode == "autoPro"
    assert (s.humidity, s.target_humidity, s.mist_level) == (58, 50, 4)
    assert s.display is False and s.water_lacks is False
    assert s.light_on and s.light_brightness == 50 and s.light_kelvin == 3000


def test_parse_status_missing_light_and_bad_values():
    s = parse_status({"powerSwitch": 0, "workMode": "weird", "humidity": "x"})
    assert s.is_on is False and s.mode is None and s.humidity is None
    assert s.light_on is None
    with pytest.raises(VeSyncApiError):
        parse_status({"foo": 1})


def test_models():
    assert is_supported_model("LUH-N451S-WUS")
    assert is_supported_model("LUH-N451S-WEU")
    assert not is_supported_model("LAP-V201S-WUS")
    assert not is_supported_model(None)


def test_commands():
    assert cmd_target_humidity(50) == ("setTargetHumidity", {"targetHumidity": 50, "id": 0})
    with pytest.raises(ValueError):
        cmd_target_humidity(90)
    assert cmd_mist_level(5)[1] == {"levelIdx": 0, "virtualLevel": 5, "levelType": "mist"}
    with pytest.raises(ValueError):
        cmd_mist_level(0)
    with pytest.raises(ValueError):
        cmd_mist_level(6)
    assert cmd_night_light(False) == (
        "setLightStatus",
        {"nightLightSwitch": 0, "colorMode": "white"},
    )
    _, data = cmd_night_light(True, level=2, brightness=40, kelvin=3449)
    assert data == {
        "nightLightSwitch": 1,
        "colorMode": "white",
        "nightLightLevel": 2,
        "brightnessLevel2": 40,
        "colorTemperature": 3400,
    }
    with pytest.raises(ValueError):
        cmd_night_light(True, brightness=40)


def test_unwrap():
    ok = {"code": 0, "result": {"code": 0, "result": {"powerSwitch": 1}}}
    assert unwrap(ok, bypass=True) == {"powerSwitch": 1}
    assert unwrap({"code": 0, "result": {"code": 0, "traceId": "x"}}, bypass=True, write=True) == {}
    with pytest.raises(VeSyncApiError):
        unwrap({"code": 0, "result": {"code": 0}}, bypass=True)
    with pytest.raises(DeviceOfflineError):
        unwrap({"code": 0, "result": {"code": -11300030}}, bypass=True)
    with pytest.raises(VeSyncApiError):
        unwrap({"code": -1, "msg": "x"}, bypass=False)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    async def json(self, content_type=None):
        return self.payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def request(self, method, url, json=None, headers=None):
        self.calls.append((method, url, json))
        return FakeResponse(self.payloads.pop(0))


def _client(session, monkeypatch):
    client = NeoClassicClient(session, "user@example.com", "pw")
    logins = []

    async def login():
        logins.append(1)
        client._logged_in = True

    monkeypatch.setattr(client, "login", login)
    monkeypatch.setattr(type(client.manager), "account_id", property(lambda s: "acct"))
    monkeypatch.setattr(type(client.manager), "token", property(lambda s: "tok"))
    monkeypatch.setattr(type(client.manager), "current_region", property(lambda s: "US"))
    return client, logins


async def test_status_and_write_shape(monkeypatch):
    session = FakeSession(
        [
            {"code": 0, "result": {"code": 0, "result": STATUS}},
            {"code": 0, "result": {"code": 0, "traceId": "1"}},
        ]
    )
    client, logins = _client(session, monkeypatch)
    state = await client.get_status(DEVICE)
    assert state.target_humidity == 50
    await client.send(DEVICE, cmd_target_humidity(55))
    (m1, url1, body1), (m2, _, body2) = session.calls
    assert (m1, m2) == ("post", "put")
    assert url1.endswith(api.BYPASS_ENDPOINT)
    assert body1["payload"]["method"] == "getHumidifierStatus"
    assert body2["payload"]["data"] == {"targetHumidity": 55, "id": 0}
    assert body2["cid"] == DEVICE.cid and body2["configModule"] == DEVICE.config_module
    assert logins == [1]


async def test_token_expiry_relogs_once(monkeypatch):
    session = FakeSession(
        [
            {"code": -11012022, "msg": "token expired"},
            {"code": 0, "result": {"code": 0, "result": STATUS}},
        ]
    )
    client, logins = _client(session, monkeypatch)
    await client.get_status(DEVICE)
    assert len(logins) == 2


async def test_token_rejected_twice_is_auth_error(monkeypatch):
    session = FakeSession([{"code": -11012022}, {"code": -11012022}])
    client, _ = _client(session, monkeypatch)
    with pytest.raises(VeSyncAuthError):
        await client.get_status(DEVICE)


async def test_device_list_filters(monkeypatch):
    session = FakeSession(
        [
            {
                "code": 0,
                "result": {
                    "list": [
                        {"deviceType": "LAP-V201S-WUS", "cid": "p", "configModule": "x"},
                        {
                            "deviceType": "LUH-N451S-WUS",
                            "cid": "h",
                            "configModule": "m",
                            "deviceName": "Humid",
                        },
                    ]
                },
            }
        ]
    )
    client, _ = _client(session, monkeypatch)
    devices = await client.get_devices()
    assert [d.cid for d in devices] == ["h"]


async def test_mode_falls_back_when_rejected(monkeypatch):
    session = FakeSession(
        [
            {"code": 0, "result": {"code": 11000000}},
            {"code": 0, "result": {"code": 0, "traceId": "1"}},
        ]
    )
    client, _ = _client(session, monkeypatch)
    await client.send(DEVICE, api.cmd_mode("auto"))
    sent = [body["payload"]["data"]["workMode"] for _, _, body in session.calls]
    assert sent == ["autoPro", "auto"]


async def test_last_rejection_is_raised(monkeypatch):
    session = FakeSession([{"code": 0, "result": {"code": 11000000}}])
    client, _ = _client(session, monkeypatch)
    with pytest.raises(VeSyncApiError):
        await client.send(DEVICE, api.cmd_mode("manual"))
