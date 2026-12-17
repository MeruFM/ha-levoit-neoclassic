"""Minimal VeSync cloud client for the Levoit NeoClassic 450S.

pyvesync (already installed with Home Assistant's VeSync integration) is used
only to log in. Requests to the device go through Home Assistant's aiohttp
session so that the response envelopes can be checked here, including the
inner device code that pyvesync does not look at for unknown models.

Nothing in this module logs credentials, tokens or raw payloads.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from typing import Any

from aiohttp import ClientError, ClientSession
from pyvesync import VeSync
from pyvesync.const import API_BASE_URL_US, REGION_API_MAP
from pyvesync.models.base_models import DefaultValues
from pyvesync.utils.errors import ErrorCodes, ErrorTypes, VeSyncError, VeSyncLoginError
from pyvesync.utils.helpers import Helpers

from .const import (
    MAX_HUMIDITY,
    MAX_KELVIN,
    MAX_MIST_LEVEL,
    MIN_HUMIDITY,
    MIN_KELVIN,
    MIN_MIST_LEVEL,
    MODEL_PREFIXES,
    MODES,
    REPORTED_MODE_MAP,
)

_LOGGER = logging.getLogger(__name__)

DEVICES_ENDPOINT = "/cloud/v1/deviceManaged/devices"
BYPASS_ENDPOINT = "/cloud/v2/deviceManaged/bypassV2"
TIMEOUT = 20

# Codes VeSync uses for an expired or rejected token.
TOKEN_ERROR_CODES = {-11001022, -11012022, 4001004, -11001024}
# The device's answer to a command or value it does not accept.
INVALID_COMMAND_CODES = {11000000}
# Codes VeSync uses when the device itself is not connected to the cloud.
OFFLINE_CODES = {-11300030, -11300027, -11000086}


class VeSyncApiError(Exception):
    """A request failed. The message never contains a raw payload."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message if code is None else f"{message} (code {code})")
        self.code = code


class VeSyncAuthError(VeSyncApiError):
    """The account needs to log in again with new credentials."""


class DeviceOfflineError(VeSyncApiError):
    """One device is offline; others on the account may still work."""


def _error_type(code: int) -> str | None:
    """Classify a VeSync error code with pyvesync's table, if it knows it."""
    if code in TOKEN_ERROR_CODES:
        return ErrorTypes.TOKEN_ERROR
    if code in OFFLINE_CODES:
        return ErrorTypes.DEVICE_OFFLINE
    try:
        return ErrorCodes.get_error_info(code, None).error_type
    except Exception:  # noqa: BLE001 - an unknown code is just an API error
        return None


def is_supported_model(model: Any) -> bool:
    """Return True for NeoClassic 450S model codes."""
    return isinstance(model, str) and model.startswith(MODEL_PREFIXES)


@dataclass(frozen=True)
class Device:
    """Addressing details for one device. Not for diagnostics."""

    cid: str
    name: str
    model: str
    config_module: str
    region: str | None = None
    firmware: str | None = None
    mac: str | None = None


@dataclass
class NeoClassicState:
    """Parsed status of one NeoClassic 450S."""

    available: bool = True
    is_on: bool | None = None
    reported_mode: str | None = None
    humidity: int | None = None
    target_humidity: int | None = None
    mist_level: int | None = None
    display: bool | None = None
    water_lacks: bool | None = None
    water_tank_lifted: bool | None = None
    target_reached: bool | None = None
    light_on: bool | None = None
    light_level: int | None = None
    light_brightness_l1: int | None = None
    light_brightness_l2: int | None = None
    light_kelvin: int | None = None
    fields: list[str] = field(default_factory=list)

    @property
    def mode(self) -> str | None:
        """Mode as Home Assistant shows it (autoPro shows as auto)."""
        if self.reported_mode is None:
            return None
        return REPORTED_MODE_MAP.get(self.reported_mode)

    @property
    def light_brightness(self) -> int | None:
        """Brightness of the active night-light preset, 1-100."""
        if self.light_level == 2:
            return self.light_brightness_l2
        return self.light_brightness_l1

    def copy(self) -> NeoClassicState:
        """Return a copy that can be changed without touching this one."""
        return replace(self, fields=list(self.fields))


