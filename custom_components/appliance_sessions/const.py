"""Constants for Appliance Sessions."""

from __future__ import annotations

DOMAIN = "appliance_sessions"

CONF_APPLIANCE_TYPE = "appliance_type"
CONF_POWER_ENTITY = "power_entity"
CONF_ENERGY_ENTITY = "energy_entity"
CONF_PRICE_ENTITY = "price_entity"
CONF_FIXED_PRICE = "fixed_price"
CONF_START_POWER = "start_power"
CONF_START_DELAY = "start_delay"
CONF_STOP_POWER = "stop_power"
CONF_STOP_DELAY = "stop_delay"
CONF_MIN_DURATION = "min_duration"
CONF_MIN_ENERGY = "min_energy"

STORAGE_VERSION = 1
MAX_STORED_SESSIONS = 1000
RECENT_SESSIONS_ATTR = 10
TICK_INTERVAL_S = 30
SAVE_DELAY_S = 60

EVENT_SESSION_STARTED = f"{DOMAIN}_session_started"
EVENT_SESSION_ENDED = f"{DOMAIN}_session_ended"

SERVICE_GET_SESSIONS = "get_sessions"

APPLIANCE_TYPES = [
    "oven",
    "dishwasher",
    "washing_machine",
    "dryer",
    "cooktop",
    "3d_printer",
    "other",
]

# Detection defaults per appliance type. Delays and durations in seconds.
PRESETS: dict[str, dict[str, float]] = {
    "oven": {
        CONF_START_POWER: 100,
        CONF_START_DELAY: 30,
        CONF_STOP_POWER: 50,
        CONF_STOP_DELAY: 15 * 60,  # bridges thermostat pauses
        CONF_MIN_DURATION: 5 * 60,
        CONF_MIN_ENERGY: 0.05,
    },
    "dishwasher": {
        CONF_START_POWER: 20,
        CONF_START_DELAY: 60,
        CONF_STOP_POWER: 5,
        CONF_STOP_DELAY: 30 * 60,  # drying phase sits near 0 W for a long time
        CONF_MIN_DURATION: 10 * 60,
        CONF_MIN_ENERGY: 0.05,
    },
    "washing_machine": {
        CONF_START_POWER: 10,
        CONF_START_DELAY: 60,
        CONF_STOP_POWER: 5,
        CONF_STOP_DELAY: 10 * 60,  # soaking and pauses between phases
        CONF_MIN_DURATION: 10 * 60,
        CONF_MIN_ENERGY: 0.05,
    },
    "dryer": {
        CONF_START_POWER: 50,
        CONF_START_DELAY: 60,
        CONF_STOP_POWER: 10,
        CONF_STOP_DELAY: 5 * 60,
        CONF_MIN_DURATION: 10 * 60,
        CONF_MIN_ENERGY: 0.1,
    },
    "cooktop": {
        CONF_START_POWER: 50,
        CONF_START_DELAY: 10,
        CONF_STOP_POWER: 20,
        CONF_STOP_DELAY: 10 * 60,  # pot swaps, lid off, resting
        CONF_MIN_DURATION: 2 * 60,
        CONF_MIN_ENERGY: 0.02,
    },
    "3d_printer": {
        CONF_START_POWER: 20,  # idle with the printer on is about 5-10 W
        CONF_START_DELAY: 30,
        CONF_STOP_POWER: 15,
        CONF_STOP_DELAY: 3 * 60,  # a plate swap between prints ends the session
        CONF_MIN_DURATION: 5 * 60,
        CONF_MIN_ENERGY: 0.01,
    },
    "other": {
        CONF_START_POWER: 10,
        CONF_START_DELAY: 30,
        CONF_STOP_POWER: 5,
        CONF_STOP_DELAY: 5 * 60,
        CONF_MIN_DURATION: 60,
        CONF_MIN_ENERGY: 0.01,
    },
}

TYPE_ICONS = {
    "oven": "mdi:stove",
    "dishwasher": "mdi:dishwasher",
    "washing_machine": "mdi:washing-machine",
    "dryer": "mdi:tumble-dryer",
    "cooktop": "mdi:pot-steam",
    "3d_printer": "mdi:printer-3d",
    "other": "mdi:power-plug",
}
