"""Config flow for Public Chargers: a place to look around, and the options."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .api import DotNlClient, DotNlError
from .const import (
    CONF_BATTERY_BELOW,
    CONF_CAR,
    CONF_CAR_BATTERY,
    CONF_CAR_PLUGGED,
    CONF_CAR_TRACKER,
    CONF_CHARGERS,
    CONF_CONNECTORS,
    CONF_KEEP_ALERT,
    CONF_LOCATION,
    CONF_MAPS_APP,
    CONF_MIN_POWER,
    CONF_NEARBY_INTERVAL,
    CONF_NOTIFY_DEVICES,
    CONF_NOTIFY_PATH,
    CONF_RADIUS,
    CONF_WATCH_INTERVAL,
    DEFAULT_BATTERY_BELOW,
    DEFAULT_LOCATION,
    DEFAULT_MAPS_APP,
    DEFAULT_NEARBY_INTERVAL,
    DEFAULT_RADIUS,
    DEFAULT_WATCH_INTERVAL,
    DOMAIN,
    MAPS_APPS,
    MAX_FOLLOWED,
    MAX_LISTED,
    MAX_MIN_POWER,
    MAX_NEARBY_INTERVAL,
    MAX_RADIUS,
    MAX_WATCH_INTERVAL,
    MIN_NEARBY_INTERVAL,
    MIN_RADIUS,
    MIN_WATCH_INTERVAL,
)
from .coordinator import ChargersCoordinator, follow_info, followed_options
from .models import CONNECTOR_NAMES, DEFAULT_CONNECTORS, option_label

_LOGGER = logging.getLogger(__name__)

LOCATION_DOMAINS = ["zone", "person", "device_tracker"]


def user_agent(version: str = "") -> str:
    """Who asks DOT-NL: only the name of this integration, nothing about you."""
    suffix = f"/{version}" if version else ""
    return f"HomeAssistant-PublicChargers{suffix}"


def radius_selector() -> NumberSelector:
    """The radius in meters."""
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_RADIUS, max=MAX_RADIUS, step=50, mode=NumberSelectorMode.BOX, unit_of_measurement="m"
        )
    )


def car_section(options: dict[str, Any]) -> section:
    """The car: its battery, plug and tracker, folded away. The suggested values are set here, inside the section."""

    def suggested(key: str, default: Any = None) -> dict[str, Any]:
        value = options.get(key, default)
        return {"suggested_value": value} if value not in (None, "") else {}

    return section(
        vol.Schema(
            {
                vol.Optional(CONF_CAR_BATTERY, description=suggested(CONF_CAR_BATTERY)): EntitySelector(
                    EntitySelectorConfig(domain="sensor", device_class="battery")
                ),
                vol.Optional(
                    CONF_BATTERY_BELOW, description=suggested(CONF_BATTERY_BELOW, DEFAULT_BATTERY_BELOW)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=5, max=100, step=5, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%"
                    )
                ),
                vol.Optional(CONF_CAR_PLUGGED, description=suggested(CONF_CAR_PLUGGED)): EntitySelector(
                    EntitySelectorConfig(domain="binary_sensor", device_class=["plug", "battery_charging"])
                ),
                vol.Optional(CONF_CAR_TRACKER, description=suggested(CONF_CAR_TRACKER)): EntitySelector(
                    EntitySelectorConfig(domain=["device_tracker", "person"])
                ),
            }
        ),
        {"collapsed": not options.get(CONF_CAR_BATTERY)},
    )


def car_options(user_input: dict[str, Any]) -> dict[str, Any]:
    """The car options from the section of the form, kept flat in the options."""
    car = user_input.get(CONF_CAR) or {}
    try:
        below = int(car.get(CONF_BATTERY_BELOW, DEFAULT_BATTERY_BELOW))
    except (TypeError, ValueError):
        below = DEFAULT_BATTERY_BELOW
    return {
        CONF_CAR_BATTERY: str(car.get(CONF_CAR_BATTERY) or ""),
        CONF_BATTERY_BELOW: below,
        CONF_CAR_PLUGGED: str(car.get(CONF_CAR_PLUGGED) or ""),
        CONF_CAR_TRACKER: str(car.get(CONF_CAR_TRACKER) or ""),
    }


def place_of(hass: HomeAssistant, entity_id: str) -> tuple[float, float] | None:
    """Where a zone, person or tracker is; None when it has no place."""
    state = hass.states.get(entity_id)
    if state is None:
        return None
    latitude, longitude = state.attributes.get("latitude"), state.attributes.get("longitude")
    if isinstance(latitude, (int, float)) and isinstance(longitude, (int, float)):
        return float(latitude), float(longitude)
    return None


class PublicChargersFlowHandler(ConfigFlow, domain=DOMAIN):
    """One entry per place: a zone (home by default), a person or a phone."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the place and the radius."""
        errors: dict[str, str] = {}
        if user_input is not None:
            location = str(user_input[CONF_LOCATION])
            await self.async_set_unique_id(location)
            self._abort_if_unique_id_configured()
            place = place_of(self.hass, location)
            if place is None and location == DEFAULT_LOCATION:
                place = (self.hass.config.latitude, self.hass.config.longitude)
            if place is None:
                errors[CONF_LOCATION] = "no_location"
            else:
                client = DotNlClient(async_get_clientsession(self.hass), user_agent())
                try:
                    await client.async_around(place[0], place[1], 50)
                except DotNlError as err:
                    _LOGGER.warning("DOT-NL could not be reached while adding a place: %s", err)
                    errors["base"] = "cannot_connect"
            if not errors:
                state = self.hass.states.get(location)
                title = str(state.name) if state is not None else location
                return self.async_create_entry(
                    title=title,
                    data={CONF_LOCATION: location},
                    options={CONF_RADIUS: int(user_input[CONF_RADIUS]), CONF_CONNECTORS: list(DEFAULT_CONNECTORS)},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_LOCATION, default=DEFAULT_LOCATION): EntitySelector(
                    EntitySelectorConfig(domain=LOCATION_DOMAINS)
                ),
                vol.Required(CONF_RADIUS, default=DEFAULT_RADIUS): radius_selector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """The options of a place."""
        return PublicChargersOptionsFlow()


