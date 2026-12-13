"""Config and options flow: one entry per appliance."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    APPLIANCE_TYPES,
    CONF_APPLIANCE_TYPE,
    CONF_ENERGY_ENTITY,
    CONF_FIXED_PRICE,
    CONF_MIN_DURATION,
    CONF_MIN_ENERGY,
    CONF_POWER_ENTITY,
    CONF_PRICE_ENTITY,
    CONF_START_DELAY,
    CONF_START_POWER,
    CONF_STOP_DELAY,
    CONF_STOP_POWER,
    DOMAIN,
    PRESETS,
)

DURATION_KEYS = (CONF_START_DELAY, CONF_STOP_DELAY, CONF_MIN_DURATION)
DETECTION_KEYS = (
    CONF_START_POWER,
    CONF_START_DELAY,
    CONF_STOP_POWER,
    CONF_STOP_DELAY,
    CONF_MIN_DURATION,
    CONF_MIN_ENERGY,
)


def _to_seconds(value: Any) -> float:
    if isinstance(value, dict):
        return (
            float(value.get("days", 0)) * 86400
            + float(value.get("hours", 0)) * 3600
            + float(value.get("minutes", 0)) * 60
            + float(value.get("seconds", 0))
        )
    return float(value)


def _to_duration(seconds: float) -> dict[str, int]:
    seconds = int(seconds)
    return {
        "hours": seconds // 3600,
        "minutes": (seconds % 3600) // 60,
        "seconds": seconds % 60,
    }


def _watts(maximum: float = 10000) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0, max=maximum, step=1, unit_of_measurement="W",
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _sources_schema() -> dict:
    return {
        vol.Required(CONF_POWER_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.POWER
            )
        ),
        vol.Optional(CONF_ENERGY_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.ENERGY
            )
        ),
        vol.Optional(CONF_PRICE_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["sensor", "input_number", "number"])
        ),
        vol.Optional(CONF_FIXED_PRICE): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=10, step="any", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }


def _detection_schema() -> dict:
    duration = selector.DurationSelector(selector.DurationSelectorConfig())
    return {
        vol.Required(CONF_START_POWER): _watts(),
        vol.Required(CONF_START_DELAY): duration,
        vol.Required(CONF_STOP_POWER): _watts(),
        vol.Required(CONF_STOP_DELAY): duration,
        vol.Required(CONF_MIN_DURATION): duration,
        vol.Required(CONF_MIN_ENERGY): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100, step="any", unit_of_measurement="kWh",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }


def _detection_suggested(values: dict[str, Any]) -> dict[str, Any]:
    return {
        key: _to_duration(values[key]) if key in DURATION_KEYS else values[key]
        for key in DETECTION_KEYS
        if key in values
    }


def _normalize_detection(user_input: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for key in DETECTION_KEYS:
        value = user_input[key]
        out[key] = _to_seconds(value) if key in DURATION_KEYS else float(value)
    return out


def _validate(data: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if data[CONF_STOP_POWER] > data[CONF_START_POWER]:
        errors[CONF_STOP_POWER] = "stop_above_start"
    return errors


def _sources_from_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Store optional fields explicitly so clearing them in options works."""
    fixed = user_input.get(CONF_FIXED_PRICE)
    return {
        CONF_POWER_ENTITY: user_input[CONF_POWER_ENTITY],
        CONF_ENERGY_ENTITY: user_input.get(CONF_ENERGY_ENTITY) or None,
        CONF_PRICE_ENTITY: user_input.get(CONF_PRICE_ENTITY) or None,
        CONF_FIXED_PRICE: float(fixed) if fixed not in (None, "") else None,
    }


class ApplianceSessionsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an appliance."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_POWER_ENTITY])
            self._abort_if_unique_id_configured()
            self._data = {
                CONF_NAME: user_input[CONF_NAME],
                CONF_APPLIANCE_TYPE: user_input[CONF_APPLIANCE_TYPE],
                **_sources_from_input(user_input),
            }
            return await self.async_step_detection()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): selector.TextSelector(),
                vol.Required(CONF_APPLIANCE_TYPE, default="other"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=APPLIANCE_TYPES,
                        translation_key=CONF_APPLIANCE_TYPE,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                **_sources_schema(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_detection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            detection = _normalize_detection(user_input)
            errors = _validate(detection)
            if not errors:
                data = {**self._data, **detection}
                title = data.pop(CONF_NAME)
                return self.async_create_entry(title=title, data=data)

        preset = PRESETS[self._data[CONF_APPLIANCE_TYPE]]
        schema = self.add_suggested_values_to_schema(
            vol.Schema(_detection_schema()),
            _detection_suggested(user_input and _normalize_detection(user_input) or preset),
        )
        return self.async_show_form(
            step_id="detection",
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ApplianceSessionsOptionsFlow()


class ApplianceSessionsOptionsFlow(OptionsFlow):
    """Change sources and detection settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            detection = _normalize_detection(user_input)
            errors = _validate(detection)
            if not errors:
                return self.async_create_entry(
                    data={**_sources_from_input(user_input), **detection}
                )
            current = {**current, **_sources_from_input(user_input), **detection}

        suggested = {
            key: current.get(key)
            for key in (CONF_POWER_ENTITY, CONF_ENERGY_ENTITY, CONF_PRICE_ENTITY, CONF_FIXED_PRICE)
            if current.get(key) is not None
        }
        preset = PRESETS.get(current.get(CONF_APPLIANCE_TYPE, "other"), PRESETS["other"])
        suggested |= _detection_suggested({**preset, **{k: v for k, v in current.items() if v is not None}})
        schema = self.add_suggested_values_to_schema(
            vol.Schema({**_sources_schema(), **_detection_schema()}), suggested
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
