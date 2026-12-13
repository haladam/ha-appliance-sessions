"""Session sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ApplianceConfigEntry
from .const import RECENT_SESSIONS_ATTR
from .coordinator import ApplianceSessions
from .entity import ApplianceEntity


def _current(rt: ApplianceSessions, key: str) -> float:
    session = rt.current_session()
    return session[key] if session else 0


def _last(rt: ApplianceSessions, key: str) -> Any:
    session = rt.last_session
    return session[key] if session else None


def _minutes(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds / 60, 1)


def _last_end(rt: ApplianceSessions) -> datetime | None:
    end = _last(rt, "end")
    return dt_util.parse_datetime(end) if end else None


def _last_attrs(rt: ApplianceSessions) -> dict[str, Any]:
    session = rt.last_session
    if not session:
        return {}
    return {
        "start": session["start"],
        "end": session["end"],
        "duration_min": _minutes(session["duration_s"]),
        "energy_kwh": session["energy_kwh"],
        "cost": session["cost"],
        "peak_power_w": session["peak_power_w"],
        "avg_price": session.get("avg_price"),
    }


def _current_attrs(rt: ApplianceSessions) -> dict[str, Any]:
    session = rt.current_session()
    return {"started": session["start"] if session else None}


@dataclass(frozen=True, kw_only=True)
class ApplianceSensorDescription(SensorEntityDescription):
    value_fn: Callable[[ApplianceSessions], Any]
    attrs_fn: Callable[[ApplianceSessions], dict[str, Any]] | None = None
    monetary: bool = False


SENSORS: tuple[ApplianceSensorDescription, ...] = (
    ApplianceSensorDescription(
        key="current_session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda rt: _current(rt, "energy_kwh"),
        attrs_fn=_current_attrs,
    ),
    ApplianceSensorDescription(
        key="current_session_cost",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        monetary=True,
        value_fn=lambda rt: round(_current(rt, "cost"), 4),
    ),
    ApplianceSensorDescription(
        key="current_session_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda rt: _minutes(_current(rt, "duration_s")),
        # Full live session (incl. power zones) for the Appliance Session card
        attrs_fn=lambda rt: {"session": rt.current_session()},
    ),
    ApplianceSensorDescription(
        key="last_session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda rt: _last(rt, "energy_kwh"),
        attrs_fn=_last_attrs,
    ),
    ApplianceSensorDescription(
        key="last_session_cost",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        monetary=True,
        value_fn=lambda rt: _last(rt, "cost"),
    ),
    ApplianceSensorDescription(
        key="last_session_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda rt: _minutes(_last(rt, "duration_s")),
    ),
    ApplianceSensorDescription(
        key="last_session_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last_end,
    ),
    ApplianceSensorDescription(
        key="total_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda rt: round(rt.total_energy, 4),
    ),
    ApplianceSensorDescription(
        key="total_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        monetary=True,
        value_fn=lambda rt: round(rt.total_cost, 4),
    ),
    ApplianceSensorDescription(
        key="session_count",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda rt: rt.session_count,
        attrs_fn=lambda rt: {"recent_sessions": rt.recent_sessions(RECENT_SESSIONS_ATTR)},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ApplianceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        ApplianceSensor(entry.runtime_data, description) for description in SENSORS
    )


class ApplianceSensor(ApplianceEntity, SensorEntity):
    """A sensor computed from the session log."""

    entity_description: ApplianceSensorDescription
    # The session list can be large; keep it out of the recorder database
    _unrecorded_attributes = frozenset({"recent_sessions", "session"})

    def __init__(self, runtime: ApplianceSessions, description: ApplianceSensorDescription) -> None:
        super().__init__(runtime, description.key)
        self.entity_description = description
        if description.monetary:
            self._attr_native_unit_of_measurement = runtime.currency

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.runtime)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.runtime)
