"""Headless QGIS integration tests for core read-only project tools."""

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)

APP = start_app()

from aigis.tools.core_read import register_core_read_tools  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestCoreReadTools(unittest.TestCase):
    """Verify get_project_context, get_layer_schema, and get_layer_features."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.layer = QgsVectorLayer(
            "Point?crs=EPSG:4326&field=name:string&field=pop:integer",
            "kota_test",
            "memory",
        )
        self.assertTrue(self.layer.isValid())

        f1 = QgsFeature(self.layer.fields())
        f1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(106.8, -6.2)))
        f1.setAttributes(["Jakarta", 1000])

        f2 = QgsFeature(self.layer.fields())
        f2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(107.6, -6.9)))
        f2.setAttributes(["Bandung", 500])

        self.layer.dataProvider().addFeatures([f1, f2])
        self.layer.updateExtents()
        self.project.addMapLayer(self.layer)

        self.registry = ToolRegistry()
        register_core_read_tools(self.registry, get_iface())

    def tearDown(self):
        self.project.removeMapLayer(self.layer.id())

    def test_get_project_context(self):
        res = self.registry.call("get_project_context", {})
        json.dumps(res)
        names = [item["name"] for item in res["layers"]]
        self.assertIn("kota_test", names)
        kota = next(item for item in res["layers"] if item["name"] == "kota_test")
        self.assertEqual(kota["crs"], "EPSG:4326")
        self.assertEqual(kota["feature_count"], 2)
        self.assertEqual(kota["type"], "vector")

    def test_get_layer_schema(self):
        res = self.registry.call("get_layer_schema", {"layer": "kota_test"})
        json.dumps(res)
        self.assertEqual(res["crs"], "EPSG:4326")
        field_names = [f["name"] for f in res["fields"]]
        self.assertEqual(field_names, ["name", "pop"])

    def test_get_layer_features_limit_and_filter(self):
        res_limit = self.registry.call(
            "get_layer_features", {"layer": "kota_test", "limit": 1}
        )
        json.dumps(res_limit)
        self.assertEqual(res_limit["returned_count"], 1)
        self.assertEqual(res_limit["total_count"], 2)

        res_filter = self.registry.call(
            "get_layer_features",
            {"layer": "kota_test", "filter_expression": "pop > 700"},
        )
        json.dumps(res_filter)
        self.assertEqual(res_filter["returned_count"], 1)
        self.assertEqual(res_filter["features"][0]["attributes"]["name"], "Jakarta")


if __name__ == "__main__":
    unittest.main()
