"""Fetches the chargers around the place of an entry, and the chargers you follow."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import DotNlClient, DotNlError
from .const import (
    CONF_CHARGERS,
    CONF_CONNECTORS,
    CONF_LOCATION,
    CONF_MIN_POWER,
    CONF_NEARBY_INTERVAL,
    CONF_RADIUS,
    CONF_WATCH_INTERVAL,
    DEFAULT_LOCATION,
    DEFAULT_NEARBY_INTERVAL,
    DEFAULT_RADIUS,
    DEFAULT_WATCH_INTERVAL,
    DOMAIN,
)
from .models import DEFAULT_CONNECTORS, Charger, PointGroup, Usual, distance_m, free_points

if TYPE_CHECKING:
    from .car import CarWatch
    from .notifier import Alerts

_LOGGER = logging.getLogger(__name__)

# A failed fetch keeps the last data this many times in a row before the entities become unavailable.
TOLERATED_FAILURES = 2
# What is learned about when chargers are free is written to disk at most this often (seconds), to spare the disk.
USUAL_SAVE_DELAY = 1800

type ChargersConfigEntry = ConfigEntry[ChargersCoordinator]


@dataclass(frozen=True)
class Nearby:
    """A charger within the radius, with the points that match the options."""

    charger: Charger
    groups: tuple[PointGroup, ...]
    distance: float


@dataclass(frozen=True)
class Followed:
    """A charger you follow; charger is None when it is not in the data right now."""

    id: str
    address: str
    operator: str
    latitude: float
    longitude: float
    charger: Charger | None = None
    groups: tuple[PointGroup, ...] = ()
    distance: float | None = None

    @property
    def found(self) -> bool:
        """Whether the charger is in the data."""
        return self.charger is not None

    @property
    def available(self) -> int:
        """How many points are free."""
        return free_points(self.groups)


@dataclass
class ChargersData:
    """What the entities and the card show."""

    nearby: list[Nearby] = field(default_factory=list)
    followed: dict[str, Followed] = field(default_factory=dict)
    nearby_updated: datetime | None = None
    updated: datetime | None = None


def usual_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """The store of what is learned about a place. One per place, so a reload reads what is not on disk yet."""
    stores: dict[str, Store[dict[str, Any]]] = hass.data.setdefault(f"{DOMAIN}_usual_stores", {})
    if entry_id not in stores:
        stores[entry_id] = Store(hass, 1, f"{DOMAIN}.{entry_id}.usual")
    return stores[entry_id]


def followed_options(entry: ConfigEntry) -> dict[str, dict[str, Any]]:
    """The chargers you follow, as kept in the options: id with address, operator and place."""
    raw = entry.options.get(CONF_CHARGERS)
    if not isinstance(raw, dict):
        return {}
    followed: dict[str, dict[str, Any]] = {}
    for charger_id, info in raw.items():
        if not isinstance(info, dict):
            continue
        try:
            latitude, longitude = float(info["latitude"]), float(info["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        followed[str(charger_id)] = {
            "address": str(info.get("address") or charger_id),
            "operator": str(info.get("operator") or ""),
            "latitude": latitude,
            "longitude": longitude,
        }
    return followed


def follow_info(charger: Charger) -> dict[str, Any]:
    """What the options keep of a charger you follow."""
    return {
        "address": charger.address,
        "operator": charger.operator,
        "latitude": round(charger.latitude, 6),
        "longitude": round(charger.longitude, 6),
    }


class ChargersCoordinator(DataUpdateCoordinator[ChargersData]):
    """Every minute the chargers you follow; every few minutes the chargers nearby."""

    config_entry: ChargersConfigEntry
    alerts: Alerts
    car: CarWatch

    def __init__(self, hass: HomeAssistant, entry: ChargersConfigEntry, client: DotNlClient) -> None:
        """Read the settings and options."""
        options = entry.options
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(minutes=int(options.get(CONF_WATCH_INTERVAL, DEFAULT_WATCH_INTERVAL))),
        )
        self.client = client
        self.location: str = str(entry.data.get(CONF_LOCATION) or DEFAULT_LOCATION)
        self.radius = float(options.get(CONF_RADIUS, entry.data.get(CONF_RADIUS, DEFAULT_RADIUS)))
        connectors = options.get(CONF_CONNECTORS)
        self.connectors: tuple[str, ...] = (
            tuple(str(item) for item in connectors) if isinstance(connectors, list) else DEFAULT_CONNECTORS
        )
        self.min_kw = float(options.get(CONF_MIN_POWER) or 0)
        self.nearby_interval = timedelta(minutes=int(options.get(CONF_NEARBY_INTERVAL, DEFAULT_NEARBY_INTERVAL)))
        self.followed_info = followed_options(entry)
        # The device registry ID of the place, set when the entry is set up.
        self.place_device_id: str | None = None
        self._nearby: list[Nearby] = []
        self._nearby_at: datetime | None = None
        self._nearby_center: tuple[float, float] | None = None
        self._refresh_nearby = False
        self._failures = 0
        self.usual = Usual()
        self._usual_store = usual_store(hass, entry.entry_id)
        self._usual_save_at: datetime | None = None

    async def async_load_usual(self) -> None:
        """Read what was learned about when the chargers are free."""
        self.usual = Usual(await self._usual_store.async_load())

    @property
    def place(self) -> str:
        """The name of the place, for the messages."""
        return self.config_entry.title

    def center(self) -> tuple[float, float]:
        """Where to look: the zone, person or tracker of the entry, or else home."""
        state = self.hass.states.get(self.location)
        if state is not None:
            latitude, longitude = state.attributes.get("latitude"), state.attributes.get("longitude")
            if isinstance(latitude, (int, float)) and isinstance(longitude, (int, float)):
                return float(latitude), float(longitude)
        return float(self.hass.config.latitude), float(self.hass.config.longitude)

    def request_nearby(self) -> None:
        """Fetch the chargers nearby at the next update, not only when they are due."""
        self._refresh_nearby = True

    def _nearby_due(self, now: datetime, center: tuple[float, float]) -> bool:
        if self._refresh_nearby or self._nearby_at is None or self._nearby_center is None:
            return True
        if now - self._nearby_at >= self.nearby_interval - timedelta(seconds=5):
            return True
        # Moved a quarter of the radius (a person or phone as the place): look around again.
        return distance_m(*self._nearby_center, *center) > self.radius / 4

    async def _async_update_data(self) -> ChargersData:
        try:
            data = await self._async_fetch()
        except DotNlError as err:
            self._failures += 1
            if self.data is not None and self._failures <= TOLERATED_FAILURES:
                _LOGGER.debug("Keeping the last data of %s for now: %s", self.place, err)
                return self.data
            raise UpdateFailed(str(err)) from err
        self._failures = 0
        return data

    async def _async_fetch(self) -> ChargersData:
        now = dt_util.utcnow()
        center = self.center()
        seen: dict[str, Charger] = {}
        fresh = False
        if self._nearby_due(now, center):
            fresh = True
            seen = await self.client.async_around(center[0], center[1], self.radius)
            nearby: list[Nearby] = []
            for charger in seen.values():
                distance = distance_m(center[0], center[1], charger.latitude, charger.longitude)
                groups = charger.matching(self.connectors, self.min_kw)
                if distance <= self.radius and groups:
                    nearby.append(Nearby(charger, groups, distance))
            nearby.sort(key=lambda item: (item.distance, item.charger.address))
            self._nearby = nearby
            self._nearby_at = now
            self._nearby_center = center
            self._refresh_nearby = False

        followed: dict[str, Followed] = {}
        for charger_id, info in self.followed_info.items():
            charger = seen.get(charger_id)
            if charger is None:
                charger = await self.client.async_charger(charger_id, info["latitude"], info["longitude"])
            if charger is None:
                followed[charger_id] = Followed(
                    charger_id, info["address"], info["operator"], info["latitude"], info["longitude"]
                )
                continue
            # The newest place, so the next small search finds it right away.
            info["latitude"], info["longitude"] = charger.latitude, charger.longitude
            followed[charger_id] = Followed(
                id=charger_id,
                address=charger.address,
                operator=charger.operator,
                latitude=charger.latitude,
                longitude=charger.longitude,
                charger=charger,
                groups=charger.points_for(self.connectors),
                distance=distance_m(center[0], center[1], charger.latitude, charger.longitude),
            )
        self._learn(now, followed, fresh)
        return ChargersData(nearby=list(self._nearby), followed=followed, nearby_updated=self._nearby_at, updated=now)

    def _learn(self, now: datetime, followed: dict[str, Followed], fresh: bool) -> None:
        """Note which chargers have a free point now: the followed ones every time, the rest when just fetched."""
        moment = dt_util.as_local(now)
        watch = self.update_interval.total_seconds() / 60 if self.update_interval else 1.0
        for item in followed.values():
            if item.charger is not None and not item.charger.is_stale(now):
                self.usual.record(item.id, item.available > 0, moment, watch)
        if fresh:
            step = self.nearby_interval.total_seconds() / 60
            for near in self._nearby:
                if near.charger.id not in followed and not near.charger.is_stale(now):
                    self.usual.record(near.charger.id, free_points(near.groups) > 0, moment, step)
        self.usual.prune(now)
        # Asking again before the write would push the write back, so ask once per delay; the store writes what is
        # learned by then, and writes a pending save when Home Assistant stops.
        if self._usual_save_at is None or now >= self._usual_save_at:
            self._usual_store.async_delay_save(self.usual.as_dict, USUAL_SAVE_DELAY)
            self._usual_save_at = now + timedelta(seconds=USUAL_SAVE_DELAY)

    def find(self, charger_id: str) -> Charger | None:
        """A charger nearby or followed, by id."""
        if self.data is not None:
            if (followed := self.data.followed.get(charger_id)) is not None and followed.charger is not None:
                return followed.charger
            for item in self.data.nearby:
                if item.charger.id == charger_id:
                    return item.charger
        return None
