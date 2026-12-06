"""Unit tests for Overpass QL builder and Overpass JSON-to-GeoJSON conversion."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.connectors.overpass import build_overpass_ql, overpass_json_to_geojson


class TestOverpass(unittest.TestCase):
    """Verify Overpass QL generation and geometry classification."""

    def test_build_overpass_ql(self):
        ql = build_overpass_ql(
            {"amenity": "school"}, [106.8, -6.3, 106.9, -6.2], timeout=45
        )
        self.assertIn("[out:json][timeout:45];", ql)
        self.assertIn('node["amenity"="school"](-6.3,106.8,-6.2,106.9);', ql)
        self.assertIn("out geom;", ql)

    def test_overpass_json_to_geojson_splits_geometries(self):
        sample = {
            "elements": [
                {
                    "type": "node",
                    "id": 1,
                    "lat": -6.2,
                    "lon": 106.8,
                    "tags": {"amenity": "school", "name": "SDN 1"},
                },
                {
                    "type": "way",
                    "id": 2,
                    "tags": {"highway": "primary"},
                    "geometry": [
                        {"lat": -6.2, "lon": 106.8},
                        {"lat": -6.21, "lon": 106.81},
                    ],
                },
                {
                    "type": "way",
                    "id": 3,
                    "tags": {"building": "yes"},
                    "geometry": [
                        {"lat": -6.2, "lon": 106.8},
                        {"lat": -6.2, "lon": 106.801},
                        {"lat": -6.201, "lon": 106.801},
                        {"lat": -6.2, "lon": 106.8},
                    ],
                },
            ]
        }
        res = overpass_json_to_geojson(sample)
        self.assertEqual(len(res["points"]["features"]), 1)
        self.assertEqual(len(res["lines"]["features"]), 1)
        self.assertEqual(len(res["polygons"]["features"]), 1)
        self.assertEqual(
            res["polygons"]["features"][0]["geometry"]["type"], "Polygon"
        )


if __name__ == "__main__":
    unittest.main()
