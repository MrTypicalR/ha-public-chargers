"""The "notify when free" alerts of the chargers you follow.

An alert is switched on per charger (the switch, the bell in the card or the set_alert action). When that
charger has a free point, a push message goes to the phones chosen in the options and the event
public_chargers_charger_free is fired, for your own automations. Then the alert switches itself off,
unless the option to keep it on is set: then the next message comes after the charger was full again.

With a car battery chosen in the options, the message waits until the battery is below the chosen level, and no
message comes while the car is plugged in. The alert stays on meanwhile.
"""

from __future__ import annotations

from collections.abc import Iterable
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import CONF_KEEP_ALERT, CONF_MAPS_APP, CONF_NOTIFY_DEVICES, CONF_NOTIFY_PATH, DEFAULT_MAPS_APP, DOMAIN
from .coordinator import ChargersCoordinator, Followed
from .models import free_message, free_points, maps_url, round_distance, total_points

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
EVENT_CHARGER_FREE = f"{DOMAIN}_charger_free"


def storage_key(entry_id: str) -> str:
    """The file name of the store of one place."""
    return f"{DOMAIN}.{entry_id}"


def alert_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """The store of one place. One per place, so a reload right after a change reads what is not on disk yet."""
    stores: dict[str, Store[dict[str, Any]]] = hass.data.setdefault(f"{DOMAIN}_stores", {})
    if entry_id not in stores:
        stores[entry_id] = Store(hass, STORAGE_VERSION, storage_key(entry_id))
    return stores[entry_id]


def notify_services(hass: HomeAssistant, device_ids: Iterable[str]) -> list[str]:
    """The notify services (mobile_app_...) of the chosen phones."""
    registry = dr.async_get(hass)
    services: list[str] = []
    for device_id in device_ids:
        device = registry.async_get(device_id)
        if device is None:
            continue
        # Since Home Assistant 2026.12 a device has one config entry; older versions only know the set.
        entry_ids = [device.config_entry_id] if getattr(device, "config_entry_id", None) else device.config_entries
        for entry_id in entry_ids:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.domain != "mobile_app":
                continue
            service = f"mobile_app_{slugify(str(entry.data.get('device_name') or device.name or ''))}"
            if not hass.services.has_service("notify", service):
                _LOGGER.warning("The phone %s has no notify service %s", device.name, service)
            elif service not in services:
                services.append(service)
    return services


class Alerts:
    """Which chargers have their alert on, and the messages when one of them gets a free point."""

    def __init__(self, hass: HomeAssistant, coordinator: ChargersCoordinator) -> None:
        """Read the options."""
        self.hass = hass
        self.coordinator = coordinator
        options = coordinator.config_entry.options
        self.device_ids: list[str] = list(options.get(CONF_NOTIFY_DEVICES) or [])
        self.open_path = str(options.get(CONF_NOTIFY_PATH) or "").strip()
        self.keep = bool(options.get(CONF_KEEP_ALERT, False))
        self.maps_app = str(options.get(CONF_MAPS_APP) or DEFAULT_MAPS_APP)
        self._store = alert_store(hass, coordinator.config_entry.entry_id)
        self.armed: set[str] = set()
        # Chargers that had their message while the alert stays on; cleared when the charger is full again.
        self.notified: set[str] = set()
        self._checking = False

    async def async_setup(self) -> list[CALLBACK_TYPE]:
        """Load the alerts that were on, and start watching; returns what stops it."""
        # A copy: the store hands out the data it is about to write.
        stored = dict(await self._store.async_load() or {})
        followed = set(self.coordinator.followed_info)
        self.armed = {str(item) for item in stored.get("armed") or [] if str(item) in followed}
        self.notified = {str(item) for item in stored.get("notified") or [] if str(item) in self.armed}
        stop = [self.coordinator.async_add_listener(self._async_updated)]
        self._check()
        return stop

    def is_on(self, charger_id: str) -> bool:
        """Whether the alert of a charger is on."""
        return charger_id in self.armed

    async def async_set(self, charger_id: str, on: bool) -> None:
        """Switch the alert of a followed charger on or off; a charger that is free now gets its message now."""
        self.notified.discard(charger_id)
        if on:
            self.armed.add(charger_id)
        else:
            self.armed.discard(charger_id)
        self._save()
        self._check()
        self.coordinator.async_update_listeners()

    @callback
    def _async_updated(self) -> None:
        if not self._checking:
            self._check()

    def _save(self) -> None:
        self._store.async_delay_save(lambda: {"armed": sorted(self.armed), "notified": sorted(self.notified)}, 1)

    def _check(self) -> None:
        """Send the messages of chargers that got a free point."""
        coordinator = self.coordinator
        data = coordinator.data
        if data is None or not coordinator.last_update_success:
            return
        changed = False
        allowed = coordinator.car.alerts_allowed()
        for charger_id in sorted(self.armed):
            followed = data.followed.get(charger_id)
            if followed is None or not followed.found:
                continue
            if followed.available <= 0:
                if charger_id in self.notified:
                    self.notified.discard(charger_id)
                    changed = True
                continue
            if charger_id in self.notified or not allowed:
                continue
            if self.keep:
                self.notified.add(charger_id)
            else:
                self.armed.discard(charger_id)
            changed = True
            self._announce(followed)
        if changed:
            self._save()
            self._checking = True
            try:
                coordinator.async_update_listeners()
            finally:
                self._checking = False

    def _announce(self, followed: Followed) -> None:
        entry = self.coordinator.config_entry
        self.hass.bus.async_fire(
            EVENT_CHARGER_FREE,
            {
                "config_entry_id": entry.entry_id,
                "charger_id": followed.id,
                "address": followed.address,
                "operator": followed.operator or None,
                "available": free_points(followed.groups),
                "total": total_points(followed.groups),
                "distance": round_distance(followed.distance),
            },
        )
        if self.device_ids:
            entry.async_create_task(self.hass, self.async_send(self.message(followed)), "public_chargers_free")

    def message(self, followed: Followed) -> dict[str, Any]:
        """The push message of a charger with a free point."""
        message = free_message(
            followed.address, followed.groups, followed.operator, followed.distance, self.coordinator.place
        )
        tag = f"{DOMAIN}_{slugify(followed.id)}"
        return {**message, "data": self.push_data(tag, followed.latitude, followed.longitude)}

    def push_data(self, tag: str, latitude: float | None = None, longitude: float | None = None) -> dict[str, Any]:
        """The data of a push message: its tag, the Navigate button and the page it opens."""
        data: dict[str, Any] = {"tag": tag, "group": DOMAIN}
        if latitude is not None and longitude is not None:
            data["actions"] = [
                {"action": "URI", "title": "Navigate", "uri": maps_url(latitude, longitude, self.maps_app)}
            ]
        if self.open_path:
            data["url"] = self.open_path
            data["clickAction"] = self.open_path
        return data

    async def async_send(self, message: dict[str, Any]) -> None:
        """Send a push message to the chosen phones."""
        for service in notify_services(self.hass, self.device_ids):
            try:
                await self.hass.services.async_call("notify", service, message, blocking=True)
            except HomeAssistantError as err:
                _LOGGER.warning("Could not send the message with notify.%s: %s", service, err)
