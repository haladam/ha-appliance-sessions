"""Session detection for a single appliance.

Pure Python, no Home Assistant imports, so it can be unit tested on its own.

State machine:

    IDLE --power > start_power--> STARTING --held for start_delay--> RUNNING
    STARTING --power <= start_power--> IDLE (spike, discarded)
    RUNNING --power <= stop_power--> STOPPING
    STOPPING --power > stop_power--> RUNNING (thermostat pause, program pause, ...)
    STOPPING --held for stop_delay--> IDLE (session finished)

Energy is counted from the moment power first crosses the start threshold,
so the start delay loses nothing. The session end time is the moment power
dropped (not the end of the stop delay), so the off delay does not inflate
the duration.

Energy comes from a cumulative energy counter when one is configured: each
increase while a session is open is added, and costed at the price valid at
that moment (works with dynamic tariffs). Without a counter, power is
integrated over time instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any
import uuid

IDLE = "idle"
STARTING = "starting"
RUNNING = "running"
STOPPING = "stopping"

EVENT_STARTED = "started"
EVENT_ENDED = "ended"
EVENT_DISCARDED = "discarded"

# Ignore counter jumps larger than this between two readings (sensor
# re-baselined, device replaced, ...). 20 kWh is far beyond any household
# appliance between two updates.
MAX_ENERGY_STEP_KWH = 20.0

# Power histogram resolution (W) used for the power zones
BIN_W = 10
ZONE_COUNT = 4


def compute_zones(hist: dict[int, float], peak: float, count: int = ZONE_COUNT) -> list[dict]:
    """Split session time into equal power bands of the session's peak power.

    Zone 1 covers 0-25 % of peak (including pauses at 0 W), zone 4 75-100 %.
    """
    if peak <= 0:
        return []
    acc = [[0.0, 0.0] for _ in range(count)]  # seconds, watt-seconds
    for power, seconds in hist.items():
        idx = 0 if power <= 0 else min(count - 1, max(0, math.ceil(power / peak * count) - 1))
        acc[idx][0] += seconds
        acc[idx][1] += power * seconds
    total = sum(a[0] for a in acc) or 1.0
    return [
        {
            "zone": i + 1,
            "from_w": round(peak * i / count),
            "to_w": round(peak * (i + 1) / count),
            "seconds": round(sec),
            "share": round(sec / total, 4),
            "avg_w": round(ws / sec, 1) if sec > 0 else None,
            "energy_kwh": round(ws / 3_600_000, 4),
        }
        for i, (sec, ws) in enumerate(acc)
    ]


@dataclass
class TrackerConfig:
    """Detection settings. Times in seconds, power in W, energy in kWh."""

    start_power: float = 10.0
    start_delay: float = 30.0
    stop_power: float = 5.0
    stop_delay: float = 300.0
    min_duration: float = 60.0
    min_energy: float = 0.01
    use_energy_counter: bool = True


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class SessionTracker:
    """Tracks sessions of one appliance."""

    def __init__(self, config: TrackerConfig) -> None:
        self.config = config
        self.phase = IDLE
        self.last_power: float | None = None
        self.last_power_time: datetime | None = None
        self.last_energy: float | None = None  # last counter reading, kWh
        self.last_price: float | None = None  # currency per kWh

        # Open session (STARTING / RUNNING / STOPPING)
        self.session_id: str | None = None
        self.started: datetime | None = None
        self.stop_since: datetime | None = None
        self.energy = 0.0
        self.cost = 0.0
        self.peak_power = 0.0
        self.hist: dict[int, float] = {}
        # Time spent below the stop threshold; kept only if the session resumes
        self.pending_hist: dict[int, float] = {}

    # ------------------------------------------------------------------ inputs

    def update_price(self, price: float | None) -> None:
        """Set the current price (currency per kWh)."""
        if price is not None:
            self.last_price = price

    def update_energy(self, now: datetime, energy_kwh: float | None) -> None:
        """Feed a new reading of the cumulative energy counter."""
        if energy_kwh is None:
            return
        previous = self.last_energy
        self.last_energy = energy_kwh
        if previous is None or not self.config.use_energy_counter:
            return
        delta = energy_kwh - previous
        if delta <= 0 or delta > MAX_ENERGY_STEP_KWH:
            # Counter reset, rounding jitter or a re-baseline: no energy added.
            return
        if self.phase != IDLE:
            self._add_energy(delta)

    def update_power(self, now: datetime, power: float | None) -> list[tuple[str, dict]]:
        """Feed a new power reading (W). Returns events."""
        if power is None:
            # Unavailable: stop integrating, keep the phase as it is.
            self._integrate(now)
            self.last_power = None
            self.last_power_time = now
            return []

        # Run timers that expired before this reading first
        events: list[tuple[str, dict]] = self.tick(now)
        self._integrate(now)
        self.last_power = power
        self.last_power_time = now
        cfg = self.config

        if self.phase == IDLE:
            if power > cfg.start_power:
                self._open(now)
                self.phase = STARTING
                self.peak_power = power
        elif self.phase == STARTING:
            if power <= cfg.start_power:
                events.append((EVENT_DISCARDED, self.snapshot(now)))
                self._close()
            else:
                self.peak_power = max(self.peak_power, power)
        elif self.phase == RUNNING:
            self.peak_power = max(self.peak_power, power)
            if power <= cfg.stop_power:
                self.phase = STOPPING
                self.stop_since = now
        elif self.phase == STOPPING:
            if power > cfg.stop_power:
                self.phase = RUNNING
                self.stop_since = None
                for key, seconds in self.pending_hist.items():
                    self.hist[key] = self.hist.get(key, 0.0) + seconds
                self.pending_hist = {}
                self.peak_power = max(self.peak_power, power)

        events.extend(self.tick(now))
        return events

    def tick(self, now: datetime) -> list[tuple[str, dict]]:
        """Advance timers. Call on power updates and periodically."""
        self._integrate(now)
        events: list[tuple[str, dict]] = []
        cfg = self.config
        if self.phase == STARTING and self.started is not None:
            if (now - self.started).total_seconds() >= cfg.start_delay:
                self.phase = RUNNING
                events.append((EVENT_STARTED, self.snapshot(now)))
                # Power may already be low again by the time the delay ran out
                if self.last_power is not None and self.last_power <= cfg.stop_power:
                    self.phase = STOPPING
                    self.stop_since = now
        if self.phase == STOPPING and self.stop_since is not None:
            if (now - self.stop_since).total_seconds() >= cfg.stop_delay:
                events.append(self._finish())
        return events

    def next_deadline(self) -> datetime | None:
        """When tick() next needs to run for a state change, if any."""
        from datetime import timedelta

        if self.phase == STARTING and self.started:
            return self.started + timedelta(seconds=self.config.start_delay)
        if self.phase == STOPPING and self.stop_since:
            return self.stop_since + timedelta(seconds=self.config.stop_delay)
        return None

    # ------------------------------------------------------------------ views

    @property
    def is_running(self) -> bool:
        """True once a session is confirmed (past the start delay)."""
        return self.phase in (RUNNING, STOPPING)

    def snapshot(self, now: datetime) -> dict[str, Any]:
        """Current open session as a dict."""
        end = self.stop_since if self.phase == STOPPING else now
        duration = (end - self.started).total_seconds() if self.started and end else 0
        return {
            "id": self.session_id,
            "start": _iso(self.started),
            "end": None,
            "duration_s": round(max(duration, 0)),
            "energy_kwh": round(self.energy, 4),
            "cost": round(self.cost, 4),
            "peak_power_w": round(self.peak_power, 1),
            "phase": self.phase,
            # Like the duration, zones stop at the start of a pause in progress
            "zones": compute_zones(self.hist, self.peak_power),
        }

    # ------------------------------------------------------------- persistence

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "last_energy": self.last_energy,
            "last_price": self.last_price,
            "session_id": self.session_id,
            "started": _iso(self.started),
            "stop_since": _iso(self.stop_since),
            "energy": self.energy,
            "cost": self.cost,
            "peak_power": self.peak_power,
            "hist": {str(k): round(v, 1) for k, v in self.hist.items()},
            "pending_hist": {str(k): round(v, 1) for k, v in self.pending_hist.items()},
        }

    def restore(self, data: dict[str, Any] | None) -> None:
        if not data:
            return
        self.phase = data.get("phase", IDLE)
        self.last_energy = data.get("last_energy")
        self.last_price = data.get("last_price")
        self.session_id = data.get("session_id")
        self.started = _dt(data.get("started"))
        self.stop_since = _dt(data.get("stop_since"))
        self.energy = float(data.get("energy") or 0.0)
        self.cost = float(data.get("cost") or 0.0)
        self.peak_power = float(data.get("peak_power") or 0.0)
        self.hist = {int(k): float(v) for k, v in (data.get("hist") or {}).items()}
        self.pending_hist = {
            int(k): float(v) for k, v in (data.get("pending_hist") or {}).items()
        }
        if self.phase != IDLE and self.started is None:
            self._close()
        if self.phase == STARTING:
            # A start that was not confirmed before a restart is not worth keeping
            self._close()

    # --------------------------------------------------------------- internals

    def _open(self, now: datetime) -> None:
        self.session_id = uuid.uuid4().hex[:12]
        self.started = now
        self.stop_since = None
        self.energy = 0.0
        self.cost = 0.0
        self.peak_power = 0.0
        self.hist = {}
        self.pending_hist = {}

    def _close(self) -> None:
        self.phase = IDLE
        self.session_id = None
        self.started = None
        self.stop_since = None
        self.energy = 0.0
        self.cost = 0.0
        self.peak_power = 0.0
        self.hist = {}
        self.pending_hist = {}

    def _add_energy(self, kwh: float) -> None:
        self.energy += kwh
        if self.last_price is not None:
            self.cost += kwh * self.last_price

    def _integrate(self, now: datetime) -> None:
        """Account the time since the last reading at the last known power."""
        if self.last_power is None or self.last_power_time is None:
            self.last_power_time = now
            return
        seconds = (now - self.last_power_time).total_seconds()
        if seconds > 0 and self.phase != IDLE:
            if not self.config.use_energy_counter:
                self._add_energy(self.last_power * seconds / 3_600_000)
            target = self.pending_hist if self.phase == STOPPING else self.hist
            key = int(round(self.last_power / BIN_W)) * BIN_W
            target[key] = target.get(key, 0.0) + seconds
        self.last_power_time = now

    def _finish(self) -> tuple[str, dict]:
        end = self.stop_since
        record = {
            "id": self.session_id,
            "start": _iso(self.started),
            "end": _iso(end),
            "duration_s": round((end - self.started).total_seconds()),
            "energy_kwh": round(self.energy, 4),
            "cost": round(self.cost, 4),
            "peak_power_w": round(self.peak_power, 1),
            # The trailing pause (stop delay) is not part of the session
            "zones": compute_zones(self.hist, self.peak_power),
        }
        record["avg_price"] = (
            round(self.cost / self.energy, 4) if self.energy > 0 else None
        )
        too_short = record["duration_s"] < self.config.min_duration
        too_small = record["energy_kwh"] < self.config.min_energy
        self._close()
        if too_short or too_small:
            return (EVENT_DISCARDED, record)
        return (EVENT_ENDED, record)