class PublicChargersOptionsFlow(OptionsFlow):
    """Radius, plugs and power, the chargers you follow, how often, and the messages."""

    def _coordinator(self) -> ChargersCoordinator | None:
        coordinator = getattr(self.config_entry, "runtime_data", None)
        return coordinator if isinstance(coordinator, ChargersCoordinator) else None

    def _charger_options(self) -> list[SelectOptionDict]:
        """The chargers you follow first, then the chargers nearby, the closest first."""
        followed = followed_options(self.config_entry)
        labels = {
            charger_id: " · ".join(part for part in (info["address"], info["operator"]) if part)
            for charger_id, info in followed.items()
        }
        coordinator = self._coordinator()
        if coordinator is not None and coordinator.data is not None:
            for item in coordinator.data.nearby[:MAX_LISTED]:
                labels[item.charger.id] = option_label(item.charger, item.groups, item.distance)
        return [SelectOptionDict(value=charger_id, label=label) for charger_id, label in labels.items()]

    def _chargers(self, chosen: list[str]) -> dict[str, dict[str, Any]]:
        """The followed chargers to keep in the options."""
        followed = followed_options(self.config_entry)
        coordinator = self._coordinator()
        chargers: dict[str, dict[str, Any]] = {}
        for charger_id in chosen:
            charger = coordinator.find(charger_id) if coordinator is not None else None
            if charger is not None:
                chargers[charger_id] = follow_info(charger)
            elif charger_id in followed:
                chargers[charger_id] = followed[charger_id]
        return chargers

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show and save the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = [str(item) for item in user_input.get(CONF_CHARGERS) or []]
            car = car_options(user_input)
            if len(chosen) > MAX_FOLLOWED:
                errors[CONF_CHARGERS] = "too_many"
            elif car[CONF_CAR_TRACKER] and not car[CONF_CAR_BATTERY]:
                errors["base"] = "tracker_needs_battery"
            else:
                return self.async_create_entry(
                    data={
                        CONF_RADIUS: int(user_input[CONF_RADIUS]),
                        CONF_CONNECTORS: [str(item) for item in user_input.get(CONF_CONNECTORS) or []],
                        CONF_MIN_POWER: float(user_input.get(CONF_MIN_POWER) or 0),
                        CONF_CHARGERS: self._chargers(chosen),
                        CONF_NEARBY_INTERVAL: int(user_input[CONF_NEARBY_INTERVAL]),
                        CONF_WATCH_INTERVAL: int(user_input[CONF_WATCH_INTERVAL]),
                        CONF_KEEP_ALERT: bool(user_input.get(CONF_KEEP_ALERT, False)),
                        CONF_MAPS_APP: str(user_input.get(CONF_MAPS_APP) or DEFAULT_MAPS_APP),
                        CONF_NOTIFY_DEVICES: list(user_input.get(CONF_NOTIFY_DEVICES) or []),
                        CONF_NOTIFY_PATH: str(user_input.get(CONF_NOTIFY_PATH) or "").strip(),
                        **car,
                    }
                )
        options = dict(self.config_entry.options)
        if user_input is not None:
            # Show what was just filled in again, also in the car section.
            options.update(car_options(user_input))
        schema = vol.Schema(
            {
                vol.Required(CONF_RADIUS, default=DEFAULT_RADIUS): radius_selector(),
                vol.Optional(CONF_CONNECTORS, default=list(DEFAULT_CONNECTORS)): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=key, label=name) for key, name in CONNECTOR_NAMES.items()],
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_MIN_POWER, default=0): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=MAX_MIN_POWER, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="kW"
                    )
                ),
                vol.Optional(CONF_CHARGERS, default=[]): SelectSelector(
                    SelectSelectorConfig(options=self._charger_options(), multiple=True, mode=SelectSelectorMode.LIST)
                ),
                vol.Required(CONF_NEARBY_INTERVAL, default=DEFAULT_NEARBY_INTERVAL): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_NEARBY_INTERVAL,
                        max=MAX_NEARBY_INTERVAL,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(CONF_WATCH_INTERVAL, default=DEFAULT_WATCH_INTERVAL): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_WATCH_INTERVAL,
                        max=MAX_WATCH_INTERVAL,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(CONF_KEEP_ALERT, default=False): BooleanSelector(),
                vol.Required(CONF_MAPS_APP, default=DEFAULT_MAPS_APP): SelectSelector(
                    SelectSelectorConfig(
                        options=list(MAPS_APPS), translation_key=CONF_MAPS_APP, mode=SelectSelectorMode.LIST
                    )
                ),
                vol.Optional(CONF_NOTIFY_DEVICES): DeviceSelector(
                    DeviceSelectorConfig(integration="mobile_app", multiple=True)
                ),
                vol.Optional(CONF_NOTIFY_PATH): TextSelector(),
                vol.Optional(CONF_CAR): car_section(options),
            }
        )
        suggested = {**options, CONF_CHARGERS: list(followed_options(self.config_entry))}
        if user_input is not None:
            suggested = {**suggested, **{key: value for key, value in user_input.items() if key != CONF_CAR}}
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
