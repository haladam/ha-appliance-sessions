"""Running binary sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ApplianceConfigEntry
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

    @property
    def is_on(self) -> bool:
        return self.runtime.tracker.is_running

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tracker = self.runtime.tracker
        return {
            "phase": tracker.phase,
            "started": tracker.started.isoformat() if tracker.is_running and tracker.started else None,
        }
