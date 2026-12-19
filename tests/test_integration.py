"""Tests in a real Home Assistant, with pytest-homeassistant-custom-component. They run on Linux (GitHub Actions).

DOT-NL itself is never called: aioclient_mock answers with made-up chargers around the test home.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.public_chargers.api import API_URL
from custom_components.public_chargers.const import DOMAIN

NEAR = "NL-TST-NEAR"
FAR = "NL-TST-FAR"
FAST = "NL-TST-FAST"


def feature(charger_id: str, north_m: float, available: int, total: int = 2, **group: Any) -> dict:
    """A made-up charger this many meters north of the test home."""
    return {
        "type": "Feature",
        "id": charger_id,
        "geometry": {"type": "Point", "coordinates": [HOME_LON, HOME_LAT + north_m / 111_320]},
        "properties": {
            "address": f"{int(north_m)} Teststraat",
            "last_updated": dt_util.utcnow().isoformat(),
            "cpo_id": "TST",
            "operator_name": "Test Energy",
            "availabilities": [
                {
                    "available": available,
                    "connector_format": "SOCKET",
                    "connector_type": "IEC_62196_T2",
                    "power_max": 11000.0,
                    "power_type": "AC3",
                    "total": total,
                    "tariff_ids": [],
                    **group,
                }
            ],
        },
    }


HOME_LAT = 32.87336
HOME_LON = -117.22743


class FakeDotNl:
    """What DOT-NL answers; change the chargers between updates."""

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        self.mock = aioclient_mock
        self.chargers: dict[str, dict] = {}
        self.set(near=0, far=1, fast=2)

    def set(self, near: int, far: int = 1, fast: int = 2) -> None:
        self.chargers = {
            NEAR: feature(NEAR, 120, near),
            FAR: feature(FAR, 5000, far),
            FAST: feature(
                FAST, 400, fast, total=4, connector_type="IEC_62196_T2_COMBO", power_type="DC", power_max=150000.0
            ),
        }
        self.mock.clear_requests()
        self.mock.get(API_URL, json={"type": "FeatureCollection", "features": list(self.chargers.values())})


@pytest.fixture
def dotnl(aioclient_mock: AiohttpClientMocker) -> FakeDotNl:
    return FakeDotNl(aioclient_mock)


async def setup_entry(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    hass.config.latitude, hass.config.longitude = HOME_LAT, HOME_LON
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Home",
        unique_id="zone.home",
        data={"location": "zone.home"},
        options={"radius": 1000, "connectors": ["IEC_62196_T2", "IEC_62196_T2_COMBO"], **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def add_phone(hass: HomeAssistant) -> tuple[str, list]:
    """A phone with the Home Assistant app; gives its device id and the messages sent to it."""
    phone_entry = MockConfigEntry(domain="mobile_app", data={"device_name": "Test phone"})
    phone_entry.add_to_hass(hass)
    phone = dr.async_get(hass).async_get_or_create(
        config_entry_id=phone_entry.entry_id, identifiers={("mobile_app", "phone-1")}, name="Test phone"
    )
    return phone.id, async_mock_service(hass, "notify", "mobile_app_test_phone")


def followed(*charger_ids: str) -> dict:
    """Options for chargers you follow, at their made-up places."""
    north = {NEAR: 120, FAR: 5000, FAST: 400}
    return {
        charger_id: {
            "address": f"Teststraat {north[charger_id]}",
            "operator": "Test Energy",
            "latitude": HOME_LAT + north[charger_id] / 111_320,
            "longitude": HOME_LON,
        }
        for charger_id in charger_ids
    }


def entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found is not None, unique_id
    return found


async def tick(hass: HomeAssistant, minutes: float = 1) -> None:
    """Let the next update run (the update time has up to a second of jitter)."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes, seconds=2))
    await hass.async_block_till_done()


async def test_nearby(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass)
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    # The far charger is outside the radius; the near one is full, the fast one has 2 free.
    assert nearby.state == "1"
    chargers = nearby.attributes["chargers"]
    assert [item["id"] for item in chargers] == [NEAR, FAST]
    assert chargers[0]["address"] == "Teststraat 120"
    assert chargers[0]["distance"] == 120
    assert chargers[1]["plugs"] == ["CCS"] and chargers[1]["dc"] is True
    assert nearby.attributes["free_points"] == 2
    assert nearby.attributes["location"] == "zone.home"
    nearest = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_nearest_free"))
    assert nearest.state == "Teststraat 400"
    assert nearest.attributes["distance"] == 400


