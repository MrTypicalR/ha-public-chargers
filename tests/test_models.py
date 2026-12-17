"""Tests of the plain logic, without Home Assistant: python tests/test_models.py"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import importlib.util
from pathlib import Path
import sys
import unittest

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "public_chargers" / "models.py"
_SPEC = importlib.util.spec_from_file_location("public_chargers_models", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
models = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = models
_SPEC.loader.exec_module(models)

NOW = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)


def feature(charger_id: str = "NL-TST-1", lon: float = 5.0, lat: float = 52.0, **properties) -> dict:
    """A made-up location like DOT-NL sends them."""
    return {
        "type": "Feature",
        "id": charger_id,
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "address": "12 Teststraat",
            "last_updated": "2026-12-17T07:00:00Z",
            "cpo_id": "TST",
            "operator_name": "Test Energy",
            "availabilities": [
                {
                    "available": 1,
                    "connector_format": "SOCKET",
                    "connector_type": "IEC_62196_T2",
                    "power_max": 11000.0,
                    "power_type": "AC3",
                    "total": 2,
                    "tariff_ids": [],
                }
            ],
            **properties,
        },
    }


class AddressTests(unittest.TestCase):
    def test_number_moves_to_the_end(self) -> None:
        self.assertEqual(models.tidy_address("145 Maliebaan"), "Maliebaan 145")
        self.assertEqual(models.tidy_address("1 F.C. Dondersstraat"), "F.C. Dondersstraat 1")
        self.assertEqual(models.tidy_address("12a  Kerkstraat"), "Kerkstraat 12a")

    def test_dutch_order_stays(self) -> None:
        self.assertEqual(models.tidy_address("Bosboomstraat 1"), "Bosboomstraat 1")
        self.assertEqual(models.tidy_address("2e Hugo de Grootstraat 5"), "2e Hugo de Grootstraat 5")
        self.assertEqual(models.tidy_address(None), "")


class ParseTests(unittest.TestCase):
    def test_feature(self) -> None:
        charger = models.parse_feature(feature())
        self.assertIsNotNone(charger)
        self.assertEqual(charger.id, "NL-TST-1")
        self.assertEqual(charger.address, "Teststraat 12")
        self.assertEqual((charger.latitude, charger.longitude), (52.0, 5.0))
        self.assertEqual(charger.operator, "Test Energy")
        self.assertEqual(charger.updated, datetime(2026, 12, 17, 7, 0, tzinfo=UTC))
        (group,) = charger.groups
        self.assertEqual((group.name, group.power_kw, group.available, group.total), ("Type 2", 11.0, 1, 2))
        self.assertFalse(group.is_dc)

    def test_bad_features(self) -> None:
        self.assertIsNone(models.parse_feature(None))
        self.assertIsNone(models.parse_feature({"id": "x", "geometry": {"type": "Polygon", "coordinates": []}}))
        self.assertIsNone(models.parse_feature({"id": "", "geometry": {"type": "Point", "coordinates": [5, 52]}}))
        broken = models.parse_feature(
            {"id": "x", "geometry": {"type": "Point", "coordinates": [5, 52]}, "properties": {"availabilities": "?"}}
        )
        self.assertEqual((broken.address, broken.groups, broken.updated), ("x", (), None))

    def test_operator_falls_back(self) -> None:
        charger = models.parse_feature(feature(operator_name=None, owner_name=" ", cpo_id="TST"))
        self.assertEqual(charger.operator, "TST")

    def test_counts_are_kept_sane(self) -> None:
        charger = models.parse_feature(
            feature(
                availabilities=[
                    {"connector_type": "IEC_62196_T2", "available": 5, "total": 2, "power_max": None},
                    {"connector_type": "CHADEMO", "available": -1, "total": 1, "power_max": 50000},
                    {"connector_type": "IEC_62196_T2", "available": 0, "total": 0},
                ]
            )
        )
        self.assertEqual(len(charger.groups), 2)
        self.assertEqual(models.free_points(charger.groups), 2)
        self.assertEqual(models.total_points(charger.groups), 3)
        self.assertEqual(models.max_power(charger.groups), 50.0)

    def test_double_ids(self) -> None:
        chargers = models.parse_features([feature(), feature(address="Other 1"), feature("NL-TST-2"), "junk"])
        self.assertEqual(list(chargers), ["NL-TST-1", "NL-TST-2"])
        self.assertEqual(chargers["NL-TST-1"].address, "Teststraat 12")

    def test_next_cursor(self) -> None:
        link = '<https://dotnl.ndw.nu/api/rest/geojson/features?bbox=1,2,3,4&cursor=eyJh+b/c=>; rel="next"'
        self.assertEqual(models.next_cursor(link), "eyJh+b/c=")
        self.assertEqual(
            models.next_cursor('<https://x/features?bbox=1,2,3,4&cursor=abc%2Bd%3D>; rel="next"'), "abc+d="
        )
        self.assertIsNone(models.next_cursor(None))
        self.assertIsNone(models.next_cursor('<https://x/features?bbox=1>; rel="next"'))
        self.assertIsNone(models.next_cursor('<https://x/features?cursor=abc>; rel="prev"'))


class MatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.charger = models.parse_feature(
            feature(
                availabilities=[
                    {"connector_type": "IEC_62196_T2_COMBO", "power_type": "DC", "available": 1, "total": 4,
                     "power_max": 150000},
                    {"connector_type": "CHADEMO", "power_type": "DC", "available": 1, "total": 2, "power_max": 50000},
                    {"connector_type": "IEC_62196_T2", "power_type": "AC3", "available": 0, "total": 2,
                     "power_max": 22000},
                ]
            )
        )

    def test_plugs(self) -> None:
        groups = self.charger.matching(models.DEFAULT_CONNECTORS)
        self.assertEqual([group.name for group in groups], ["CCS", "Type 2"])
        self.assertEqual(models.free_points(groups), 1)
        self.assertEqual(len(self.charger.matching()), 3)

    def test_power(self) -> None:
        groups = self.charger.matching((), 50)
        self.assertEqual([group.name for group in groups], ["CCS", "CHAdeMO"])
        self.assertEqual(self.charger.matching(("IEC_62196_T2",), 50), ())

    def test_followed_falls_back_to_every_plug(self) -> None:
        self.assertEqual(len(self.charger.points_for(("TESLA_S",))), 3)
        self.assertEqual(len(self.charger.points_for(("CHADEMO",))), 1)

    def test_texts(self) -> None:
        groups = self.charger.matching(models.DEFAULT_CONNECTORS)
        self.assertEqual(models.points_text(groups), "CCS · 150 kW / Type 2 · 22 kW")
        self.assertEqual(models.points_text(iter(groups)), "CCS · 150 kW / Type 2 · 22 kW")
        self.assertEqual(models.kw_text(3.7), "3.7 kW")
        self.assertEqual(models.kw_text(None), "")
        self.assertEqual(
            models.option_label(self.charger, groups, 345),
            "Teststraat 12 · 1/6 free · CCS · 150 kW / Type 2 · 22 kW · 350 m · Test Energy",
        )

    def test_stale(self) -> None:
        self.assertFalse(self.charger.is_stale(NOW))
        self.assertTrue(self.charger.is_stale(NOW + timedelta(days=8)))
        self.assertTrue(models.parse_feature(feature(last_updated=None)).is_stale(NOW))


class PlaceTests(unittest.TestCase):
    def test_distance(self) -> None:
        self.assertAlmostEqual(models.distance_m(52.0, 5.0, 52.0, 5.0), 0)
        self.assertAlmostEqual(models.distance_m(52.0, 5.0, 52.01, 5.0), 1112, delta=2)
        self.assertAlmostEqual(models.distance_m(52.0, 5.0, 52.0, 5.01), 685, delta=2)

    def test_bbox_holds_the_circle(self) -> None:
        box = [float(value) for value in models.bbox(52.0, 5.0, 1000).split(",")]
        min_lon, min_lat, max_lon, max_lat = box
        self.assertTrue(min_lon < 5.0 < max_lon and min_lat < 52.0 < max_lat)
        self.assertGreaterEqual(models.distance_m(52.0, 5.0, max_lat, 5.0), 1000)
        self.assertGreaterEqual(models.distance_m(52.0, 5.0, 52.0, max_lon), 1000)
        self.assertLess(models.distance_m(52.0, 5.0, max_lat, 5.0), 1020)

    def test_distance_text(self) -> None:
        self.assertEqual(models.distance_text(344), "340 m")
        self.assertEqual(models.distance_text(345), "350 m")
        self.assertEqual(models.distance_text(1250), "1.2 km")
        self.assertEqual(models.distance_text(None), "")
        self.assertEqual(models.round_distance(345.1), 350)

    def test_maps(self) -> None:
        self.assertEqual(
            models.maps_url(52.1, 5.2, "apple"), "https://maps.apple.com/?daddr=52.100000,5.200000&dirflg=d"
        )
        self.assertIn("destination=52.100000,5.200000", models.maps_url(52.1, 5.2))


class MessageTests(unittest.TestCase):
    def test_free_message(self) -> None:
        charger = models.parse_feature(feature())
        message = models.free_message("Teststraat 12", charger.groups, "Test Energy", 350, "Home")
        self.assertEqual(message["title"], "Charger free")
        self.assertEqual(
            message["message"], "Teststraat 12: 1 of 2 free (Type 2 · 11 kW). Test Energy, 350 m from Home."
        )

    def test_single_point_without_extras(self) -> None:
        group = models.PointGroup("IEC_62196_T2", available=1, total=1)
        message = models.free_message("Teststraat 12", (group,), "", None, "Home")
        self.assertEqual(message["message"], "Teststraat 12 is free (Type 2).")

    def test_info(self) -> None:
        charger = models.parse_feature(feature())
        info = models.charger_info(charger, charger.groups, 123.4, NOW)
        self.assertEqual(info["distance"], 120)
        self.assertEqual((info["available"], info["total"], info["power_kw"]), (1, 2, 11.0))
        self.assertEqual(info["plugs"], ["Type 2"])
        self.assertFalse(info["stale"])
        self.assertEqual(info["points"][0]["format"], "socket")


if __name__ == "__main__":
    unittest.main(verbosity=1)
