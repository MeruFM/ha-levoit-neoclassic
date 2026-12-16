# Levoit NeoClassic for Home Assistant

A custom integration for the **Levoit NeoClassic 450S** smart humidifier
(VeSync model `LUH-N451S-*`), which Home Assistant's built-in VeSync
integration does not support yet. It runs alongside the built-in VeSync
integration and does not touch the devices that integration already handles.

## What you get

| Entity | What it does |
| --- | --- |
| Humidifier | On/off, mode (auto, manual, sleep), target humidity 30–80%, current humidity, action (humidifying/idle/off) |
| Mist level (number) | 1–5 |
| Night light (light) | On/off, brightness, white colour temperature 1700–5500 K |
| Display (switch) | Front display on/off |
| Humidity (sensor) | The humidifier's built-in humidity reading |
| Water low, Water tank removed (binary sensors) | Water problems |

When the app shows **Auto** with the *Smart* sub-mode, the cloud reports
`autoPro`. Home Assistant shows that as `auto`, and the humidifier entity's
`device_mode` attribute keeps the exact value.

The VeSync cloud can keep reporting the old value for a few minutes after a
change. The integration shows the value you set right away and keeps it for up
to 4 minutes until the cloud catches up.

## Install

### HACS

1. HACS → three-dot menu → **Custom repositories** → add this repository's URL
   with type **Integration**.
2. Install **Levoit NeoClassic** and restart Home Assistant.

### Manually

Copy `custom_components/levoit_neoclassic` into `/config/custom_components/`
and restart Home Assistant.

## Set up

**Settings → Devices & services → Add integration → Levoit NeoClassic.**

If the built-in VeSync integration is already set up, choose **Use the VeSync
integration's account**. The login is read from that entry, so no password is
stored twice. Otherwise sign in with your VeSync email and password.

## Holding humidity with a separate sensor

The humidifier's own sensor sits next to the mist and reads high. The
blueprint in `blueprints/automation/levoit_neoclassic/` turns the humidifier
on below a target and off above it using any humidity sensor you pick (a
Zigbee sensor by the plants, for example). Default: 50% ± 3%.

The 450S turns its night light off whenever it is powered off. So by default
the blueprint stops misting by switching to Auto with a 30% target instead of
powering off (the humidifier's own sensor reads well above 30%, so it idles),
which keeps the night light on. Choose "Power off" if you prefer.

Import it from **Settings → Automations → Blueprints → Import blueprint** with
the raw URL of `hold_humidity_with_sensor.yaml`, or copy the file to
`/config/blueprints/automation/levoit_neoclassic/`.

## How it talks to VeSync

pyvesync (installed with Home Assistant's VeSync integration) is used only to
log in. Status comes from `getHumidifierStatus` on VeSync's bypassV2 endpoint;
commands are `setSwitch`, `setHumidityMode`, `setTargetHumidity`,
`setVirtualLevel`, `setDisplay` and `setLightStatus`. The command shapes follow
[homebridge-levoit-humidifiers](https://github.com/pschroeder89/homebridge-levoit-humidifiers)
and the observations recorded by
[ha-vesync-extended](https://github.com/smokey-live/ha-vesync-extended).

Confirmed on a `LUH-N451S-WUS`: mode changes and mist levels 1–5 (6–9 are
rejected with code 11000000). Power, target humidity, display and the night
light commands were also confirmed by ha-vesync-extended on the same model.

## Development

```
pip install pytest-homeassistant-custom-component "pyvesync==3.5.1"
pytest
```
