"""The charging points and what is said about them. Plain Python, so it can be tested without Home Assistant.

The data comes from DOT-NL, the open data platform of NDW for public charging points in the Netherlands.
Every location (a charger with one or more points) is a GeoJSON feature; its points are grouped by plug,
each group with how many points it has and how many of them are free right now.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
import math
import re
from typing import Any
from urllib.parse import unquote

# The OCPI plug standards, with the names people know them by.
CONNECTOR_NAMES: dict[str, str] = {
    "IEC_62196_T2": "Type 2",
    "IEC_62196_T2_COMBO": "CCS",
    "CHADEMO": "CHAdeMO",
    "IEC_62196_T1": "Type 1",
    "IEC_62196_T1_COMBO": "CCS1",
    "IEC_62196_T3A": "Type 3A",
    "IEC_62196_T3C": "Type 3C",
    "TESLA_S": "Tesla",
    "TESLA_R": "Tesla Roadster",
    "NEMA_5_20": "NEMA 5-20",
    "DOMESTIC_F": "Schuko",
    "IEC_60309_2_SINGLE_16": "CEE 16 A",
    "IEC_60309_2_THREE_16": "CEE 16 A (3-phase)",
    "IEC_60309_2_THREE_32": "CEE 32 A (3-phase)",
    "IEC_60309_2_THREE_64": "CEE 64 A (3-phase)",
}
# Type 2 and CCS: what nearly every electric car sold in Europe can use.
DEFAULT_CONNECTORS: tuple[str, ...] = ("IEC_62196_T2", "IEC_62196_T2_COMBO")
# A location that has not changed for this long may report an old status.
STALE_AFTER = timedelta(days=7)
EARTH_RADIUS_M = 6_371_000.0
METERS_PER_DEGREE = 111_320.0


@dataclass(frozen=True)
class PointGroup:
    """The points of one location with the same plug: how many there are and how many are free."""

    connector: str
    connector_format: str = ""
    power_type: str = ""
    power_kw: float | None = None
    available: int = 0
    total: int = 0

    @property
    def name(self) -> str:
        """The plug as people call it."""
        return connector_name(self.connector)

    @property
    def is_dc(self) -> bool:
        """Fast charging (direct current)."""
        return self.power_type.upper() == "DC"

    def as_dict(self) -> dict[str, Any]:
        """For the attributes and the card."""
        return {
            "connector": self.connector,
            "name": self.name,
            "format": self.connector_format.lower() or None,
            "dc": self.is_dc,
            "power_kw": self.power_kw,
            "available": self.available,
            "total": self.total,
        }


@dataclass(frozen=True)
class Charger:
    """One charging location with its points."""

    id: str
    address: str
    latitude: float
    longitude: float
    operator: str = ""
    updated: datetime | None = None
    groups: tuple[PointGroup, ...] = ()

    def matching(self, connectors: Iterable[str] = (), min_kw: float = 0) -> tuple[PointGroup, ...]:
        """The points with one of these plugs and at least this power; no plugs given means every plug."""
        wanted = set(connectors)
        return tuple(
            group
            for group in self.groups
            if (not wanted or group.connector in wanted)
            and (min_kw <= 0 or (group.power_kw is not None and group.power_kw >= min_kw))
        )

    def points_for(self, connectors: Iterable[str] = ()) -> tuple[PointGroup, ...]:
        """The points of a followed charger: those with the chosen plugs, or all when none has one."""
        return self.matching(connectors) or self.groups

    def is_stale(self, now: datetime) -> bool:
        """Whether nothing changed for so long that the status may be old."""
        return self.updated is None or now - self.updated > STALE_AFTER


def connector_name(connector: str) -> str:
    """The name of a plug standard; unknown standards keep their code."""
    return CONNECTOR_NAMES.get(connector, connector.replace("_", " ").title() if connector else "?")


def free_points(groups: Iterable[PointGroup]) -> int:
    """How many points are free."""
    return sum(max(0, min(group.available, group.total)) for group in groups)


def total_points(groups: Iterable[PointGroup]) -> int:
    """How many points there are."""
    return sum(max(0, group.total) for group in groups)


def max_power(groups: Iterable[PointGroup]) -> float | None:
    """The highest power of these points, in kW."""
    powers = [group.power_kw for group in groups if group.power_kw]
    return max(powers) if powers else None


def plug_names(groups: Iterable[PointGroup]) -> list[str]:
    """The plugs of these points, each once, in order."""
    names: list[str] = []
    for group in groups:
        if group.name not in names:
            names.append(group.name)
    return names


# ---- Reading the data ----

_NUMBER_FIRST = re.compile(r"^(\d+\s?[A-Za-z]?(?:[-/]\d+[A-Za-z]?)?)\s+(\S.*)$")


def tidy_address(text: Any) -> str:
    """The address as it is written in the Netherlands: "145 Maliebaan" becomes "Maliebaan 145".

    A street that starts with a number ("2e Hugo de Grootstraat 5") is left as it is.
    """
    address = " ".join(str(text or "").split())
    match = _NUMBER_FIRST.match(address)
    if match and not re.search(r"\d", match.group(2)):
        return f"{match.group(2)} {match.group(1)}"
    return address


def parse_time(value: Any) -> datetime | None:
    """A time like 2026-12-17T07:09:03Z, with its time zone."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def _count(value: Any) -> int:
    number = _number(value)
    return max(0, int(number)) if number is not None else 0


