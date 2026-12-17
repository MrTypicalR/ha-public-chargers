"""The car of a place, chosen in the options: its battery, its plug and where it is.

- With a battery chosen, the "free" messages of followed chargers only come while the battery is below the chosen
  level, and not while the plug sensor says the car is plugged in.
- With a tracker chosen as well, and a zone as the place, arriving in that zone with a low battery gives a message
  with the nearest free charger (a followed one first) and a Navigate button. The event public_chargers_arrival is
  fired then too, for your own automations.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.const import STATE_HOME, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import (
    ARRIVAL_DELAY,
    ARRIVAL_QUIET,
    CONF_BATTERY_BELOW,
    CONF_CAR_BATTERY,
    CONF_CAR_PLUGGED,
    CONF_CAR_TRACKER,
    DEFAULT_BATTERY_BELOW,
    DOMAIN,
)
from .coordinator import ChargersCoordinator
from .models import PointGroup, arrival_message, free_points, round_distance, total_points

_LOGGER = logging.getLogger(__name__)

EVENT_ARRIVAL = f"{DOMAIN}_arrival"


def battery_level(state: State | None) -> float | None:
    """The battery in percent; None when it is not known."""
    if state is None:
        return None
    try:
        level = float(state.state)
    except (TypeError, ValueError):
        return None
    return level if 0 <= level <= 100 else None


class CarWatch:
    """The battery rule for the messages, and the message when the car arrives with a low battery."""

    def __init__(self, hass: HomeAssistant, coordinator: ChargersCoordinator) -> None:
        """Read the options."""
        self.hass = hass
        self.coordinator = coordinator
        options = coordinator.config_entry.options
        self.battery_entity = str(options.get(CONF_CAR_BATTERY) or "") or None
        self.plugged_entity = str(options.get(CONF_CAR_PLUGGED) or "") or None
        self.tracker = str(options.get(CONF_CAR_TRACKER) or "") or None
        try:
            self.below = float(options.get(CONF_BATTERY_BELOW, DEFAULT_BATTERY_BELOW))
        except (TypeError, ValueError):
            self.below = float(DEFAULT_BATTERY_BELOW)
        self._inside: bool | None = None
        self._arrived_at: datetime | None = None
        self._later: CALLBACK_TYPE | None = None

    @property
    def rule(self) -> int | None:
        """The battery level below which messages come; None without a battery."""
        return round(self.below) if self.battery_entity else None

    def battery(self) -> float | None:
        """The battery of the car now."""
        return battery_level(self.hass.states.get(self.battery_entity)) if self.battery_entity else None

    def plugged(self) -> bool:
        """Whether the car is plugged in now."""
        if not self.plugged_entity:
            return False
        state = self.hass.states.get(self.plugged_entity)
        return state is not None and state.state == STATE_ON

    def alerts_allowed(self) -> bool:
        """Whether a "free" message may go now. An unknown battery does not hold a message back."""
        if self.plugged():
            return False
        level = self.battery()
        return level is None or level < self.below

    def setup(self) -> list[CALLBACK_TYPE]:
        """Watch the tracker when there is one, a battery and a zone as the place; returns what stops it."""
        location = self.coordinator.location
        if not self.tracker or not self.battery_entity or not location.startswith("zone."):
            return []
        self._inside = self._is_inside(self.hass.states.get(self.tracker))
        return [async_track_state_change_event(self.hass, [self.tracker], self._changed), self._cancel]

    def _is_inside(self, state: State | None) -> bool | None:
        """Whether the tracker is in the zone of the place; None when that is not known."""
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        location = self.coordinator.location
        if location == "zone.home":
            return state.state == STATE_HOME
        zone = self.hass.states.get(location)
        return zone is not None and state.state == zone.name

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        inside = self._is_inside(event.data["new_state"])
        if inside is None:
            return
        was, self._inside = self._inside, inside
        if not inside or was is not False:
            return
        now = dt_util.utcnow()
        if self._arrived_at is not None and now - self._arrived_at < timedelta(minutes=ARRIVAL_QUIET):
            return
        self._arrived_at = now
        self._cancel()
        self._later = async_call_later(self.hass, ARRIVAL_DELAY, self._async_arrived)

    @callback
    def _cancel(self) -> None:
        if self._later is not None:
            self._later()
            self._later = None

    async def _async_arrived(self, _now: datetime) -> None:
        """The car arrived a moment ago: with a low battery, say where to charge."""
        self._later = None
        level = self.battery()
        if level is None or level >= self.below or self.plugged():
            return
        coordinator = self.coordinator
        coordinator.request_nearby()
        await coordinator.async_refresh()
        data = coordinator.data
        if data is None or not coordinator.last_update_success:
            return
        pick = self.pick()
        event: dict[str, Any] = {
            "config_entry_id": coordinator.config_entry.entry_id,
            "battery": level,
            "charger_id": None,
        }
        if pick is None:
            message = arrival_message(level, coordinator.place, coordinator.radius)
            data_push = coordinator.alerts.push_data(f"{DOMAIN}_arrival")
        else:
            charger_id, address, latitude, longitude, groups, distance = pick
            message = arrival_message(level, coordinator.place, coordinator.radius, address, groups, distance)
            data_push = coordinator.alerts.push_data(f"{DOMAIN}_arrival", latitude, longitude)
            event.update(
                charger_id=charger_id,
                address=address,
                available=free_points(groups),
                total=total_points(groups),
                distance=round_distance(distance),
            )
        self.hass.bus.async_fire(EVENT_ARRIVAL, event)
        if coordinator.alerts.device_ids:
            await coordinator.alerts.async_send({**message, "data": data_push})

    def pick(self) -> tuple[str, str, float, float, tuple[PointGroup, ...], float | None] | None:
        """The charger to go to: the nearest followed one with a free point, else the nearest free one nearby."""
        data = self.coordinator.data
        if data is None:
            return None
        followed = sorted(
            (
                item
                for item in data.followed.values()
                if item.found and item.available > 0 and item.distance is not None
                and item.distance <= self.coordinator.radius
            ),
            key=lambda item: item.distance or 0,
        )
        if followed:
            item = followed[0]
            return item.id, item.address, item.latitude, item.longitude, item.groups, item.distance
        for near in data.nearby:
            if free_points(near.groups) > 0:
                charger = near.charger
                return charger.id, charger.address, charger.latitude, charger.longitude, near.groups, near.distance
        return None
