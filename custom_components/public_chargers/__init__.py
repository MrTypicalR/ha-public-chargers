"""The Public Chargers integration: which public chargers near you are free, from the open data of NDW."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import DotNlClient
from .car import CarWatch
from .config_flow import user_agent
from .const import CARD_FILENAME, CONF_CHARGERS, DOMAIN, FRONTEND_URL_BASE
from .coordinator import ChargersConfigEntry, ChargersCoordinator, followed_options, usual_store
from .entity import charger_identifier, place_fields
from .notifier import Alerts, alert_store
from .services import async_setup_services

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and register the actions."""
    integration = await async_get_integration(hass, DOMAIN)
    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL_BASE, str(Path(__file__).parent / "frontend"), cache_headers=False)]
        )
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{FRONTEND_URL_BASE}/{CARD_FILENAME}?v={integration.version}")
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ChargersConfigEntry) -> bool:
    """Set up a place."""
    integration = await async_get_integration(hass, DOMAIN)
    client = DotNlClient(async_get_clientsession(hass), user_agent(str(integration.version or "")))
    coordinator = ChargersCoordinator(hass, entry, client)
    coordinator.alerts = Alerts(hass, coordinator)
    coordinator.car = CarWatch(hass, coordinator)
    await coordinator.async_load_usual()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # The place's device comes first, so the followed chargers can point to it.
    place = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, **place_fields(coordinator))
    coordinator.place_device_id = place.id
    _remove_old_chargers(hass, entry)
    for stop in [*await coordinator.alerts.async_setup(), *coordinator.car.setup()]:
        entry.async_on_unload(stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    options = dict(entry.options)

    async def _async_entry_updated(hass: HomeAssistant, updated: ChargersConfigEntry) -> None:
        if dict(updated.options) != options:
            await hass.config_entries.async_reload(updated.entry_id)

    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


def _remove_old_chargers(hass: HomeAssistant, entry: ChargersConfigEntry) -> None:
    """Remove the devices of chargers you no longer follow."""
    registry = dr.async_get(hass)
    keep = {charger_identifier(entry.entry_id, charger_id) for charger_id in followed_options(entry)}
    keep.add(entry.entry_id)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if not any(domain == DOMAIN and identifier in keep for domain, identifier in device.identifiers):
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ChargersConfigEntry) -> bool:
    """Unload a place."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove what was kept of the alerts, and what was learned about the chargers."""
    await alert_store(hass, entry.entry_id).async_remove()
    hass.data.get(f"{DOMAIN}_stores", {}).pop(entry.entry_id, None)
    await usual_store(hass, entry.entry_id).async_remove()
    hass.data.get(f"{DOMAIN}_usual_stores", {}).pop(entry.entry_id, None)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ChargersConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Deleting a charger's device stops following it; the device of the place stays."""
    followed = followed_options(entry)
    for domain, identifier in device.identifiers:
        if domain != DOMAIN:
            continue
        if identifier == entry.entry_id:
            return False
        for charger_id in followed:
            if identifier == charger_identifier(entry.entry_id, charger_id):
                hass.config_entries.async_update_entry(
                    entry,
                    options={**entry.options, CONF_CHARGERS: {k: v for k, v in followed.items() if k != charger_id}},
                )
                return True
    return True