def parse_group(item: Any) -> PointGroup | None:
    """One group of points; None when it is not a group."""
    if not isinstance(item, Mapping):
        return None
    total = _count(item.get("total"))
    watts = _number(item.get("power_max"))
    return PointGroup(
        connector=str(item.get("connector_type") or ""),
        connector_format=str(item.get("connector_format") or ""),
        power_type=str(item.get("power_type") or ""),
        power_kw=round(watts / 1000, 1) if watts and watts > 0 else None,
        available=min(_count(item.get("available")), total),
        total=total,
    )


def parse_feature(feature: Any) -> Charger | None:
    """One location from the GeoJSON; None when it has no id or no place."""
    if not isinstance(feature, Mapping):
        return None
    charger_id = feature.get("id")
    geometry = feature.get("geometry")
    properties = feature.get("properties")
    if not isinstance(charger_id, str) or not charger_id or not isinstance(geometry, Mapping):
        return None
    coordinates = geometry.get("coordinates")
    if geometry.get("type") != "Point" or not isinstance(coordinates, (list, tuple)) or len(coordinates) < 2:
        return None
    longitude, latitude = _number(coordinates[0]), _number(coordinates[1])
    if longitude is None or latitude is None:
        return None
    if not isinstance(properties, Mapping):
        properties = {}
    raw_groups = properties.get("availabilities")
    groups = tuple(
        group
        for group in (parse_group(item) for item in (raw_groups if isinstance(raw_groups, list) else []))
        if group is not None and group.total > 0
    )
    operator = next(
        (
            str(properties[key]).strip()
            for key in ("operator_name", "owner_name", "suboperator_name", "cpo_id")
            if properties.get(key) and str(properties[key]).strip()
        ),
        "",
    )
    return Charger(
        id=charger_id,
        address=tidy_address(properties.get("address")) or charger_id,
        latitude=latitude,
        longitude=longitude,
        operator=operator,
        updated=parse_time(properties.get("last_updated")),
        groups=groups,
    )


def parse_features(features: Iterable[Any]) -> dict[str, Charger]:
    """All locations by id; the first of a double id wins."""
    chargers: dict[str, Charger] = {}
    for feature in features:
        charger = parse_feature(feature)
        if charger is not None and charger.id not in chargers:
            chargers[charger.id] = charger
    return chargers


_LINK = re.compile(r"<([^>]*)>([^<]*)")
_CURSOR = re.compile(r"[?&]cursor=([^&#]*)")


def next_cursor(link: str | None) -> str | None:
    """The cursor of the next page, from a Link header like <...?bbox=1,2,3,4&cursor=abc>; rel="next".

    The address holds commas itself, and a cursor may hold a + that is not a space.
    """
    for target, params in _LINK.findall(link or ""):
        if not re.search(r'rel="?next"?', params):
            continue
        match = _CURSOR.search(target)
        if match and match.group(1):
            return unquote(match.group(1))
    return None


# ---- Places ----


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The distance between two places in meters, as the crow flies."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bbox(latitude: float, longitude: float, radius_m: float) -> str:
    """The box around a circle, as minLon,minLat,maxLon,maxLat."""
    # A little wider than the circle: a degree of latitude is a bit shorter than at the equator.
    dlat = radius_m * 1.01 / METERS_PER_DEGREE
    dlon = radius_m * 1.01 / (METERS_PER_DEGREE * max(0.01, math.cos(math.radians(latitude))))
    return ",".join(
        f"{value:.6f}" for value in (longitude - dlon, latitude - dlat, longitude + dlon, latitude + dlat)
    )


