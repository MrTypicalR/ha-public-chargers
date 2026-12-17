"""Binary sensor: whether a followed charger has a free point. It also shows the charger on a map card."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChargersConfigEntry, ChargersCoordinator
from .entity import ChargerEntity
from .models import total_points

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ChargersConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a binary sensor per followed charger."""
    coordinator = entry.runtime_data
    async_add_entities(ChargerFreeBinarySensor(coordinator, charger_id) for charger_id in coordinator.followed_info)


class ChargerFreeBinarySensor(ChargerEntity, BinarySensorEntity):
    """On while at least one point is free."""

    _unrecorded_attributes = frozenset({ATTR_LATITUDE, ATTR_LONGITUDE, "total"})

    def __init__(self, coordinator: ChargersCoordinator, charger_id: str) -> None:
        """Free or not, of one charger."""
        super().__init__(coordinator, charger_id, "free")

    @property
    def is_on(self) -> bool | None:
        """Whether a point is free."""
        followed = self.followed
        return followed.available > 0 if followed is not None and followed.found else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The place, so a map card can show it, and the number of points."""
        followed = self.followed
        if followed is None:
            return {}
        return {
            ATTR_LATITUDE: round(followed.latitude, 6),
            ATTR_LONGITUDE: round(followed.longitude, 6),
            "total": total_points(followed.groups),
        }
