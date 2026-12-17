"""Actions: follow or stop following a charger, its alert, and fetching the chargers nearby right away."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import CONF_CHARGERS, DOMAIN, MAX_FOLLOWED
from .coordinator import ChargersConfigEntry, follow_info, followed_options

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_CHARGER_ID = "charger_id"
ATTR_ON = "on"

SERVICE_FOLLOW = "follow"
SERVICE_UNFOLLOW = "unfollow"
SERVICE_SET_ALERT = "set_alert"
SERVICE_REFRESH = "refresh"

PLACE_SCHEMA = vol.Schema({vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string})
CHARGER_SCHEMA = PLACE_SCHEMA.extend({vol.Required(ATTR_CHARGER_ID): cv.string})
ALERT_SCHEMA = CHARGER_SCHEMA.extend({vol.Optional(ATTR_ON, default=True): cv.boolean})


def _entry(hass: HomeAssistant, call: ServiceCall) -> ChargersConfigEntry:
    """The place of the call: the one given, or the only one there is."""
    entries = [
        entry for entry in hass.config_entries.async_entries(DOMAIN) if entry.state is ConfigEntryState.LOADED
    ]
    wanted = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if wanted:
        entries = [entry for entry in entries if entry.entry_id == wanted]
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="place_not_found")
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_place")
    if len(entries) > 1:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="several_places")
    return entries[0]


def _save(hass: HomeAssistant, entry: ChargersConfigEntry, chargers: dict) -> None:
    """New followed chargers; the entry reloads with their entities."""
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_CHARGERS: chargers})


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once."""

    async def follow(call: ServiceCall) -> None:
        entry = _entry(hass, call)
        charger_id = call.data[ATTR_CHARGER_ID]
        followed = followed_options(entry)
        if charger_id in followed:
            return
        charger = entry.runtime_data.find(charger_id)
        if charger is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="charger_not_found",
                translation_placeholders={"id": charger_id},
            )
        if len(followed) >= MAX_FOLLOWED:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="too_many",
                translation_placeholders={"max": str(MAX_FOLLOWED)},
            )
        _save(hass, entry, {**followed, charger_id: follow_info(charger)})

    async def unfollow(call: ServiceCall) -> None:
        entry = _entry(hass, call)
        charger_id = call.data[ATTR_CHARGER_ID]
        followed = followed_options(entry)
        if charger_id in followed:
            await entry.runtime_data.alerts.async_set(charger_id, False)
            _save(hass, entry, {key: value for key, value in followed.items() if key != charger_id})

    async def set_alert(call: ServiceCall) -> None:
        entry = _entry(hass, call)
        charger_id = call.data[ATTR_CHARGER_ID]
        if charger_id not in entry.runtime_data.followed_info:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_followed", translation_placeholders={"id": charger_id}
            )
        await entry.runtime_data.alerts.async_set(charger_id, call.data[ATTR_ON])

    async def refresh(call: ServiceCall) -> None:
        entry = _entry(hass, call)
        coordinator = entry.runtime_data
        coordinator.request_nearby()
        await coordinator.async_refresh()

    hass.services.async_register(DOMAIN, SERVICE_FOLLOW, follow, schema=CHARGER_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_UNFOLLOW, unfollow, schema=CHARGER_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SET_ALERT, set_alert, schema=ALERT_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh, schema=PLACE_SCHEMA)