def round_distance(meters: float | None) -> int | None:
    """Meters, to 10 m (345 becomes 350)."""
    return None if meters is None else int(math.floor(meters / 10 + 0.5) * 10)


def distance_text(meters: float | None) -> str:
    """350 m or 1.2 km."""
    if meters is None:
        return ""
    if meters < 1000:
        return f"{round_distance(meters)} m"
    return f"{meters / 1000:.1f} km"


def maps_url(latitude: float, longitude: float, app: str = "google") -> str:
    """A link that starts the route to the charger in Apple Maps or Google Maps."""
    if app == "apple":
        return f"https://maps.apple.com/?daddr={latitude:.6f},{longitude:.6f}&dirflg=d"
    return f"https://www.google.com/maps/dir/?api=1&destination={latitude:.6f},{longitude:.6f}&travelmode=driving"


# ---- What is shown ----


def kw_text(power_kw: float | None) -> str:
    """11 kW, 3.7 kW."""
    if not power_kw:
        return ""
    return f"{power_kw:.0f} kW" if power_kw >= 10 or power_kw == int(power_kw) else f"{power_kw:.1f} kW"


def points_text(groups: Iterable[PointGroup]) -> str:
    """Type 2 · 11 kW, or CCS · 150 kW / Type 2 · 22 kW for mixed points."""
    groups = tuple(groups)
    parts: list[str] = []
    for name in plug_names(groups):
        power = max_power(group for group in groups if group.name == name)
        part = f"{name} · {kw_text(power)}" if power else name
        if part not in parts:
            parts.append(part)
    return " / ".join(parts)


def charger_info(
    charger: Charger,
    groups: tuple[PointGroup, ...],
    distance: float | None,
    now: datetime,
) -> dict[str, Any]:
    """One charger for the attributes and the card."""
    return {
        "id": charger.id,
        "address": charger.address,
        "operator": charger.operator or None,
        "available": free_points(groups),
        "total": total_points(groups),
        "power_kw": max_power(groups),
        "plugs": plug_names(groups),
        "dc": any(group.is_dc for group in groups),
        "points": [group.as_dict() for group in groups],
        "distance": round_distance(distance),
        "updated": charger.updated.isoformat() if charger.updated else None,
        "stale": charger.is_stale(now),
        "latitude": round(charger.latitude, 6),
        "longitude": round(charger.longitude, 6),
    }


def option_label(charger: Charger, groups: tuple[PointGroup, ...], distance: float | None) -> str:
    """A line in the list of chargers to follow: Maliebaan 145 · 1/2 free · Type 2 · 11 kW · 350 m · Operator."""
    parts = [charger.address, f"{free_points(groups)}/{total_points(groups)} free"]
    if text := points_text(groups):
        parts.append(text)
    if distance is not None:
        parts.append(distance_text(distance))
    if charger.operator:
        parts.append(charger.operator)
    return " · ".join(parts)


def free_message(
    address: str,
    groups: tuple[PointGroup, ...],
    operator: str,
    distance: float | None,
    place: str,
) -> dict[str, str]:
    """The push message when a followed charger has a free point."""
    free, total = free_points(groups), total_points(groups)
    sentence = f"{address}: {free} of {total} free" if total > 1 else f"{address} is free"
    if text := points_text(groups):
        sentence += f" ({text})"
    extra = [operator] if operator else []
    if distance is not None and place:
        extra.append(f"{distance_text(distance)} from {place}")
    message = f"{sentence}. {', '.join(extra)}." if extra else f"{sentence}."
    return {"title": "Charger free", "message": message}


def radius_text(meters: float) -> str:
    """800 m, 1 km or 1.5 km."""
    if meters < 1000:
        return f"{round_distance(meters)} m"
    return f"{meters / 1000:g} km"


def arrival_message(
    battery: float,
    place: str,
    radius: float,
    address: str | None = None,
    groups: tuple[PointGroup, ...] = (),
    distance: float | None = None,
) -> dict[str, str]:
    """The push message when the car arrives with a low battery: the nearest free charger, or that none is free."""
    title = f"Battery {round(battery)}%"
    if address is None:
        return {"title": title, "message": f"No free charger within {radius_text(radius)} of {place} right now."}
    free, total = free_points(groups), total_points(groups)
    sentence = f"Free charger: {address}, {free} of {total} free" if total > 1 else f"Free charger: {address}"
    if text := points_text(groups):
        sentence += f" ({text})"
    if distance is not None and place:
        sentence += f", {distance_text(distance)} from {place}"
    return {"title": title, "message": f"{sentence}."}


# ---- When a charger is usually free ----

