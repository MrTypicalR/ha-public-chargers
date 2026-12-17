"""The DOT-NL charging point API of NDW: open data, no account or key needed."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .models import Charger, bbox, next_cursor, parse_features

API_URL = "https://dotnl.ndw.nu/api/rest/geojson/dynamic-road-status/charge-point-data/v1/features"
# 1000 locations per page; more pages than this is more than any radius here needs.
MAX_PAGES = 10
TIMEOUT = aiohttp.ClientTimeout(total=30)
# Around a followed charger: about 25 m, and about 250 m when it moved in the data.
NEAR_M = 25
WIDER_M = 250


class DotNlError(Exception):
    """DOT-NL could not be reached or gave no usable answer."""


class DotNlClient:
    """Fetches the charging points in a box, page by page."""

    def __init__(self, session: aiohttp.ClientSession, user_agent: str) -> None:
        """The session of Home Assistant, and who is asking."""
        self._session = session
        self._headers = {"Accept": "application/geo+json, application/json", "User-Agent": user_agent}

    async def async_features(self, box: str) -> list[dict[str, Any]]:
        """All features in a box (minLon,minLat,maxLon,maxLat)."""
        features: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            url = f"{API_URL}?bbox={box}"
            if cursor:
                url += f"&cursor={quote(cursor, safe='')}"
            try:
                async with self._session.get(URL(url, encoded=True), headers=self._headers, timeout=TIMEOUT) as resp:
                    if resp.status == 429:
                        raise DotNlError("DOT-NL asks to slow down (HTTP 429)")
                    if resp.status >= 400:
                        raise DotNlError(f"DOT-NL answered HTTP {resp.status}")
                    data = await resp.json(content_type=None)
                    link = resp.headers.get("Link")
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                raise DotNlError(f"DOT-NL could not be reached: {err}") from err
            page = data.get("features") if isinstance(data, dict) else None
            if not isinstance(page, list):
                raise DotNlError("DOT-NL gave no list of charging points")
            features.extend(item for item in page if isinstance(item, dict))
            cursor = next_cursor(link)
            if not cursor or not page:
                break
        return features

    async def async_around(self, latitude: float, longitude: float, radius_m: float) -> dict[str, Charger]:
        """The chargers in the box around a circle, by id."""
        return parse_features(await self.async_features(bbox(latitude, longitude, radius_m)))

    async def async_charger(self, charger_id: str, latitude: float, longitude: float) -> Charger | None:
        """One charger, found around the place where it was; None when it is gone."""
        for radius in (NEAR_M, WIDER_M):
            found = (await self.async_around(latitude, longitude, radius)).get(charger_id)
            if found is not None:
                return found
        return None