def _int(value: Any, low: int, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if value != int(value) or not low <= value <= high:
        return None
    return int(value)


def _bool(value: Any) -> bool | None:
    if value is True or value == 1:
        return True
    if value is False or value == 0:
        return False
    return None


def parse_status(result: dict[str, Any]) -> NeoClassicState:
    """Turn a getHumidifierStatus result into a state. Unknown fields stay None."""
    if not isinstance(result, dict) or "powerSwitch" not in result:
        raise VeSyncApiError("Unexpected humidifier status format")
    mode = result.get("workMode")
    state = NeoClassicState(
        is_on=_bool(result.get("powerSwitch")),
        reported_mode=mode if isinstance(mode, str) else None,
        humidity=_int(result.get("humidity"), 0, 100),
        target_humidity=_int(result.get("targetHumidity"), 0, 100),
        mist_level=_int(result.get("virtualLevel"), 0, 9),
        display=_bool(result.get("screenSwitch")),
        water_lacks=_bool(result.get("waterLacksState")),
        water_tank_lifted=_bool(result.get("waterTankLifted")),
        target_reached=_bool(result.get("autoStopState")),
        fields=sorted(result),
    )
    light = result.get("nightLight")
    if isinstance(light, dict):
        state.light_on = _bool(light.get("nightLightSwitch"))
        state.light_level = _int(light.get("nightLightLevel"), 1, 2)
        state.light_brightness_l1 = _int(light.get("brightness"), 0, 100)
        state.light_brightness_l2 = _int(light.get("brightnessLevel2"), 0, 100)
        state.light_kelvin = _int(light.get("colorTemperature"), MIN_KELVIN, MAX_KELVIN)
    return state


# ---------------------------------------------------------------------------
# Command builders. Each returns (bypass method, data) and validates input.
# ---------------------------------------------------------------------------


def cmd_power(on: bool) -> tuple[str, dict]:
    """Turn the humidifier on or off."""
    return "setSwitch", {"powerSwitch": int(bool(on)), "id": 0}


def cmd_target_humidity(value: int) -> tuple[str, dict]:
    """Set the target humidity, 30-80%."""
    value = int(round(value))
    if not MIN_HUMIDITY <= value <= MAX_HUMIDITY:
        raise ValueError(f"Target humidity must be {MIN_HUMIDITY}-{MAX_HUMIDITY}%")
    return "setTargetHumidity", {"targetHumidity": value, "id": 0}


def cmd_mode(mode: str) -> list[tuple[str, dict]]:
    """Select auto, manual or sleep. Returns commands to try in order.

    The 450S reports Auto (with the app's Smart sub-mode) as "autoPro" and
    rejects workMode "auto" with code 11000000, so Auto tries the names the
    cloud uses for it, newest first.
    """
    if mode not in MODES:
        raise ValueError(f"Unsupported mode {mode}")
    names = ["autoPro", "auto", "humidity"] if mode == "auto" else [mode]
    return [("setHumidityMode", {"workMode": name}) for name in names]


def cmd_mist_level(level: int) -> tuple[str, dict]:
    """Set the mist level, 1-5."""
    level = int(round(level))
    if not MIN_MIST_LEVEL <= level <= MAX_MIST_LEVEL:
        raise ValueError(f"Mist level must be {MIN_MIST_LEVEL}-{MAX_MIST_LEVEL}")
    # Same shape pyvesync uses for the other camelCase humidifiers
    # (Superior 6000S, OasisMist 1000S, Sprout). "id": 0 is rejected.
    return "setVirtualLevel", {"levelIdx": 0, "virtualLevel": level, "levelType": "mist"}


def cmd_display(on: bool) -> tuple[str, dict]:
    """Turn the display on or off."""
    return "setDisplay", {"screenSwitch": int(bool(on)), "id": 0}


def cmd_night_light(
    on: bool,
    *,
    level: int | None = None,
    brightness: int | None = None,
    kelvin: int | None = None,
) -> tuple[str, dict]:
    """Set the night light. Only the given settings are sent.

    Brightness belongs to one of two saved presets (L1/L2), so a brightness
    change needs the preset it applies to.
    """
    data: dict[str, Any] = {"nightLightSwitch": int(bool(on)), "colorMode": "white"}
    if brightness is not None:
        if level not in (1, 2):
            raise ValueError("Brightness needs preset 1 or 2")
        brightness = int(round(brightness))
        if not 1 <= brightness <= 100:
            raise ValueError("Brightness must be 1-100")
        data["nightLightLevel"] = level
        data["brightness" if level == 1 else "brightnessLevel2"] = brightness
    if kelvin is not None:
        kelvin = int(round(kelvin / 100) * 100)
        kelvin = max(MIN_KELVIN, min(MAX_KELVIN, kelvin))
        data["colorTemperature"] = kelvin
    return "setLightStatus", data


def unwrap(response: Any, *, bypass: bool, write: bool = False) -> dict:
    """Check the outer and (for bypass calls) inner response codes."""
    if not isinstance(response, dict) or not isinstance(response.get("code"), int):
        raise VeSyncApiError("Invalid VeSync response")
    layers = [response]
    if bypass:
        inner = response.get("result")
        if not isinstance(inner, dict) or not isinstance(inner.get("code"), int):
            raise VeSyncApiError("Missing device response")
        layers.append(inner)
    for layer in layers:
        code = layer["code"]
        if code == 0:
            continue
        kind = _error_type(code)
        if kind == ErrorTypes.TOKEN_ERROR:
            raise _TokenExpired(code)
        if kind == ErrorTypes.DEVICE_OFFLINE:
            raise DeviceOfflineError("Device is offline", code)
        raise VeSyncApiError("VeSync rejected the request", code)
    result = layers[-1].get("result")
    if write and result is None:
        # Some write acknowledgements only carry code and traceId.
        return {}
    if not isinstance(result, dict):
        raise VeSyncApiError("Missing result in VeSync response")
    return result


def _is_token_error(payload: dict) -> bool:
    codes = [payload.get("code")]
    inner = payload.get("result")
    if isinstance(inner, dict):
        codes.append(inner.get("code"))
    return any(
        isinstance(code, int) and code != 0 and _error_type(code) == ErrorTypes.TOKEN_ERROR
        for code in codes
    )


class _TokenExpired(VeSyncApiError):
    """Internal: retry once after logging in again."""

    def __init__(self, code: int | None = None) -> None:
        super().__init__("VeSync token expired", code)


class NeoClassicClient:
    """Log in to VeSync and talk to NeoClassic 450S humidifiers."""

    def __init__(
        self,
        session: ClientSession,
        username: str,
        password: str,
        time_zone: str | None = None,
    ) -> None:
        self._session = session
        kwargs: dict[str, Any] = {"session": session}
        if time_zone:
            kwargs["time_zone"] = time_zone
        self.manager = VeSync(username, password, **kwargs)
        self._lock = asyncio.Lock()
        self._logged_in = False

    async def login(self) -> None:
        """Log in with pyvesync's login flow."""
        try:
            ok = await self.manager.login()
        except VeSyncLoginError as err:
            raise VeSyncAuthError("VeSync login failed") from err
        except (VeSyncError, ClientError, TimeoutError) as err:
            raise VeSyncApiError("Could not reach VeSync to log in") from err
        if not ok:
            raise VeSyncAuthError("VeSync login failed")
        self._logged_in = True

    async def get_devices(self) -> list[Device]:
        """Return every NeoClassic 450S on the account."""

        def build() -> tuple[dict, dict]:
            body = {
                "acceptLanguage": DefaultValues.acceptLanguage,
                "accountID": self.manager.account_id,
                "appVersion": DefaultValues.appVersion,
                "method": "devices",
                "pageNo": 1,
                "pageSize": 100,
                "phoneBrand": DefaultValues.phoneBrand,
                "phoneOS": DefaultValues.phoneOS,
                "timeZone": self.manager.time_zone,
                "token": self.manager.token,
                "traceId": DefaultValues.newTraceId(),
                "userCountryCode": self.manager.country_code,
            }
            return body, Helpers.req_header_bypass()

        response = await self._request("post", DEVICES_ENDPOINT, build)
        result = unwrap(response, bypass=False)
        items = result.get("list")
        if not isinstance(items, list):
            raise VeSyncApiError("Missing device list")
        devices = []
        for item in items:
            if not isinstance(item, dict) or not is_supported_model(item.get("deviceType")):
                continue
            cid = item.get("cid")
            config_module = item.get("configModule")
            if not isinstance(cid, str) or not isinstance(config_module, str):
                continue
            devices.append(
                Device(
                    cid=cid,
                    name=item.get("deviceName") or "NeoClassic 450S",
                    model=item["deviceType"],
                    config_module=config_module,
                    region=item.get("deviceRegion"),
                    firmware=item.get("currentFirmVersion"),
                    mac=item.get("macID"),
                )
            )
        return devices

    async def get_status(self, device: Device) -> NeoClassicState:
        """Read the device status."""
        result = await self._bypass("post", device, "getHumidifierStatus", {}, write=False)
        return parse_status(result)

    async def send(
        self, device: Device, command: tuple[str, dict] | list[tuple[str, dict]]
    ) -> None:
        """Send a command built by one of the cmd_* functions.

        A list holds alternatives: each is tried in turn while the device
        rejects it as invalid (code 11000000).
        """
        commands = command if isinstance(command, list) else [command]
        for index, (method, data) in enumerate(commands):
            try:
                # The VeSync app (and Homebridge) send humidifier writes with PUT.
                await self._bypass("put", device, method, data, write=True)
            except VeSyncApiError as err:
                if err.code in INVALID_COMMAND_CODES and index < len(commands) - 1:
                    _LOGGER.debug("%s rejected %s, trying the next form", device.name, data)
                    continue
                raise
            return

    async def _bypass(
        self, http: str, device: Device, method: str, data: dict, *, write: bool
    ) -> dict:
        def build() -> tuple[dict, dict]:
            body = {
                "acceptLanguage": DefaultValues.acceptLanguage,
                "accountID": self.manager.account_id,
                "appVersion": DefaultValues.appVersion,
                "cid": device.cid,
                "configModule": device.config_module,
                "configModel": device.config_module,
                "deviceId": device.cid,
                "debugMode": False,
                "method": "bypassV2",
                "phoneBrand": DefaultValues.phoneBrand,
                "phoneOS": DefaultValues.phoneOS,
                "timeZone": self.manager.time_zone,
                "token": self.manager.token,
                "traceId": DefaultValues.newTraceId(),
                "userCountryCode": self.manager.country_code,
                "payload": {"method": method, "source": "APP", "data": data},
            }
            if device.region:
                body["deviceRegion"] = device.region
            return body, Helpers.req_header_bypass()

        response = await self._request(http, BYPASS_ENDPOINT, build)
        return unwrap(response, bypass=True, write=write)

    async def _request(self, http: str, endpoint: str, build) -> dict:
        """Send one request, logging in again once if the token expired."""
        async with self._lock:
            if not self._logged_in:
                await self.login()
            for attempt in (1, 2):
                body, headers = build()
                payload = await self._send(http, endpoint, body, headers)
                if _is_token_error(payload):
                    if attempt == 2:
                        raise VeSyncAuthError("VeSync rejected the new login") from None
                    _LOGGER.debug("VeSync token expired, logging in again")
                    self._logged_in = False
                    await self.login()
                    continue
                return payload
        raise VeSyncApiError("Unreachable")  # pragma: no cover

    async def _send(self, http: str, endpoint: str, body: dict, headers: dict) -> dict:
        base = REGION_API_MAP.get(self.manager.current_region, API_BASE_URL_US)
        try:
            async with asyncio.timeout(TIMEOUT):
                async with self._session.request(
                    http, base + endpoint, json=body, headers=headers
                ) as resp:
                    if resp.status == 401:
                        return {"code": -11001022}
                    if resp.status != 200:
                        raise VeSyncApiError(f"VeSync HTTP status {resp.status}")
                    payload = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as err:
            raise VeSyncApiError("Could not connect to VeSync") from err
        if not isinstance(payload, dict):
            raise VeSyncApiError("Invalid VeSync response")
        return payload