async def test_plug_filter(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass, connectors=["IEC_62196_T2"])
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert [item["id"] for item in nearby.attributes["chargers"]] == [NEAR]
    assert nearby.state == "0"
    nearest = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_nearest_free"))
    assert nearest.state == "unknown"


async def test_power_filter(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass, connectors=[], min_power=50)
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert [item["id"] for item in nearby.attributes["chargers"]] == [FAST]


async def test_follow_and_unfollow(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass)
    await hass.services.async_call(DOMAIN, "follow", {"charger_id": NEAR}, blocking=True)
    await hass.async_block_till_done()
    assert NEAR in entry.options["chargers"]
    assert entry.options["chargers"][NEAR]["address"] == "Teststraat 120"
    free = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_{NEAR}_free_points"))
    assert free.state == "0"
    assert free.attributes["total"] == 2
    binary = hass.states.get(entity_id(hass, "binary_sensor", f"{entry.entry_id}_{NEAR}_free"))
    assert binary.state == "off"
    assert binary.attributes["latitude"] == pytest.approx(HOME_LAT + 120 / 111_320, abs=1e-6)
    alert = hass.states.get(entity_id(hass, "switch", f"{entry.entry_id}_{NEAR}_alert"))
    assert alert.state == "off"
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{entry.entry_id}_{NEAR}")})
    assert device is not None and device.name == "Teststraat 120"
    place = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert device.via_device_id == place.id
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert nearby.attributes["chargers"][0]["followed"] is True
    assert nearby.attributes["followed"][0]["alert"] is False

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "follow", {"charger_id": "NL-NOWHERE"}, blocking=True)

    await hass.services.async_call(DOMAIN, "unfollow", {"charger_id": NEAR}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["chargers"] == {}
    assert dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{entry.entry_id}_{NEAR}")}) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_{NEAR}_alert") is None


async def test_followed_outside_the_radius(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass, chargers=followed(FAR))
    free = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_{FAR}_free_points"))
    assert free.state == "1"
    # 5000 m north at 111,320 m per degree is 4994 m on the earth of the distance formula.
    assert free.attributes["distance"] == 4990