# An hour of the day counts once a charger was watched in it this many minutes (weekdays and weekends apart).
USUAL_MIN_MINUTES = 120.0
# An hour that holds more than this many minutes is halved, so the last weeks count most.
USUAL_CAP_MINUTES = 900.0
# Chargers kept per place; the ones seen longest ago go first.
USUAL_MAX_CHARGERS = 60
# A charger not seen for this long is forgotten.
USUAL_FORGET_AFTER = timedelta(days=60)
HOURS = 24


def usual_hour(moment: datetime) -> int:
    """The cell of a local time: the hour of the day, plus 24 on Saturday and Sunday."""
    return moment.hour + (HOURS if moment.weekday() >= 5 else 0)


def _minutes_list(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 2 * HOURS:
        return None
    numbers = [_number(item) for item in value]
    if any(number is None or number < 0 for number in numbers):
        return None
    return [float(number) for number in numbers if number is not None]


class Usual:
    """When chargers are usually free, learned while watching them.

    Per charger and hour of the day (weekdays and weekends apart) it keeps how many minutes the charger was
    watched, and in how many of those it had a free point. Every look at a charger counts for the time since the
    look before it; after a gap (Home Assistant was off) it counts as one normal step.
    """

    def __init__(self, data: Mapping[str, Any] | None = None) -> None:
        """Read what was kept; anything that does not fit is left out."""
        self.chargers: dict[str, dict[str, Any]] = {}
        raw = data.get("chargers") if isinstance(data, Mapping) else None
        if not isinstance(raw, Mapping):
            return
        for charger_id, item in raw.items():
            if not isinstance(item, Mapping):
                continue
            free, seen = _minutes_list(item.get("free")), _minutes_list(item.get("seen"))
            last, first = _number(item.get("last")), _number(item.get("first"))
            if free is None or seen is None or last is None:
                continue
            self.chargers[str(charger_id)] = {
                "free": [min(a, b) for a, b in zip(free, seen, strict=True)],
                "seen": seen,
                "last": last,
                "first": first if first is not None else last,
            }

    def record(self, charger_id: str, free: bool, moment: datetime, step_minutes: float) -> None:
        """One look at a charger at a local time; step_minutes is the normal time between two looks."""
        stamp = moment.timestamp()
        item = self.chargers.get(charger_id)
        if item is None:
            item = {"free": [0.0] * (2 * HOURS), "seen": [0.0] * (2 * HOURS), "last": None, "first": stamp}
            self.chargers[charger_id] = item
        last = item["last"]
        minutes = step_minutes if last is None else (stamp - last) / 60
        if minutes > 2 * step_minutes:
            minutes = step_minutes
        item["last"] = stamp
        if minutes <= 0:
            return
        cell = usual_hour(moment)
        item["seen"][cell] += minutes
        if free:
            item["free"][cell] += minutes
        if item["seen"][cell] > USUAL_CAP_MINUTES:
            item["seen"][cell] /= 2
            item["free"][cell] /= 2

    def prune(self, now: datetime) -> None:
        """Forget chargers not seen for long, and keep the ones seen last."""
        limit = now.timestamp() - USUAL_FORGET_AFTER.total_seconds()
        for charger_id in [key for key, item in self.chargers.items() if (item["last"] or 0) < limit]:
            del self.chargers[charger_id]
        if len(self.chargers) > USUAL_MAX_CHARGERS:
            newest = sorted(self.chargers, key=lambda key: self.chargers[key]["last"] or 0, reverse=True)
            for charger_id in newest[USUAL_MAX_CHARGERS:]:
                del self.chargers[charger_id]

    def profile(self, charger_id: str) -> list[str] | None:
        """Two lines of 24 hours, weekdays then weekends: 0 (never free) to 9 (always free), or . (not known yet)."""
        item = self.chargers.get(charger_id)
        if item is None:
            return None
        cells = [
            str(round(9 * free / seen)) if seen >= USUAL_MIN_MINUTES else "."
            for free, seen in zip(item["free"], item["seen"], strict=True)
        ]
        return ["".join(cells[:HOURS]), "".join(cells[HOURS:])]

    def as_dict(self) -> dict[str, Any]:
        """What is kept on disk."""
        return {
            "chargers": {
                charger_id: {
                    "free": [round(value, 1) for value in item["free"]],
                    "seen": [round(value, 1) for value in item["seen"]],
                    "last": round(item["last"]) if item["last"] is not None else None,
                    "first": round(item["first"]) if item["first"] is not None else None,
                }
                for charger_id, item in self.chargers.items()
                if item["last"] is not None
            }
        }
