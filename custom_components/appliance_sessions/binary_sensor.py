"""Running binary sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ApplianceConfigEntry
from .const import DOMAIN
from .entity import ApplianceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ApplianceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([RunningSensor(entry.runtime_data, "running")])


class RunningSensor(ApplianceEntity, BinarySensorEntity):
    """On while a session is confirmed and not yet finished."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    # Full session data for the Appliance Session card; kept out of the recorder
    _unrecorded_attributes = frozenset(
        {"appliance_type", "power_entity", "session_entity", "currency", "last_session"}
    )

    @property
    def is_on(self) -> bool:
        return self.runtime.tracker.is_running

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tracker = self.runtime.tracker
        runtime = self.runtime
        return {
            "appliance_type": runtime.appliance_type,
            "phase": tracker.phase,
            "started": tracker.started.isoformat() if tracker.is_running and tracker.started else None,
            # Live values come from these entities, so this entity only
            # changes when a session starts or ends
            "power_entity": runtime.power_entity,
            "session_entity": er.async_get(self.hass).async_get_entity_id(
                "sensor", DOMAIN, f"{runtime.entry.entry_id}_current_session_duration"
            ),
            "currency": runtime.currency,
            "last_session": runtime.last_session,
        }
