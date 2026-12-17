"""Sensors: free chargers nearby, the nearest free charger, and the free points of each charger you follow."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import MAX_LISTED
from .coordinator import ChargersConfigEntry, ChargersCoordinator, Followed
from .entity import ChargerEntity, PlaceEntity
from .models import charger_info, free_points

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ChargersConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of a place and of its followed chargers."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [FreeNearbySensor(coordinator), NearestFreeSensor(coordinator)]
    entities.extend(FreePointsSensor(coordinator, charger_id) for charger_id in coordinator.followed_info)
    async_add_entities(entities)


def with_usual(coordinator: ChargersCoordinator, info: dict[str, Any]) -> dict[str, Any]:
    """Add when the charger is usually free, once something was learned about it."""
    if (usual := coordinator.usual.profile(info["id"])) is not None:
        info["usual"] = usual
    return info


def followed_attributes(coordinator: ChargersCoordinator, followed: Followed) -> dict[str, Any]:
    """A followed charger for the card: also when it is not in the data right now."""
    if followed.charger is not None:
        info = charger_info(followed.charger, followed.groups, followed.distance, dt_util.utcnow())
    else:
        info = {
            "id": followed.id,
            "address": followed.address,
            "operator": followed.operator or None,
            "latitude": round(followed.latitude, 6),
            "longitude": round(followed.longitude, 6),
        }
    return with_usual(coordinator, {**info, "found": followed.found, "alert": coordinator.alerts.is_on(followed.id)})


class FreeNearbySensor(PlaceEntity, SensorEntity):
    """How many chargers within the radius have a free point; the list is in the attributes."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"chargers", "followed", "updated", "nearby_updated"})

    def __init__(self, coordinator: ChargersCoordinator) -> None:
        """The first sensor of a place; the card reads its attributes."""
        super().__init__(coordinator, "free_nearby")

    @property
    def native_value(self) -> int | None:
        """Chargers with at least one free point."""
        data = self.coordinator.data
        if data is None:
            return None
        return sum(1 for item in data.nearby if free_points(item.groups) > 0)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The chargers nearby (the closest first) and those you follow."""
        coordinator = self.coordinator
        data = coordinator.data
        if data is None:
            return {}
        now = dt_util.utcnow()
        followed_ids = set(coordinator.followed_info)
        chargers = []
        for item in data.nearby[:MAX_LISTED]:
            info = charger_info(item.charger, item.groups, item.distance, now)
            info.pop("points", None)
            info["followed"] = item.charger.id in followed_ids
            chargers.append(with_usual(coordinator, info))
        return {
            "config_entry_id": coordinator.config_entry.entry_id,
            "place": coordinator.place,
            # The zone, person or tracker in the middle; the card's map puts it there.
            "location": coordinator.location,
            "radius": int(coordinator.radius),
            # With a car battery chosen: messages only come while the battery is below this.
            "battery_below": coordinator.car.rule,
            "chargers_nearby": len(data.nearby),
            "free_points": sum(free_points(item.groups) for item in data.nearby),
            "chargers": chargers,
            "followed": [followed_attributes(coordinator, item) for item in data.followed.values()],
            "nearby_updated": data.nearby_updated.isoformat() if data.nearby_updated else None,
            "updated": data.updated.isoformat() if data.updated else None,
        }


class NearestFreeSensor(PlaceEntity, SensorEntity):
    """The address of the nearest charger with a free point."""

    def __init__(self, coordinator: ChargersCoordinator) -> None:
        """The nearest free charger of a place."""
        super().__init__(coordinator, "nearest_free")

    def _nearest(self) -> Any:
        data = self.coordinator.data
        if data is None:
            return None
        return next((item for item in data.nearby if free_points(item.groups) > 0), None)

    @property
    def native_value(self) -> str | None:
        """The address; unknown when nothing nearby is free."""
        nearest = self._nearest()
        return nearest.charger.address if nearest is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Distance, free points and the operator."""
        nearest = self._nearest()
        if nearest is None:
            return {}
        info = charger_info(nearest.charger, nearest.groups, nearest.distance, dt_util.utcnow())
        info.pop("points", None)
        return info


class FreePointsSensor(ChargerEntity, SensorEntity):
    """How many points of a followed charger are free."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"points", "updated", "latitude", "longitude", "distance", "stale"})

    def __init__(self, coordinator: ChargersCoordinator, charger_id: str) -> None:
        """The free points of one charger."""
        super().__init__(coordinator, charger_id, "free_points")

    @property
    def native_value(self) -> int | None:
        """Free points with the chosen plugs."""
        followed = self.followed
        return followed.available if followed is not None and followed.found else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Total points, the plugs, the operator, the distance and when it last changed."""
        followed = self.followed
        if followed is None or followed.charger is None:
            return {}
        info = charger_info(followed.charger, followed.groups, followed.distance, dt_util.utcnow())
        for key in ("id", "available"):
            info.pop(key, None)
        return {**info, "charger_id": followed.id}
