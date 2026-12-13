"""Appliance Sessions: energy and cost per appliance run, with a session log."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import DOMAIN, SERVICE_GET_SESSIONS
from .coordinator import ApplianceSessions

PLATFORMS = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]

SERVICE_CLEAR_HISTORY = "clear_history"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_LIMIT = "limit"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ApplianceConfigEntry = ConfigEntry[ApplianceSessions]


def _entries(hass: HomeAssistant, entry_id: str | None) -> list[ApplianceConfigEntry]:
    entries = [
        e
        for e in hass.config_entries.async_loaded_entries(DOMAIN)
        if entry_id is None or e.entry_id == entry_id
    ]
    if entry_id is not None and not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_found",
            translation_placeholders={"entry_id": entry_id},
        )
    return entries


CARD_FILE = "appliance-session-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the Lovelace card and load it on every dashboard."""
    integration = await async_get_integration(hass, DOMAIN)
    path = Path(__file__).parent / "frontend" / CARD_FILE
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=False)]
    )
    # Version in the URL so browsers pick up a new card after an update
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services and the card."""
    if hass.http is not None:
        await _async_register_card(hass)

    async def get_sessions(call: ServiceCall) -> ServiceResponse:
        limit = call.data[ATTR_LIMIT]
        result = {}
        for entry in _entries(hass, call.data.get(ATTR_CONFIG_ENTRY_ID)):
            runtime = entry.runtime_data
            result[entry.entry_id] = {
                "appliance": runtime.name,
                "currency": runtime.currency,
                "current": runtime.current_session(),
                "sessions": runtime.recent_sessions(limit),
            }
        return result

    async def clear_history(call: ServiceCall) -> None:
        for entry in _entries(hass, call.data[ATTR_CONFIG_ENTRY_ID]):
            await entry.runtime_data.async_clear_history()

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SESSIONS,
        get_sessions,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
                vol.Optional(ATTR_LIMIT, default=20): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=1000)
                ),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_HISTORY,
        clear_history,
        schema=vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string}),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ApplianceConfigEntry) -> bool:
    """Set up one appliance."""
    runtime = ApplianceSessions(hass, entry)
    await runtime.async_start()
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # The running sensor links to the session sensor; refresh once all exist
    runtime.async_notify()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ApplianceConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ApplianceConfigEntry) -> bool:
    """Unload one appliance (keeps its stored log)."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ApplianceConfigEntry) -> None:
    """Delete the stored log when the appliance is removed."""
    from homeassistant.helpers.storage import Store

    from .const import STORAGE_VERSION

    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
