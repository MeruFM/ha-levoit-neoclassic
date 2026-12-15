"""Constants for the Levoit NeoClassic integration."""

from __future__ import annotations

DOMAIN = "levoit_neoclassic"

CONF_SOURCE_ENTRY = "source_entry_id"
CONF_POLL_INTERVAL = "poll_interval"
DEFAULT_POLL_INTERVAL = 60
MIN_POLL_INTERVAL = 30

PLATFORMS = ["binary_sensor", "humidifier", "light", "number", "sensor", "switch"]

# NeoClassic 450S model codes start with this prefix (LUH-N451S-WUS in the US).
MODEL_PREFIXES = ("LUH-N451S-",)

MIN_HUMIDITY = 30
MAX_HUMIDITY = 80
MIN_MIST_LEVEL = 1
# The 450S rejects levels above 5 (code 11000000), tested on LUH-N451S-WUS.
MAX_MIST_LEVEL = 5
MIN_KELVIN = 1700
MAX_KELVIN = 5500

# Modes Home Assistant can select, and how cloud-reported modes map to them.
MODES = ("auto", "manual", "sleep")
REPORTED_MODE_MAP = {
    "auto": "auto",
    "autoPro": "auto",
    "humidity": "auto",
    "manual": "manual",
    "sleep": "sleep",
}

# How long a value we just set wins over a cloud status that has not caught up.
PENDING_SECONDS = 240
