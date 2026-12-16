# Appliance Sessions

Home Assistant integration that turns an appliance's power and energy sensors into **sessions**: each oven bake, dishwasher run, wash cycle or cooking session gets its energy, cost and duration, and every session is kept in a log.

- One entry per appliance, set up in the UI, with defaults per appliance type
- Copes with thermostat pauses, drying phases and soaks, where power drops to zero for minutes in the middle of a run
- Exact energy from the appliance's energy counter (falls back to integrating power)
- Cost at the price valid when the energy was used, so dynamic tariffs work
- Session log as a calendar, in a dashboard attribute, and through a service
- Events for automations when a session starts and ends

## Installation

HACS → Integrations → ⋮ → Custom repositories → add `https://github.com/haladam/ha-appliance-sessions` (category Integration) → download **Appliance Sessions** → restart Home Assistant.

Manual: copy `custom_components/appliance_sessions` into your `config/custom_components` folder and restart.

## Setup

Settings → Devices & services → Helpers → Create helper → **Appliance Sessions**. Add one entry per appliance.

1. **Name, type and sensors.** The power sensor is required. An energy counter (kWh or Wh, `total_increasing`) is strongly recommended. For price, choose a sensor (ct/kWh, €/kWh and €/MWh are converted automatically) or enter a fixed price.
2. **Detection.** Prefilled for the appliance type, adjustable later under *Configure*.

| Setting | Meaning |
|---|---|
| Start above / Start after | Session starts when power stays above the threshold for this long. Energy counts from the first crossing. |
| Stop below / Stop after | Session ends when power stays at or below the threshold for this long. Make it longer than the longest pause. The session end time is when power dropped, so the delay does not add to the duration. |
| Minimum duration / energy | Shorter or smaller sessions are discarded. |

Defaults:

| Type | Start | Stop | Stop after |
|---|---|---|---|
| Oven | > 100 W for 30 s | ≤ 50 W | 15 min |
| Dishwasher | > 20 W for 60 s | ≤ 5 W | 30 min |
| Washing machine | > 10 W for 60 s | ≤ 5 W | 10 min |
| Dryer | > 50 W for 60 s | ≤ 10 W | 5 min |
| Cooktop | > 50 W for 10 s | ≤ 20 W | 10 min |
| 3D printer | > 20 W for 30 s | ≤ 15 W | 3 min |
| Other | > 10 W for 30 s | ≤ 5 W | 5 min |

## Entities (per appliance)

| Entity | |
|---|---|
| `binary_sensor.<name>_running` | On during a session. Attribute `phase`: idle, starting, running, stopping. |
| `sensor.<name>_current_session_energy` / `_cost` / `_duration` | Live values of the running session, 0 when idle. |
| `sensor.<name>_last_session_energy` / `_cost` / `_duration` / `_end` | Last finished session. Energy sensor has all details as attributes. |
| `sensor.<name>_total_session_energy` / `_total_session_cost` | Sums over all sessions, with long-term statistics. |
| `sensor.<name>_sessions` | Number of sessions. Attribute `recent_sessions` holds the last 10 (not written to the recorder). |
| `calendar.<name>_sessions` | The session log. Every session is an event with energy, cost, duration and peak power. |

Up to 1000 sessions per appliance are stored in `.storage/appliance_sessions.<entry_id>`. The log survives restarts; a session running during a restart continues.

## Card

The integration ships its own dashboard card and loads it automatically, no extra resource needed. Add it from the card picker (**Appliance Session**) or in YAML:

```yaml
type: custom:appliance-session-card
entity: binary_sensor.oven_running
# name: Oven              # optional
# show_last_session: true # show the last session while idle (default)
```

It shows a drawing of the appliance type (animated while running), current power, the session's duration, energy, cost and peak power, and the **power zones**: the session's peak power split into four 25 % bands, with the time and share of the session spent in each. Hover a bar for the band's average power and energy.

Tap any part to open Home Assistant's more-info dialog: the appliance drawing or name opens the running sensor, the power value, peak tile and zones open the power sensor (with its history), the duration, energy and cost tiles open the matching current or last session sensor, and the "Last session" heading opens the sessions calendar. Zone 1 includes pauses at 0 W, so the zone times add up to the session duration. Sessions recorded before 0.2.0 have no zone data.

Zone times are measured. Zone energies are estimated from power readings; when the session energy from the energy counter is higher (meters that report power only every few minutes), the card gives the difference to the zones in proportion to their energy, never letting a zone's average exceed its upper power limit, so the zones add up to the session energy.

## Services

`appliance_sessions.get_sessions` returns the log (optionally for one appliance, `limit` newest first):

```yaml
action: appliance_sessions.get_sessions
data:
  limit: 5
response_variable: log
```

`appliance_sessions.clear_history` deletes the log and totals of one appliance, e.g. after tuning thresholds.

## Events

`appliance_sessions_session_started` and `appliance_sessions_session_ended`, with `appliance`, `appliance_type`, `config_entry_id`, `currency`, `start`, `end`, `duration_s`, `energy_kwh`, `cost`, `peak_power_w`, `avg_price`.

```yaml
triggers:
  - trigger: event
    event_type: appliance_sessions_session_ended
    event_data:
      appliance: Oven
actions:
  - action: notify.mobile_app_phone
    data:
      message: >
        Baking done: {{ trigger.event.data.energy_kwh | round(2) }} kWh,
        {{ trigger.event.data.cost | round(2) }} {{ trigger.event.data.currency }},
        {{ (trigger.event.data.duration_s / 60) | round }} min
```

## Dashboard: session list

```yaml
type: markdown
title: Oven sessions
content: >
  | Date | Min | kWh | € |
  |---|--:|--:|--:|
  {% for s in state_attr('sensor.oven_sessions', 'recent_sessions') or [] -%}
  | {{ as_timestamp(s.start) | timestamp_custom('%d.%m. %H:%M') }} | {{ (s.duration_s / 60) | round }} | {{ '%.2f' | format(s.energy_kwh) }} | {{ '%.2f' | format(s.cost) }} |
  {% endfor %}
```
