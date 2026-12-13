"""Session log as a calendar: every session is an event."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ApplianceConfigEntry
from .coordinator import ApplianceSessions
from .entity import ApplianceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ApplianceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SessionCalendar(entry.runtime_data, "sessions")])


def _event(rt: ApplianceSessions, session: dict[str, Any], running: bool) -> CalendarEvent:
    start = dt_util.parse_datetime(session["start"])
    if running:
        end = dt_util.utcnow()
    else:
        end = dt_util.parse_datetime(session["end"])
    if end <= start:
        end = start + timedelta(seconds=1)
    currency = rt.currency
    energy = session["energy_kwh"]
    cost = session["cost"]
    minutes = round(session["duration_s"] / 60)
    summary = f"{rt.name}: {energy:.2f} kWh, {cost:.2f} {currency}"
    if running:
        summary += " (running)"
    lines = [
        f"Duration: {minutes} min",
        f"Energy: {energy:.3f} kWh",
        f"Cost: {cost:.2f} {currency}",
        f"Peak power: {session['peak_power_w']:.0f} W",
    ]
    if session.get("avg_price") is not None:
        lines.append(f"Average price: {session['avg_price']:.4f} {currency}/kWh")
    return CalendarEvent(
        start=start,
        end=end,
        summary=summary,
        description="\n".join(lines),
        uid=session["id"],
    )


class SessionCalendar(ApplianceEntity, CalendarEntity):
    """Calendar with one event per session."""

    @property
    def event(self) -> CalendarEvent | None:
        current = self.runtime.current_session()
        if current:
            return _event(self.runtime, current, running=True)
        last = self.runtime.last_session
        return _event(self.runtime, last, running=False) if last else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = []
        for session in self.runtime.sessions:
            event = _event(self.runtime, session, running=False)
            if event.end > start_date and event.start < end_date:
                events.append(event)
        current = self.runtime.current_session()
        if current:
            event = _event(self.runtime, current, running=True)
            if event.end > start_date and event.start < end_date:
                events.append(event)
        return events