async def test_alert_message_once(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    events = []
    hass.bus.async_listen(f"{DOMAIN}_charger_free", events.append)
    entry = await setup_entry(
        hass, chargers=followed(NEAR), notify_devices=[phone], maps_app="apple", notify_open_path="/lovelace/ev"
    )
    switch = entity_id(hass, "switch", f"{entry.entry_id}_{NEAR}_alert")
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(switch).state == "on"
    assert calls == []

    dotnl.set(near=1)
    await tick(hass)
    assert len(calls) == 1
    data = calls[0].data
    assert data["title"] == "Charger free"
    assert data["message"] == "Teststraat 120: 1 of 2 free (Type 2 · 11 kW). Test Energy, 120 m from Home."
    assert data["data"]["actions"][0]["uri"].startswith("https://maps.apple.com/?daddr=")
    assert data["data"]["url"] == "/lovelace/ev"
    assert events[0].data["charger_id"] == NEAR and events[0].data["available"] == 1
    # The alert switched itself off: no second message.
    assert hass.states.get(switch).state == "off"
    dotnl.set(near=0)
    await tick(hass)
    dotnl.set(near=2)
    await tick(hass)
    assert len(calls) == 1


async def test_alert_kept_on(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    entry = await setup_entry(hass, chargers=followed(NEAR), notify_devices=[phone], keep_alert=True)
    await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": NEAR}, blocking=True)
    dotnl.set(near=1)
    await tick(hass)
    dotnl.set(near=2)
    await tick(hass)
    assert len(calls) == 1
    dotnl.set(near=0)
    await tick(hass)
    dotnl.set(near=1)
    await tick(hass)
    assert len(calls) == 2
    assert hass.states.get(entity_id(hass, "switch", f"{entry.entry_id}_{NEAR}_alert")).state == "on"


async def test_alert_when_free_already(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    dotnl.set(near=1)
    await setup_entry(hass, chargers=followed(NEAR), notify_devices=[phone])
    await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": NEAR, "on": True}, blocking=True)
    await hass.async_block_till_done()
    assert len(calls) == 1
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": FAST}, blocking=True)


async def test_alert_survives_a_restart(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    entry = await setup_entry(hass, chargers=followed(NEAR), notify_devices=[phone])
    await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": NEAR}, blocking=True)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "switch", f"{entry.entry_id}_{NEAR}_alert")).state == "on"
    dotnl.set(near=1)
    await tick(hass)
    assert len(calls) == 1


async def test_failures_are_tolerated(
    hass: HomeAssistant, dotnl: FakeDotNl, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await setup_entry(hass, chargers=followed(NEAR))
    free = entity_id(hass, "sensor", f"{entry.entry_id}_{NEAR}_free_points")
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, status=503)
    await tick(hass)
    assert hass.states.get(free).state == "0"
    await tick(hass)
    await tick(hass)
    assert hass.states.get(free).state == "unavailable"
    dotnl.set(near=1)
    await tick(hass)
    assert hass.states.get(free).state == "1"


async def test_paging(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    first = feature(NEAR, 120, 1)
    second = feature(FAST, 400, 1)
    aioclient_mock.get(API_URL, params={"cursor": "page2"}, json={"type": "FeatureCollection", "features": [second]})
    aioclient_mock.get(
        API_URL,
        json={"type": "FeatureCollection", "features": [first]},
        headers={"Link": '<https://dotnl.ndw.nu/api/rest/geojson/features?bbox=1,2,3,4&cursor=page2>; rel="next"'},
    )
    entry = await setup_entry(hass)
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert {item["id"] for item in nearby.attributes["chargers"]} == {NEAR, FAST}


async def test_config_flow(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    hass.config.latitude, hass.config.longitude = HOME_LAT, HOME_LON
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"location": "zone.home", "radius": 800}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"location": "zone.home"}
    assert result["options"]["radius"] == 800
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"location": "zone.home", "radius": 800}
    )
    assert result["type"] is FlowResultType.ABORT


async def test_config_flow_without_location(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    hass.states.async_set("person.nobody", "unknown", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"location": "person.nobody", "radius": 800}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"location": "no_location"}


async def test_options_flow(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    entry = await setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"].schema
    chargers = next(key for key in schema if str(key) == "chargers")
    values = [option["value"] for option in schema[chargers].config["options"]]
    assert values == [NEAR, FAST]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "radius": 600,
            "connectors": ["IEC_62196_T2"],
            "min_power": 0,
            "chargers": [FAST],
            "nearby_interval": 10,
            "watch_interval": 2,
            "keep_alert": False,
            "maps_app": "google",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["radius"] == 600
    assert list(entry.options["chargers"]) == [FAST]
    assert entry.options["notify_devices"] == []
    # A followed charger counts all its points when none has the chosen plug.
    free = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_{FAST}_free_points"))
    assert free.state == "2"


BATTERY = "sensor.test_car_battery"
PLUG = "binary_sensor.test_car_plug"
CAR = "device_tracker.test_car"


def car(hass: HomeAssistant, battery: str = "80", plugged: str = "off", where: str = "not_home") -> None:
    """The made-up car: its battery, plug and tracker."""
    hass.states.async_set(BATTERY, battery, {"device_class": "battery", "unit_of_measurement": "%"})
    hass.states.async_set(PLUG, plugged, {"device_class": "plug"})
    hass.states.async_set(CAR, where, {"source_type": "gps"})


async def test_alert_waits_for_a_low_battery(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    car(hass, battery="80")
    entry = await setup_entry(
        hass,
        chargers=followed(NEAR),
        notify_devices=[phone],
        car_battery=BATTERY,
        battery_below=40,
        car_plugged=PLUG,
    )
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert nearby.attributes["battery_below"] == 40
    await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": NEAR}, blocking=True)
    dotnl.set(near=1)
    await tick(hass)
    assert calls == []
    # Low, but plugged in: still nothing.
    car(hass, battery="30", plugged="on")
    await tick(hass)
    assert calls == []
    switch = entity_id(hass, "switch", f"{entry.entry_id}_{NEAR}_alert")
    assert hass.states.get(switch).state == "on"
    car(hass, battery="30", plugged="off")
    await tick(hass)
    assert len(calls) == 1
    assert hass.states.get(switch).state == "off"


async def test_unknown_battery_does_not_hold_back(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    car(hass, battery="unavailable")
    await setup_entry(hass, chargers=followed(NEAR), notify_devices=[phone], car_battery=BATTERY)
    await hass.services.async_call(DOMAIN, "set_alert", {"charger_id": NEAR}, blocking=True)
    dotnl.set(near=1)
    await tick(hass)
    assert len(calls) == 1


async def test_arrival_with_a_low_battery(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    events = []
    hass.bus.async_listen(f"{DOMAIN}_arrival", events.append)
    car(hass, battery="25", where="not_home")
    await setup_entry(
        hass, notify_devices=[phone], car_battery=BATTERY, battery_below=40, car_tracker=CAR, maps_app="apple"
    )
    hass.states.async_set(CAR, "home", {"source_type": "gps"})
    await hass.async_block_till_done()
    assert calls == []
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert len(calls) == 1
    data = calls[0].data
    assert data["title"] == "Battery 25%"
    # The near charger is full; the fast one has 2 of its 4 points free.
    assert data["message"] == "Free charger: Teststraat 400, 2 of 4 free (CCS · 150 kW), 400 m from Home."
    assert data["data"]["actions"][0]["uri"].startswith("https://maps.apple.com/?daddr=")
    assert events[0].data["charger_id"] == FAST and events[0].data["battery"] == 25

    # Out and back in within half an hour: no second message.
    hass.states.async_set(CAR, "not_home", {"source_type": "gps"})
    await hass.async_block_till_done()
    hass.states.async_set(CAR, "home", {"source_type": "gps"})
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_arrival_prefers_a_followed_charger(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    dotnl.set(near=0, fast=2)
    car(hass, battery="25")
    await setup_entry(
        hass, chargers=followed(NEAR), notify_devices=[phone], car_battery=BATTERY, car_tracker=CAR
    )
    dotnl.set(near=1, fast=2)
    hass.states.async_set(CAR, "home", {"source_type": "gps"})
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0].data["message"].startswith("Free charger: Teststraat 120, 1 of 2 free")


async def test_arrival_with_a_full_battery(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    phone, calls = add_phone(hass)
    car(hass, battery="75")
    await setup_entry(hass, notify_devices=[phone], car_battery=BATTERY, car_tracker=CAR)
    hass.states.async_set(CAR, "home", {"source_type": "gps"})
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert calls == []


async def test_learns_when_chargers_are_free(
    hass: HomeAssistant, dotnl: FakeDotNl, monkeypatch: pytest.MonkeyPatch
) -> None:
    from custom_components.public_chargers import models

    # Normally two hours of watching per hour of the day; here a few minutes are enough.
    monkeypatch.setattr(models, "USUAL_MIN_MINUTES", 1)
    entry = await setup_entry(hass, chargers=followed(NEAR))
    await tick(hass)
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    local = dt_util.as_local(dt_util.utcnow())
    row = 1 if local.weekday() >= 5 else 0
    near = nearby.attributes["followed"][0]
    assert near["id"] == NEAR and near["usual"][row][local.hour] == "0"
    fast = next(item for item in nearby.attributes["chargers"] if item["id"] == FAST)
    assert fast["usual"][row][local.hour] == "9"
    # Kept over a reload.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert nearby.attributes["followed"][0]["usual"][row][local.hour] == "0"


async def test_options_flow_car(hass: HomeAssistant, dotnl: FakeDotNl) -> None:
    car(hass)
    entry = await setup_entry(hass)
    base = {
        "radius": 1000,
        "connectors": ["IEC_62196_T2"],
        "min_power": 0,
        "chargers": [],
        "nearby_interval": 5,
        "watch_interval": 1,
        "keep_alert": False,
        "maps_app": "google",
    }
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**base, "car": {"car_tracker": CAR, "battery_below": 30}}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "tracker_needs_battery"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**base, "car": {"car_battery": BATTERY, "battery_below": 30, "car_tracker": CAR}}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["car_battery"] == BATTERY
    assert entry.options["battery_below"] == 30
    assert entry.options["car_tracker"] == CAR
    assert entry.options["car_plugged"] == ""
    nearby = hass.states.get(entity_id(hass, "sensor", f"{entry.entry_id}_free_nearby"))
    assert nearby.attributes["battery_below"] == 30
