"""Headless QGIS integration tests for dynamic Processing meta-tools."""

import json
import os
from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
)

APP = start_app()

QGIS_PLUGINS_DIR = os.path.join(
    os.environ.get("QGIS_PREFIX_PATH", r"C:\Program Files\QGIS 3.44.4\apps\qgis"),
    "python",
    "plugins",
)
if os.path.isdir(QGIS_PLUGINS_DIR) and QGIS_PLUGINS_DIR not in sys.path:
    sys.path.append(QGIS_PLUGINS_DIR)

try:
    from processing.core.Processing import Processing  # noqa: E402

    if not QgsApplication.processingRegistry().algorithms():
        Processing.initialize()
except Exception:
    pass

from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.processing_tools import register_processing_tools  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestProcessingTools(unittest.TestCase):
    """Verify search_algorithms, describe_algorithm, run_algorithm, and Undo."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        self.controller = register_processing_tools(
            self.registry, get_iface(), self.journal
        )

    def tearDown(self):
        self.project.removeAllMapLayers()

    def test_search_algorithms_with_indonesian_query(self):
        res_clip = self.registry.call(
            "search_algorithms", {"query": "potong poligon", "limit": 10}
        )
        json.dumps(res_clip)
        self.assertGreater(res_clip["total_indexed"], 100)
        clip_ids = [m["id"] for m in res_clip["matches"]]
        self.assertIn("native:clip", clip_ids)

        res_buf = self.registry.call(
            "search_algorithms", {"query": "buffer", "limit": 5}
        )
        self.assertEqual(res_buf["matches"][0]["id"], "native:buffer")

    def test_describe_algorithm_native_buffer(self):
        res = self.registry.call(
            "describe_algorithm", {"algorithm_id": "native:buffer"}
        )
        json.dumps(res)
        param_names = [p["name"] for p in res["parameters"]]
        self.assertIn("INPUT", param_names)
        self.assertIn("DISTANCE", param_names)
        self.assertIn("OUTPUT", param_names)

        end_cap = next(p for p in res["parameters"] if p["name"] == "END_CAP_STYLE")
        self.assertTrue(len(end_cap.get("options", [])) >= 3)

    def test_m3_demo_buffer_then_clip_and_undo(self):
        sungai = QgsVectorLayer(
            "LineString?crs=EPSG:32650&field=nama:string", "sungai", "memory"
        )
        f_s = QgsFeature(sungai.fields())
        f_s.setGeometry(
            QgsGeometry.fromWkt("LINESTRING(500000 0, 502000 0)")
        )
        f_s.setAttributes(["Sungai Mahakam"])
        sungai.dataProvider().addFeatures([f_s])
        sungai.updateExtents()

        kecamatan = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=kec:string", "kecamatan", "memory"
        )
        f_k = QgsFeature(kecamatan.fields())
        f_k.setGeometry(
            QgsGeometry.fromWkt(
                "POLYGON((500500 -1000, 501500 -1000, 501500 1000, 500500 1000, 500500 -1000))"
            )
        )
        f_k.setAttributes(["Kecamatan A"])
        kecamatan.dataProvider().addFeatures([f_k])
        kecamatan.updateExtents()

        self.project.addMapLayer(sungai)
        self.project.addMapLayer(kecamatan)

        self.journal.begin_task("Buffer 500m lalu clip")
        buf_res = self.registry.call(
            "run_algorithm",
            {
                "algorithm_id": "native:buffer",
                "parameters": {"INPUT": "sungai", "DISTANCE": 500},
                "output_name": "buffer_sungai",
            },
        )
        json.dumps(buf_res)
        self.assertEqual(len(buf_res["loaded_layers"]), 1)
        self.assertEqual(buf_res["loaded_layers"][0]["name"], "buffer_sungai")
        self.assertGreater(buf_res["loaded_layers"][0]["feature_count"], 0)

        clip_res = self.registry.call(
            "run_algorithm",
            {
                "algorithm_id": "native:clip",
                "parameters": {"INPUT": "buffer_sungai", "OVERLAY": "kecamatan"},
                "output_name": "sungai_terclip",
            },
        )
        json.dumps(clip_res)
        self.assertEqual(len(clip_res["loaded_layers"]), 1)
        self.assertEqual(clip_res["loaded_layers"][0]["name"], "sungai_terclip")
        self.assertGreater(clip_res["loaded_layers"][0]["feature_count"], 0)

        self.assertEqual(len(self.project.mapLayersByName("buffer_sungai")), 1)
        self.assertEqual(len(self.project.mapLayersByName("sungai_terclip")), 1)

        count, errors = self.journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(errors, [])
        self.assertEqual(len(self.project.mapLayersByName("buffer_sungai")), 0)
        self.assertEqual(len(self.project.mapLayersByName("sungai_terclip")), 0)


if __name__ == "__main__":
    unittest.main()
