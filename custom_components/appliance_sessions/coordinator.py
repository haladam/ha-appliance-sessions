"""Runtime object for one appliance: listens to sensors, keeps the log."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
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
    EVENT_SESSION_ENDED,
    EVENT_SESSION_STARTED,
    MAX_STORED_SESSIONS,
    PRESETS,
    SAVE_DELAY_S,
    STORAGE_VERSION,
    TICK_INTERVAL_S,
)
from .session import EVENT_ENDED, EVENT_STARTED, SessionTracker, TrackerConfig

_LOGGER = logging.getLogger(__name__)


def _float_state(state: State | None) -> float | None:
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


def power_w(state: State | None) -> float | None:
    """Power in W from a power sensor state (W or kW)."""
    value = _float_state(state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement", "")).lower()
    if unit == "kw":
        return value * 1000
    if unit == "mw":
        return value * 1_000_000
    return value


def energy_kwh(state: State | None) -> float | None:
    """Energy in kWh from an energy sensor state (Wh, kWh or MWh)."""
    value = _float_state(state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement", "")).lower()
    if unit == "wh":
        return value / 1000
    if unit == "mwh":
        return value * 1000
    return value


def price_per_kwh(state: State | None) -> float | None:
    """Price in currency/kWh. Handles ct/kWh, €/MWh, €/Wh style units."""
    value = _float_state(state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement", "")).lower().replace(" ", "")
    if unit.startswith(("ct", "cent", "c/")) or unit.startswith("¢"):
        value /= 100
    if unit.endswith("/mwh"):
        value /= 1000
    elif unit.endswith("/wh"):
        value *= 1000
    return value


class ApplianceSessions:
    """Session tracking and session log for one appliance."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.config: dict[str, Any] = {**entry.data, **entry.options}
        self.name: str = entry.title
        self.appliance_type: str = self.config.get(CONF_APPLIANCE_TYPE, "other")
        preset = PRESETS.get(self.appliance_type, PRESETS["other"])

        def opt(key: str) -> float:
            value = self.config.get(key)
            return float(preset[key] if value is None else value)

        self.power_entity: str = self.config[CONF_POWER_ENTITY]
        self.energy_entity: str | None = self.config.get(CONF_ENERGY_ENTITY) or None
        self.price_entity: str | None = self.config.get(CONF_PRICE_ENTITY) or None
        fixed = self.config.get(CONF_FIXED_PRICE)
        self.fixed_price: float | None = float(fixed) if fixed not in (None, "") else None

        self.tracker = SessionTracker(
            TrackerConfig(
                start_power=opt(CONF_START_POWER),
                start_delay=opt(CONF_START_DELAY),
                stop_power=opt(CONF_STOP_POWER),
                stop_delay=opt(CONF_STOP_DELAY),
                min_duration=opt(CONF_MIN_DURATION),
                min_energy=opt(CONF_MIN_ENERGY),
                use_energy_counter=self.energy_entity is not None,
            )
        )
        self.sessions: list[dict[str, Any]] = []  # oldest first
        self.total_energy = 0.0
        self.total_cost = 0.0
        self.session_count = 0

        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._deadline_unsub: CALLBACK_TYPE | None = None

    # ----------------------------------------------------------------- setup

    @property
    def currency(self) -> str:
        return self.hass.config.currency

    async def async_start(self) -> None:
        data = await self._store.async_load() or {}
        self.sessions = data.get("sessions", [])
        totals = data.get("totals", {})
        self.total_energy = float(totals.get("energy_kwh", 0.0))
        self.total_cost = float(totals.get("cost", 0.0))
        self.session_count = int(totals.get("count", len(self.sessions)))
        self.tracker.restore(data.get("active"))

        now = dt_util.utcnow()
        self._read_price()
        if self.energy_entity:
            # Feeds the counter; an open session picks up energy used while HA was down
            self.tracker.update_energy(now, energy_kwh(self.hass.states.get(self.energy_entity)))
        self._handle(self.tracker.update_power(now, power_w(self.hass.states.get(self.power_entity))))

        entities = [self.power_entity]
        if self.energy_entity:
            entities.append(self.energy_entity)
        if self.price_entity:
            entities.append(self.price_entity)
        self._unsubs.append(
            async_track_state_change_event(self.hass, entities, self._on_state_change)
        )
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._on_tick, timedelta(seconds=TICK_INTERVAL_S)
            )
        )
        self._schedule_deadline()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._deadline_unsub:
            self._deadline_unsub()
            self._deadline_unsub = None
        await self._store.async_save(self._data_to_save())

    # ------------------------------------------------------------- listeners

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)

        @callback
        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def async_notify(self) -> None:
        self._notify()

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # ---------------------------------------------------------------- inputs

    def _read_price(self) -> None:
        if self.price_entity:
            self.tracker.update_price(price_per_kwh(self.hass.states.get(self.price_entity)))
        elif self.fixed_price is not None:
            self.tracker.update_price(self.fixed_price)

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        new_state = event.data["new_state"]
        now = dt_util.utcnow()
        if entity_id == self.price_entity:
            self.tracker.update_price(price_per_kwh(new_state))
            return
        if entity_id == self.energy_entity:
            self.tracker.update_energy(now, energy_kwh(new_state))
            self._store.async_delay_save(self._data_to_save, SAVE_DELAY_S)
            if self.tracker.phase != "idle":
                self._notify()
            return
        if entity_id == self.power_entity:
            phase = self.tracker.phase
            self._handle(self.tracker.update_power(now, power_w(new_state)))
            if self.tracker.phase != phase:
                self._store.async_delay_save(self._data_to_save, SAVE_DELAY_S)
                self._schedule_deadline()
            self._notify()

    @callback
    def _on_tick(self, now: datetime) -> None:
        phase = self.tracker.phase
        self._handle(self.tracker.tick(dt_util.utcnow()))
        if phase != "idle" or self.tracker.phase != phase:
            self._store.async_delay_save(self._data_to_save, SAVE_DELAY_S)
            self._notify()

    @callback
    def _schedule_deadline(self) -> None:
        if self._deadline_unsub:
            self._deadline_unsub()
            self._deadline_unsub = None
        deadline = self.tracker.next_deadline()
        if deadline is None:
            return

        @callback
        def _fire(now: datetime) -> None:
            self._deadline_unsub = None
            self._handle(self.tracker.tick(dt_util.utcnow()))
            self._schedule_deadline()
            self._notify()

        self._deadline_unsub = async_track_point_in_utc_time(
            self.hass, _fire, deadline + timedelta(seconds=1)
        )

    # --------------------------------------------------------------- results

    @callback
    def _handle(self, events: list[tuple[str, dict]]) -> None:
        for kind, record in events:
            if kind == EVENT_STARTED:
                self.hass.bus.async_fire(
                    EVENT_SESSION_STARTED, self._event_data(record)
                )
            elif kind == EVENT_ENDED:
                self.sessions.append(record)
                del self.sessions[:-MAX_STORED_SESSIONS]
                self.total_energy += record["energy_kwh"]
                self.total_cost += record["cost"]
                self.session_count += 1
                self._store.async_delay_save(self._data_to_save, 1)
                self.hass.bus.async_fire(EVENT_SESSION_ENDED, self._event_data(record))
                _LOGGER.debug("%s session ended: %s", self.name, record)
            else:
                _LOGGER.debug("%s session discarded: %s", self.name, record)

    def _event_data(self, record: dict) -> dict:
        return {
            "appliance": self.name,
            "appliance_type": self.appliance_type,
            "config_entry_id": self.entry.entry_id,
            "currency": self.currency,
            **record,
        }

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "sessions": self.sessions,
            "totals": {
                "energy_kwh": round(self.total_energy, 4),
                "cost": round(self.total_cost, 4),
                "count": self.session_count,
            },
            "active": self.tracker.to_dict(),
        }

    # ----------------------------------------------------------------- views

    @property
    def last_session(self) -> dict[str, Any] | None:
        return self.sessions[-1] if self.sessions else None

    def current_session(self) -> dict[str, Any] | None:
        """The confirmed running session, if any."""
        if not self.tracker.is_running:
            return None
        return self.tracker.snapshot(dt_util.utcnow())

    def recent_sessions(self, limit: int) -> list[dict[str, Any]]:
        """Newest first."""
        return list(reversed(self.sessions[-limit:])) if limit > 0 else []

    async def async_clear_history(self) -> None:
        self.sessions = []
        self.total_energy = 0.0
        self.total_cost = 0.0
        self.session_count = 0
        await self._store.async_save(self._data_to_save())
        self._notify()

    async def async_remove_store(self) -> None:
        await self._store.async_remove()
