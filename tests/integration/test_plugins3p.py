"""Headless QGIS integration tests for M9 third-party plugin tools."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.PyQt.QtWidgets import QAction, QMenu  # noqa: E402
from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import QgsProject  # noqa: E402

APP = start_app()

from aigis.plugins3p import register_plugin3p_tools  # noqa: E402
from aigis.plugins3p.adapters import qms as qms_mod  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestPlugins3p(unittest.TestCase):
    """Verify plugin detection, suggestions, QMS fixture adapter, and QAction trigger."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()

        self.iface = get_iface()
        self.fake_menu = QMenu("Plugins")
        self.triggered = []
        act = QAction("Export &Web Map", self.fake_menu)
        act.triggered.connect(lambda: self.triggered.append("Export Web Map"))
        self.fake_menu.addAction(act)
        self.iface.pluginMenu = lambda: self.fake_menu

        register_plugin3p_tools(self.registry, self.iface, self.journal)
        self.tmpdir = tempfile.TemporaryDirectory()
        self._orig_extra = list(qms_mod.EXTRA_QMS_DIRS)

    def tearDown(self):
        qms_mod.EXTRA_QMS_DIRS[:] = self._orig_extra
        self.project.removeAllMapLayers()
        self.fake_menu.deleteLater()
        self.tmpdir.cleanup()

    def test_list_and_suggest_plugins(self):
        res = self.registry.call("list_plugins", {})
        self.assertIn("plugins", res)
        self.assertIn("processing_providers", res)

        sug = self.registry.call("suggest_plugin", {"need": "isochrone routing"})
        names = [s["plugin"] for s in sug["suggestions"]]
        self.assertIn("ORS Tools", names)

    def test_qms_fixture_search_add_and_undo(self):
        svc1 = os.path.join(self.tmpdir.name, "osm_qms")
        svc2 = os.path.join(self.tmpdir.name, "carto_qms")
        os.makedirs(svc1)
        os.makedirs(svc2)
        with open(os.path.join(svc1, "metadata.ini"), "w", encoding="utf-8") as fh:
            fh.write(
                "[general]\nid = qms_osm\nalias = QMS OSM Fixture\n"
                "[tms]\nurl = https://tile.openstreetmap.org/{z}/{x}/{y}.png\nzmin = 0\nzmax = 19\n"
            )
        with open(os.path.join(svc2, "metadata.ini"), "w", encoding="utf-8") as fh:
            fh.write(
                "[general]\nid = qms_carto\nalias = QMS Carto Fixture\n"
                "[tms]\nurl = https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png\nzmin = 0\nzmax = 19\n"
            )

        qms_mod.EXTRA_QMS_DIRS.append(self.tmpdir.name)
        found = self.registry.call("qms_search_services", {"query": "OSM"})
        self.assertEqual(found["count"], 1)
        self.assertEqual(found["services"][0]["id"], "qms_osm")

        self.journal.begin_task("QMS")
        added = self.registry.call("qms_add_service", {"id": "qms_osm"})
        self.assertEqual(added["name"], "QMS OSM Fixture")
        self.assertEqual(len(self.project.mapLayersByName("QMS OSM Fixture")), 1)

        self.journal.undo_task()
        self.assertEqual(len(self.project.mapLayersByName("QMS OSM Fixture")), 0)

    def test_list_and_trigger_plugin_action(self):
        listed = self.registry.call("list_plugin_actions", {})
        self.assertTrue(any("Export Web Map" in a for a in listed["actions"]))

        res = self.registry.call(
            "trigger_plugin_action", {"action_text": "Export Web Map"}
        )
        self.assertIn("Export Web Map", res["triggered"])
        self.assertEqual(self.triggered, ["Export Web Map"])


if __name__ == "__main__":
    unittest.main()
