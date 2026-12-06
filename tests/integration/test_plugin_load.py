"""Headless QGIS integration tests for plugin loading and dock widget."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402

APP = start_app()

from aigis import classFactory  # noqa: E402
from aigis.ui.dock import AigisDock  # noqa: E402


class TestPluginLoad(unittest.TestCase):
    """Verify plugin classFactory, initGui, unload, and dock state."""

    def test_plugin_lifecycle(self):
        iface = get_iface()
        plugin = classFactory(iface)
        plugin.initGui()

        self.assertIsInstance(plugin.dock, AigisDock)
        self.assertIsNotNone(plugin.action)
        self.assertIsNotNone(plugin.journal)
        self.assertIsNotNone(plugin.executor)
        self.assertIsNotNone(plugin.mcp_server)
        self.assertTrue(plugin.mcp_server.is_listening)
        self.assertIsNotNone(plugin.backend)
        self.assertIsNotNone(plugin.history_store)

        plugin.unload()
        self.assertIsNone(plugin.dock)
        self.assertIsNone(plugin.action)
        self.assertIsNone(plugin.journal)
        self.assertIsNone(plugin.executor)
        self.assertIsNone(plugin.mcp_server)
        self.assertIsNone(plugin.backend)
        self.assertIsNone(plugin.history_store)

    def test_dock_initial_state(self):
        dock = AigisDock()
        self.assertEqual(dock.objectName(), "AigisDock")
        self.assertTrue(dock.send_button.isEnabled())
        self.assertFalse(dock.stop_button.isEnabled())
        self.assertFalse(dock.undo_button.isEnabled())
        self.assertTrue(dock.attach_button.isEnabled())
        self.assertTrue(dock.settings_button.isEnabled())
        self.assertTrue(dock.history_button.isEnabled())
        dock.deleteLater()


if __name__ == "__main__":
    unittest.main()
