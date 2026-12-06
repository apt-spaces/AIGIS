"""Unit tests for AIGIS v1.1 UI/UX upgrades and bug fixes."""

import os
import tempfile
import unittest

from qgis.PyQt.QtWidgets import QApplication, QSizePolicy, QWidget
from qgis.core import QgsApplication

from aigis.bridge.acp_client import AcpClient
from aigis.connectors.basemaps import add_xyz_layer
from aigis.connectors.overpass import overpass_json_to_geojson
from aigis.storage.settings import AigisConfig
from aigis.ui.dock import AigisDock
from aigis.ui.image_card import ImagePreviewCard
from aigis.ui.message_card import MessageCard
from aigis.ui.permission_card import PermissionCard
from aigis.ui.step_card import StepCard
from aigis.ui.theme import is_dark


class V11PolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def test_basemap_uri_preserves_scheme_and_placeholders(self):
        url = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        layer = add_xyz_layer(url, "Test Esri", zmin=0, zmax=19, at_bottom=False)
        try:
            src = layer.source()
            self.assertIn("https://server.arcgisonline.com/", src)
            self.assertNotIn("https%3A%2F%2F", src)
        finally:
            from qgis.core import QgsProject

            QgsProject.instance().removeMapLayer(layer.id())

    def test_overpass_handles_skel_and_out_geom(self):
        skel_data = {
            "elements": [
                {"type": "node", "id": 1, "lat": 3.66, "lon": 117.52},
                {"type": "node", "id": 2, "lat": 3.66, "lon": 117.53},
                {"type": "node", "id": 3, "lat": 3.67, "lon": 117.53},
                {"type": "node", "id": 4, "lat": 3.67, "lon": 117.52},
                {
                    "type": "way",
                    "id": 10,
                    "nodes": [1, 2, 3, 4, 1],
                    "tags": {"building": "yes"},
                },
            ]
        }
        res = overpass_json_to_geojson(skel_data)
        self.assertEqual(len(res["points"]["features"]), 0)
        self.assertEqual(len(res["polygons"]["features"]), 1)

        geom_data = {
            "elements": [
                {
                    "type": "way",
                    "id": 20,
                    "geometry": [
                        {"lat": 3.66, "lon": 117.52},
                        {"lat": 3.67, "lon": 117.53},
                    ],
                    "tags": {"highway": "residential"},
                }
            ]
        }
        res2 = overpass_json_to_geojson(geom_data)
        self.assertEqual(len(res2["lines"]["features"]), 1)

    def test_config_defaults_and_theme_override(self):
        cfg = AigisConfig()
        self.assertEqual(cfg.ui_language, "en")
        self.assertEqual(cfg.ui_theme, "auto")
        w = QWidget()
        self.assertTrue(is_dark(w, theme_override="dark"))
        self.assertFalse(is_dark(w, theme_override="light"))

    def test_acp_models_updated_and_set_model(self):
        client = AcpClient()
        captured = []
        client.modelsUpdated.connect(lambda models, cur: captured.append((models, cur)))
        client._pending_methods[1] = "session/new"
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "sessionId": "s1",
                    "models": {
                        "currentModelId": "gemini-4-neon",
                        "availableModels": [
                            {"modelId": "gemini-4-neon", "name": "Gemini 4 Neon"},
                            {"modelId": "claude-sonnet", "name": "Claude Sonnet"},
                        ],
                    },
                    "configOptions": [
                        {
                            "id": "model",
                            "category": "model",
                            "currentValue": "gemini-4-neon",
                        }
                    ],
                },
            }
        )
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][1], "gemini-4-neon")
        self.assertEqual(len(captured[0][0]), 2)

        sent = []
        client._send_json = lambda payload: sent.append(payload)
        client.is_running  # smoke access
        # Force active process check bypass via direct _send_request test
        client._pending_model_id = "claude-sonnet"
        client._pending_model_fallback = "claude-sonnet"
        client._pending_methods[2] = "session/set_config_option"
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "error": {"code": -32601, "message": "Method not found"},
            }
        )
        self.assertTrue(
            any(m.get("method") == "session/set_model" for m in sent)
        )

    def test_ui_cards_ignored_horizontal_and_restyle(self):
        _ = QApplication.instance()
        step = StepCard("A" * 200, detail="detail")
        perm = PermissionCard(1, "B" * 200, [{"optionId": "allow", "kind": "allow_once"}])
        msg = MessageCard("assistant", "Hello **AIGIS**")
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_png = tf.name
        try:
            img = ImagePreviewCard(tmp_png)
            for card in (step, perm, msg, img):
                self.assertEqual(
                    card.sizePolicy().horizontalPolicy(),
                    QSizePolicy.Policy.Ignored,
                )
                card.restyle()
        finally:
            if os.path.exists(tmp_png):
                os.remove(tmp_png)

    def test_v12_auto_theme_ignores_dark_widget_stylesheet(self):
        w = QWidget()
        w.setStyleSheet("background-color: #14171C; color: #FFFFFF;")
        # Under headless test QApplication palette (light), auto follows app palette
        from qgis.PyQt.QtGui import QPalette

        app_light = QApplication.instance().palette().color(QPalette.ColorRole.Window).lightness() < 128
        self.assertEqual(is_dark(w, theme_override="auto"), app_light)

    def test_v12_dock_modern_ui_models_and_new_chat(self):
        dock = AigisDock()
        try:
            self.assertIsNotNone(dock._welcome_widget)
            self.assertTrue(dock.stop_button.isHidden())
            self.assertFalse(dock.send_button.isHidden())

            models = [
                {"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"},
                {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5"},
            ]
            dock._on_models_updated(models, "gemini-4-neon")
            # Prefix match should avoid adding duplicate raw 'gemini-4-neon'
            self.assertEqual(dock.model_combo.count(), 2)
            self.assertEqual(dock.model_combo.currentData(), "gemini-4-neon-high")
            self.assertTrue(dock.model_combo.isEnabled())

            dock._on_status_changed("busy")
            self.assertTrue(dock.stop_button.isEnabled())
            self.assertFalse(dock.stop_button.isHidden())
            self.assertTrue(dock.send_button.isHidden())

            dock._on_status_changed("ready")
            self.assertTrue(dock.stop_button.isHidden())
            self.assertFalse(dock.send_button.isHidden())

            dock._on_new_chat()
            # New Chat must preserve populated model dropdown
            self.assertEqual(dock.model_combo.count(), 2)
            self.assertTrue(dock.model_combo.isEnabled())
            self.assertIsNotNone(dock._welcome_widget)
        finally:
            dock.deleteLater()


if __name__ == "__main__":
    unittest.main()
