"""Headless QGIS integration tests for guarded PyQGIS script execution."""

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

from aigis.scripting.executor import register_script_executor_tools  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolError, ToolRegistry, ToolRisk  # noqa: E402


class TestScripting(unittest.TestCase):
    """Verify guarded script execution, traceback capture, AST block, and undo."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        register_script_executor_tools(self.registry, get_iface(), self.journal)

    def tearDown(self):
        self.project.removeAllMapLayers()

    def test_script_risk_and_execution_with_undo(self):
        spec = self.registry.get("run_pyqgis_script")
        self.assertEqual(spec.risk, ToolRisk.CODE)

        self.journal.begin_task("PyQGIS script")
        res = self.registry.call(
            "run_pyqgis_script",
            {
                "code": (
                    "lyr = QgsVectorLayer('Point?crs=EPSG:4326', 'script_pts', 'memory')\n"
                    "QgsProject.instance().addMapLayer(lyr)\n"
                    "print('created', lyr.name())\n"
                    "result = {'name': lyr.name()}\n"
                )
            },
        )
        self.assertTrue(res["ok"])
        self.assertIn("created script_pts", res["stdout"])
        self.assertEqual(res["result"], {"name": "script_pts"})
        self.assertEqual(len(self.project.mapLayersByName("script_pts")), 1)

        count, _errs = self.journal.undo_task()
        self.assertEqual(count, 1)
        self.assertEqual(len(self.project.mapLayersByName("script_pts")), 0)

    def test_runtime_error_returns_traceback_for_self_correction(self):
        res = self.registry.call(
            "run_pyqgis_script",
            {"code": "x = 1 / 0\n"},
        )
        self.assertFalse(res["ok"])
        self.assertIn("ZeroDivisionError", res["traceback"])

    def test_banned_code_raises_tool_error(self):
        with self.assertRaises(ToolError):
            self.registry.call(
                "run_pyqgis_script",
                {"code": "import subprocess\nsubprocess.run(['echo', 'hi'])"},
            )


if __name__ == "__main__":
    unittest.main()
