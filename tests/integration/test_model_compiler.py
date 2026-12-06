"""Headless QGIS integration tests for Processing workflow -> .model3 compiler."""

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
    QgsProcessingModelAlgorithm,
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

import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

if not QgsApplication.processingRegistry().algorithms():
    Processing.initialize()

from aigis.scripting.model_compiler import register_model_compiler_tools  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.processing_tools import register_processing_tools  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestModelCompiler(unittest.TestCase):
    """Verify buffer -> clip workflow compiles to .model3 and runs on new inputs."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        self.controller = register_processing_tools(
            self.registry, get_iface(), self.journal
        )
        register_model_compiler_tools(
            self.registry, self.journal, self.controller
        )

    def tearDown(self):
        self.project.removeAllMapLayers()

    def test_compile_and_rerun_buffer_clip_model(self):
        sungai = QgsVectorLayer(
            "LineString?crs=EPSG:32650&field=nama:string", "sungai", "memory"
        )
        fs = QgsFeature(sungai.fields())
        fs.setGeometry(QgsGeometry.fromWkt("LINESTRING(500000 0, 502000 0)"))
        fs.setAttributes(["S1"])
        sungai.dataProvider().addFeatures([fs])

        kecamatan = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=kec:string", "kecamatan", "memory"
        )
        fk = QgsFeature(kecamatan.fields())
        fk.setGeometry(
            QgsGeometry.fromWkt(
                "POLYGON((500500 -1000, 501500 -1000, 501500 1000, 500500 1000, 500500 -1000))"
            )
        )
        fk.setAttributes(["K1"])
        kecamatan.dataProvider().addFeatures([fk])

        self.project.addMapLayer(sungai)
        self.project.addMapLayer(kecamatan)

        self.journal.begin_task("Buffer Clip Model")
        self.registry.call(
            "run_algorithm",
            {
                "algorithm_id": "native:buffer",
                "parameters": {"INPUT": "sungai", "DISTANCE": 500},
                "output_name": "buf_s",
            },
        )
        self.registry.call(
            "run_algorithm",
            {
                "algorithm_id": "native:clip",
                "parameters": {"INPUT": "buf_s", "OVERLAY": "kecamatan"},
                "output_name": "clip_s",
            },
        )

        exp_res = self.registry.call(
            "export_processing_model", {"name": "Buffer_Clip_Test"}
        )
        model_path = exp_res["model_path"]
        self.assertTrue(os.path.isfile(model_path))
        self.assertEqual(exp_res["step_count"], 2)

        # Reload .model3 and execute on different layers
        loaded_model = QgsProcessingModelAlgorithm()
        self.assertTrue(loaded_model.fromFile(model_path))

        sungai2 = QgsVectorLayer(
            "LineString?crs=EPSG:32650&field=nama:string", "sungai2", "memory"
        )
        fs2 = QgsFeature(sungai2.fields())
        fs2.setGeometry(QgsGeometry.fromWkt("LINESTRING(500200 100, 501800 100)"))
        fs2.setAttributes(["S2"])
        sungai2.dataProvider().addFeatures([fs2])

        param_names = [p.name() for p in loaded_model.parameterDefinitions()]
        run_params = {
            param_names[0]: sungai2,
            param_names[1]: kecamatan,
        }
        for p in loaded_model.parameterDefinitions():
            if p.isDestination():
                run_params[p.name()] = "TEMPORARY_OUTPUT"

        out = processing.run(loaded_model, run_params)
        out_layer = next(
            (v for v in out.values() if hasattr(v, "featureCount")), None
        )
        self.assertIsNotNone(out_layer)
        self.assertGreater(out_layer.featureCount(), 0)

        # Undo removes model file too
        self.journal.undo_task()
        self.assertFalse(os.path.exists(model_path))


if __name__ == "__main__":
    unittest.main()
