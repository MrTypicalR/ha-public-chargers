"""Base entities: one device for the place, and one per charger you follow."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, SOURCE_URL
from .coordinator import ChargersCoordinator, Followed


def place_fields(coordinator: ChargersCoordinator) -> dict[str, Any]:
    """The fields of the place's device."""
    return {
        "identifiers": {(DOMAIN, coordinator.config_entry.entry_id)},
        "name": coordinator.config_entry.title,
        "manufacturer": "NDW DOT-NL",
        "model": "Public chargers nearby",
        "entry_type": DeviceEntryType.SERVICE,
        "configuration_url": SOURCE_URL,
    }


def place_device(coordinator: ChargersCoordinator) -> DeviceInfo:
    """The device of the place."""
    return DeviceInfo(**place_fields(coordinator))


def _links_by_device_id() -> bool:
    """Whether a device points to its parent by device ID (Home Assistant 2026.8 and later)."""
    fields = getattr(DeviceInfo, "__dataclass_fields__", None)
    if fields is not None:
        return "via_device_id" in fields
    return "via_device_id" in getattr(DeviceInfo, "__annotations__", {})


LINK_BY_DEVICE_ID = _links_by_device_id()


def via_place(coordinator: ChargersCoordinator) -> dict[str, Any]:
    """How a followed charger points to the device of its place."""
    if LINK_BY_DEVICE_ID and coordinator.place_device_id:
        return {"via_device_id": coordinator.place_device_id}
    return {"via_device": (DOMAIN, coordinator.config_entry.entry_id)}


def charger_identifier(entry_id: str, charger_id: str) -> str:
    """The device identifier of a followed charger."""
    return f"{entry_id}_{charger_id}"


class PlaceEntity(CoordinatorEntity[ChargersCoordinator]):
    """An entity of the place, named through the translations."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: ChargersCoordinator, key: str) -> None:
        """Set the unique ID, the name key and the device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = place_device(coordinator)


class ChargerEntity(CoordinatorEntity[ChargersCoordinator]):
    """An entity of a charger you follow; unavailable while the charger is not in the data."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: ChargersCoordinator, charger_id: str, key: str) -> None:
        """Set the unique ID, the name key and the device of the charger."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        info = coordinator.followed_info[charger_id]
        self.charger_id = charger_id
        self._attr_unique_id = f"{entry_id}_{charger_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, charger_identifier(entry_id, charger_id))},
            name=info["address"],
            manufacturer=info["operator"] or None,
            model="Public charger",
            serial_number=charger_id,
            **via_place(coordinator),
        )

    @property
    def followed(self) -> Followed | None:
        """The charger in the latest data."""
        data = self.coordinator.data
        return data.followed.get(self.charger_id) if data is not None else None

    @property
    def available(self) -> bool:
        """Available while the charger is in the data."""
        followed = self.followed
        return super().available and followed is not None and followed.found
