"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .coordinator import ApplianceSessions


class ApplianceEntity(Entity):
    """Entity bound to one appliance."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: ApplianceSessions, key: str) -> None:
        self.runtime = runtime
        self._attr_translation_key = key
        self._attr_unique_id = f"{runtime.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.entry.entry_id)},
            name=runtime.name,
            manufacturer="Appliance Sessions",
            model=runtime.appliance_type.replace("_", " ").capitalize().replace("3d ", "3D "),
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))
