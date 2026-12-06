"""Offline integration tests for M5 open-data connectors."""

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import QgsProject  # noqa: E402

APP = start_app()

from aigis.connectors import register_connector_tools  # noqa: E402
from aigis.connectors import http as conn_http  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolError, ToolRegistry  # noqa: E402


class TestConnectors(unittest.TestCase):
    """Verify OSM download, STAC search/load, basemap, and CKAN with mocked HTTP."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        register_connector_tools(self.registry, get_iface(), self.journal)
        self._orig_fetch = conn_http.fetch

    def tearDown(self):
        conn_http.fetch = self._orig_fetch
        self.project.removeAllMapLayers()

    def test_osm_download_and_undo(self):
        overpass_resp = {
            "elements": [
                {
                    "type": "node",
                    "id": 101,
                    "lat": -0.5,
                    "lon": 117.1,
                    "tags": {"amenity": "school", "name": "SMAN 1"},
                }
            ]
        }
        conn_http.fetch = lambda *a, **kw: json.dumps(overpass_resp).encode("utf-8")

        self.journal.begin_task("OSM")
        res = self.registry.call(
            "osm_download",
            {
                "tags": {"amenity": "school"},
                "area": [117.0, -0.6, 117.2, -0.4],
                "layer_name": "sekolah_test",
            },
        )
        self.assertEqual(res["total_features"], 1)
        self.assertEqual(len(self.project.mapLayersByName("sekolah_test_points")), 1)

        count, _errs = self.journal.undo_task()
        self.assertEqual(count, 1)
        self.assertEqual(len(self.project.mapLayersByName("sekolah_test_points")), 0)

    def test_stac_search_and_vsicurl_error_message(self):
        stac_resp = {
            "type": "FeatureCollection",
            "features": [
                {
                    "id": "S2A_TEST_1",
                    "properties": {
                        "datetime": "2026-11-01T02:30:00Z",
                        "eo:cloud_cover": 4.2,
                    },
                    "assets": {
                        "visual": {"href": "https://example.invalid/S2A_TEST_1.tif"}
                    },
                    "links": [],
                }
            ],
        }
        conn_http.fetch = lambda *a, **kw: json.dumps(stac_resp).encode("utf-8")

        res = self.registry.call(
            "stac_search",
            {"bbox": [117.0, -0.6, 117.2, -0.4], "max_cloud": 10},
        )
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["items"][0]["id"], "S2A_TEST_1")

        # Offline URL cannot be streamed; verify clear ToolError referencing /vsicurl/
        with self.assertRaises(ToolError) as ctx:
            self.registry.call("stac_load_asset", {"item_id": "S2A_TEST_1"})
        self.assertIn("/vsicurl/https://example.invalid/S2A_TEST_1.tif", str(ctx.exception))

    def test_add_basemap_offline_and_undo(self):
        self.journal.begin_task("Basemap")
        res = self.registry.call("add_basemap", {"name": "osm_standard"})
        self.assertEqual(res["name"], "OpenStreetMap Standard")
        self.assertEqual(
            len(self.project.mapLayersByName("OpenStreetMap Standard")), 1
        )
        self.journal.undo_task()
        self.assertEqual(
            len(self.project.mapLayersByName("OpenStreetMap Standard")), 0
        )

    def test_open_data_search(self):
        ckan_resp = {
            "success": True,
            "result": {
                "results": [
                    {
                        "title": "Indonesia Admin Boundaries",
                        "organization": {"title": "BPS"},
                        "resources": [
                            {
                                "name": "GeoJSON",
                                "format": "GeoJSON",
                                "url": "https://example.invalid/admin.geojson",
                            }
                        ],
                    }
                ]
            },
        }
        conn_http.fetch = lambda *a, **kw: json.dumps(ckan_resp).encode("utf-8")
        res = self.registry.call("open_data_search", {"query": "indonesia admin"})
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["packages"][0]["title"], "Indonesia Admin Boundaries")


if __name__ == "__main__":
    unittest.main()
