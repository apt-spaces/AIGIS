"""Unit tests for AIGIS v1.3.0 UI/UX polish, 13 languages, and interactive history."""

import os
import tempfile
import unittest

from qgis.core import QgsApplication

from aigis.i18n.translator import SUPPORTED_LANGUAGES, JsonTranslator, resolve_language
from aigis.storage.history import HistoryStore
from aigis.ui.dock import AigisDock, group_models_by_effort
from aigis.ui.history_dialog import HistoryDialog
from aigis.ui.permission_card import PermissionCard


class V13FinalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def test_all_13_languages_load_cleanly(self):
        self.assertEqual(len(SUPPORTED_LANGUAGES), 13)
        for code, _label in SUPPORTED_LANGUAGES:
            self.assertEqual(resolve_language(code), code)
            if code != "en":
                tr = JsonTranslator(lang_code=code)
                self.assertTrue(os.path.isfile(tr._path), f"Missing i18n file for {code}")
                self.assertGreater(len(tr._map), 10)

    def test_model_effort_grouping(self):
        models = [
            {"id": "g4n-low", "name": "Gemini 4 Neon (Low)"},
            {"id": "g4n-high", "name": "Gemini 4 Neon (High)"},
            {"id": "g4n-xhigh", "name": "Gemini 4 Neon (XHigh)"},
            {"id": "custom", "name": "Ollama Llama3"},
        ]
        grouped = group_models_by_effort(models)
        self.assertEqual(len(grouped), 2)
        self.assertEqual(grouped[0][0], "Gemini 4 Neon")
        self.assertEqual([e["effort"] for e in grouped[0][1]], ["Low", "High", "Extra High"])
        self.assertEqual(grouped[1][0], "Ollama Llama3")

    def test_dock_1line_input_jump_button_and_history_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(os.path.join(tmp, "h.db"))
            sid = store.new_session("Test Session", "acp")
            store.add_message(sid, "user", "Hello AIGIS")
            store.add_message(sid, "assistant", "Hi there!")

            dock = AigisDock()
            dock._history = store
            try:
                self.assertEqual(dock.input.height(), 30)
                self.assertTrue(dock.jump_bottom_button.isHidden())
                self.assertFalse(hasattr(dock, "mini_cancel_button"))

                dock.load_history_session(sid)
                self.assertEqual(dock._history_session_id, sid)
                self.assertIsNone(dock._welcome_widget)

                hdlg = HistoryDialog(store)
                self.assertTrue(hdlg.open_btn.isEnabled())
                hdlg._on_open_clicked()
                self.assertEqual(hdlg.selected_session_id, sid)
                hdlg.deleteLater()
            finally:
                dock.deleteLater()

    def test_permission_card_shrinks_on_lock(self):
        perm = PermissionCard(
            1,
            "remove_layer",
            [{"optionId": "allow", "kind": "allow_once"}],
            detail='{"layer": "x"}',
        )
        self.assertFalse(perm.detail_view.isHidden())
        perm._on_approve()
        self.assertTrue(perm.detail_view.isHidden())
        self.assertTrue(perm._btn_row_widget.isHidden())
        perm.deleteLater()


if __name__ == "__main__":
    unittest.main()
