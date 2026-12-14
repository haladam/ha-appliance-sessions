"""Tests for Appliance Sessions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from freezegun.api import FrozenDateTimeFactory

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.appliance_sessions.const import DOMAIN, PRESETS
from custom_components.appliance_sessions.session import (
    EVENT_DISCARDED,
    EVENT_ENDED,
    EVENT_STARTED,
    SessionTracker,
    TrackerConfig,
)

T0 = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


# --------------------------------------------------------------- tracker only


def _oven_tracker(counter=True) -> SessionTracker:
    p = PRESETS["oven"]
    return SessionTracker(
        TrackerConfig(
            start_power=p["start_power"], start_delay=p["start_delay"],
            stop_power=p["stop_power"], stop_delay=p["stop_delay"],
            min_duration=p["min_duration"], min_energy=p["min_energy"],
            use_energy_counter=counter,
        )
    )


def test_oven_with_thermostat_pauses():
    t = _oven_tracker()
    t.update_price(0.20)
    t.update_energy(T0, 100.0)
    kinds = []
    s = lambda m: T0 + timedelta(minutes=m)
    kinds += [k for k, _ in t.update_power(s(0), 2500)]
    t.update_energy(s(0.4), 100.01)
    kinds += [k for k, _ in t.tick(s(1))]
    assert kinds == [EVENT_STARTED]
    # heat-up then thermostat cycling with 8 min zero gaps
    t.update_energy(s(10), 100.5)
    kinds += [k for k, _ in t.update_power(s(15), 0)]
    kinds += [k for k, _ in t.tick(s(23))]
    kinds += [k for k, _ in t.update_power(s(23), 2400)]
    t.update_energy(s(30), 101.0)
    kinds += [k for k, _ in t.update_power(s(40), 0)]
    assert t.phase == "stopping"
    kinds += [k for k, _ in t.tick(s(54))]
    assert t.phase == "stopping"
    events = t.tick(s(55))
    assert [k for k, _ in events] == [EVENT_ENDED]
    rec = events[0][1]
    assert rec["duration_s"] == 40 * 60
    assert rec["energy_kwh"] == pytest.approx(1.0)
    assert rec["cost"] == pytest.approx(0.20)
    assert rec["peak_power_w"] == 2500
    assert t.phase == "idle"


def test_spike_discarded_and_dynamic_price():
    t = _oven_tracker()
    t.update_energy(T0, 10.0)
    events = t.update_power(T0, 500)
    events += t.update_power(T0 + timedelta(seconds=5), 0)
    assert [k for k, _ in events] == [EVENT_DISCARDED]

    t.update_power(T0 + timedelta(minutes=1), 2000)
    t.update_price(0.10)
    t.update_energy(T0 + timedelta(minutes=10), 10.5)
    t.update_price(0.30)
    t.update_energy(T0 + timedelta(minutes=20), 11.0)
    t.update_power(T0 + timedelta(minutes=20), 0)
    events = t.tick(T0 + timedelta(minutes=40))
    rec = [r for k, r in events if k == EVENT_ENDED][0]
    assert rec["cost"] == pytest.approx(0.05 + 0.15)
    assert rec["avg_price"] == pytest.approx(0.2)


def test_power_integration_without_counter():
    t = _oven_tracker(counter=False)
    t.update_price(0.2)
    t.update_power(T0, 2000)
    for m in range(1, 31):
        t.tick(T0 + timedelta(minutes=m))
    t.update_power(T0 + timedelta(minutes=30), 0)
    events = t.tick(T0 + timedelta(minutes=46))
    rec = [r for k, r in events if k == EVENT_ENDED][0]
    assert rec["energy_kwh"] == pytest.approx(1.0, abs=0.001)


def test_restore_running_session():
    t = _oven_tracker()
    t.update_energy(T0, 5.0)
    t.update_power(T0, 2000)
    t.tick(T0 + timedelta(minutes=1))
    t.update_energy(T0 + timedelta(minutes=5), 5.2)
    data = t.to_dict()
    t2 = _oven_tracker()
    t2.restore(data)
    assert t2.is_running
    t2.update_energy(T0 + timedelta(minutes=30), 6.0)  # energy used while "down"
    t2.update_power(T0 + timedelta(minutes=30), 0)
    rec = [r for k, r in t2.tick(T0 + timedelta(minutes=50)) if k == EVENT_ENDED][0]
    assert rec["energy_kwh"] == pytest.approx(1.0)


# ------------------------------------------------------------- inside HA


async def test_config_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Oven",
            "appliance_type": "oven",
            "power_entity": "sensor.oven_power",
            "energy_entity": "sensor.oven_energy",
            "price_entity": "sensor.price",
        },
    )
    assert result["step_id"] == "detection"
    # bad: stop above start
    bad = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"start_power": 10, "start_delay": {"seconds": 30}, "stop_power": 50,
         "stop_delay": {"minutes": 15}, "min_duration": {"minutes": 5}, "min_energy": 0.05},
    )
    assert bad["errors"] == {"stop_power": "stop_above_start"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"start_power": 100, "start_delay": {"seconds": 30}, "stop_power": 50,
         "stop_delay": {"minutes": 15}, "min_duration": {"minutes": 5}, "min_energy": 0.05},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Oven"
    assert result["data"]["stop_delay"] == 900
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"power_entity": "sensor.oven_power", "fixed_price": 0.25,
         "start_power": 100, "start_delay": {"seconds": 30}, "stop_power": 50,
         "stop_delay": {"minutes": 20}, "min_duration": {"minutes": 5}, "min_energy": 0.05},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["energy_entity"] is None
    assert entry.options["stop_delay"] == 1200


async def test_full_session(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    freezer.move_to(T0)
    hass.config.currency = "EUR"
    w = {"unit_of_measurement": "W", "device_class": "power"}
    kwh = {"unit_of_measurement": "kWh", "device_class": "energy"}
    hass.states.async_set("sensor.oven_power", "0", w)
    hass.states.async_set("sensor.oven_energy", "261.0", kwh)
    hass.states.async_set("sensor.price", "20.0", {"unit_of_measurement": "ct/kWh"})

    entry = MockConfigEntry(
        domain=DOMAIN, title="Oven", unique_id="sensor.oven_power",
        data={"appliance_type": "oven", "power_entity": "sensor.oven_power",
              "energy_entity": "sensor.oven_energy", "price_entity": "sensor.price",
              "fixed_price": None, **PRESETS["oven"]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ended = async_capture_events(hass, "appliance_sessions_session_ended")
    reg = er.async_get(hass)
    ids = {e.translation_key: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}
    assert ids["running"] == "binary_sensor.oven_running"
    assert ids["session_count"] == "sensor.oven_sessions"

    async def step(minutes, power=None, energy=None):
        freezer.move_to(T0 + timedelta(minutes=minutes))
        if energy is not None:
            hass.states.async_set("sensor.oven_energy", str(energy), kwh)
        if power is not None:
            hass.states.async_set("sensor.oven_power", str(power), w)
        async_fire_time_changed(hass, T0 + timedelta(minutes=minutes))
        await hass.async_block_till_done()

    await step(0, power=2500)
    await step(1)
    assert hass.states.get("binary_sensor.oven_running").state == "on"
    await step(10, energy=261.4)
    assert float(hass.states.get("sensor.oven_current_session_energy").state) == pytest.approx(0.4)
    await step(15, power=0)
    await step(22, power=2400, energy=261.6)
    await step(40, power=0, energy=262.2)
    await step(50)
    assert hass.states.get("binary_sensor.oven_running").state == "on"
    await step(56)
    assert hass.states.get("binary_sensor.oven_running").state == "off"
    assert len(ended) == 1
    assert float(hass.states.get("sensor.oven_last_session_energy").state) == pytest.approx(1.2)
    assert float(hass.states.get("sensor.oven_last_session_cost").state) == pytest.approx(0.24)
    assert float(hass.states.get("sensor.oven_last_session_duration").state) == 40
    assert hass.states.get("sensor.oven_sessions").state == "1"
    assert hass.states.get("sensor.oven_last_session_cost").attributes["unit_of_measurement"] == "EUR"

    resp = await hass.services.async_call(
        DOMAIN, "get_sessions", {"limit": 5}, blocking=True, return_response=True
    )
    assert resp[entry.entry_id]["sessions"][0]["energy_kwh"] == pytest.approx(1.2)

    cal = hass.states.get("calendar.oven_sessions")
    assert cal is not None
    assert "1.20 kWh" in cal.attributes["message"]

    # restart keeps the log
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.oven_sessions").state == "1"
    assert float(hass.states.get("sensor.oven_total_session_cost").state) == pytest.approx(0.24)

    await hass.services.async_call(
        DOMAIN, "clear_history", {"config_entry_id": entry.entry_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.oven_sessions").state == "0"


def test_power_zones():
    from custom_components.appliance_sessions.session import compute_zones

    t = _oven_tracker()
    t.update_energy(T0, 1.0)
    s = lambda m: T0 + timedelta(minutes=m)
    t.update_power(s(0), 2000)       # 10 min at 2000 W -> zone 4
    t.update_power(s(10), 1000)      # 10 min at 1000 W -> zone 2
    t.update_power(s(20), 0)         # pause 5 min -> zone 1 (pending)
    t.update_power(s(25), 1600)      # 5 min at 1600 W -> zone 4 (1600 > 1500)
    snap = t.snapshot(s(28))
    assert snap["zones"][3]["seconds"] == 10 * 60  # pending 1600 W part not yet accounted
    t.update_energy(s(30), 2.0)
    t.update_power(s(30), 0)         # final drop
    rec = [r for k, r in t.tick(s(46)) if k == EVENT_ENDED][0]
    z = {x["zone"]: x for x in rec["zones"]}
    assert z[4]["seconds"] == 15 * 60
    assert z[3]["seconds"] == 0
    assert z[2]["seconds"] == 10 * 60
    assert z[1]["seconds"] == 5 * 60  # the mid-session pause, not the trailing stop delay
    assert sum(x["seconds"] for x in rec["zones"]) == rec["duration_s"]
    assert z[4]["from_w"] == 1500 and z[4]["to_w"] == 2000
    assert z[4]["avg_w"] == pytest.approx((2000 * 10 + 1600 * 5) / 15, abs=0.1)
    assert compute_zones({}, 0) == []


async def test_card_served(hass: HomeAssistant, hass_client):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Oven", unique_id="sensor.oven_power",
        data={"appliance_type": "oven", "power_entity": "sensor.oven_power",
              "energy_entity": None, "price_entity": None, "fixed_price": 0.2, **PRESETS["oven"]},
    )
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.oven_power", "0", {"unit_of_measurement": "W"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_client()
    resp = await client.get("/appliance_sessions/appliance-session-card.js")
    assert resp.status == 200
    assert resp.headers["Cache-Control"] == "no-cache"
    assert "appliance-session-card" in await resp.text()
    attrs = hass.states.get("binary_sensor.oven_running").attributes
    assert attrs["session_entity"] == "sensor.oven_current_session_duration"
    assert attrs["power_entity"] == "sensor.oven_power"
