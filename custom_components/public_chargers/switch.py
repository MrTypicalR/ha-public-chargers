"""Switch: send a message when a followed charger has a free point."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChargersConfigEntry, ChargersCoordinator
from .entity import ChargerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ChargersConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add an alert switch per followed charger."""
    coordinator = entry.runtime_data
    async_add_entities(ChargerAlertSwitch(coordinator, charger_id) for charger_id in coordinator.followed_info)


class ChargerAlertSwitch(ChargerEntity, SwitchEntity):
    """On: a message comes when the charger is free. It switches itself off after that, unless set otherwise."""

    def __init__(self, coordinator: ChargersCoordinator, charger_id: str) -> None:
        """The alert of one charger."""
        super().__init__(coordinator, charger_id, "alert")

    @property
    def available(self) -> bool:
        """Can be switched also while the charger is missing from the data."""
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        """Whether the alert is on."""
        return self.coordinator.alerts.is_on(self.charger_id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Wait for a free point."""
        await self.coordinator.alerts.async_set(self.charger_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop waiting."""
        await self.coordinator.alerts.async_set(self.charger_id, False)
