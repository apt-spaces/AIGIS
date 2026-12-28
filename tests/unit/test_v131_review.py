"""Unit tests for AIGIS v1.3.1 REVIEW.docx UI/UX fixes."""

import os
import tempfile
import unittest

from qgis.core import QgsApplication

from aigis.agent.prompts import build_system_prompt
from aigis.storage.history import HistoryStore
from aigis.storage.settings import (
    AigisConfig,
    load_cached_models,
    model_cache_key,
    save_cached_models,
)
from aigis.ui.dock import AigisDock
from aigis.ui.history_dialog import HistoryDialog
from aigis.ui.message_card import MessageCard
from aigis.ui.theme import menu_stylesheet


class V131ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def test_menu_stylesheet_high_contrast_both_themes(self):
        light_qss = menu_stylesheet(False)
        dark_qss = menu_stylesheet(True)
        self.assertIn("QMenu::item", light_qss)
        self.assertIn("QMenu::item", dark_qss)
        self.assertIn("color: #0B172A", light_qss)
        self.assertIn("color: #F0F6FC", dark_qss)

    def test_icon_only_message_actions_and_quote_button(self):
        user_card = MessageCard("user", "Hello world")
        ai_card = MessageCard("assistant", "Hi **there**")
        try:
            self.assertEqual(len(user_card._action_buttons), 5)
            for _kind, btn in user_card._action_buttons:
                self.assertEqual(btn.text(), "")
                self.assertFalse(btn.icon().isNull())
            self.assertEqual(len(ai_card._action_buttons), 2)
            self.assertEqual(
                [k for k, _b in ai_card._action_buttons],
                ["quote", "copy"],
            )
            for _kind, btn in ai_card._action_buttons:
                self.assertEqual(btn.text(), "")
                self.assertFalse(btn.icon().isNull())
        finally:
            user_card.deleteLater()
            ai_card.deleteLater()

    def test_jump_button_unread_state_on_scroll_up_and_new_message(self):
        dock = AigisDock()
        try:
            dock._user_scrolled_up = True
            dock._on_message_chunk("New response chunk")
            self.assertFalse(dock.jump_bottom_button.isHidden())
            self.assertTrue(dock._has_unread_below)
            self.assertEqual(dock.jump_bottom_button.property("unread"), "true")

            dock._jump_to_latest()
            self.assertFalse(dock._user_scrolled_up)
            self.assertFalse(dock._has_unread_below)
            self.assertTrue(dock.jump_bottom_button.isHidden())
        finally:
            dock.deleteLater()

    def test_per_cli_model_cache_isolation(self):
        k_agy = model_cache_key(
            AigisConfig(backend="acp", acp_preset="Antigravity (agy acp)")
        )
        k_claude = model_cache_key(
            AigisConfig(backend="acp", acp_preset="Claude Code (ACP adapter)")
        )
        self.assertNotEqual(k_agy, k_claude)
        save_cached_models([{"id": "g4n", "name": "Gemini 4 Neon"}], "g4n", k_agy)
        save_cached_models([{"id": "claude-sonnet", "name": "Claude Sonnet"}], "claude-sonnet", k_claude)

        m1, c1 = load_cached_models(k_agy)
        m2, c2 = load_cached_models(k_claude)
        self.assertEqual(c1, "g4n")
        self.assertEqual(m1[0]["id"], "g4n")
        self.assertEqual(c2, "claude-sonnet")
        self.assertEqual(m2[0]["id"], "claude-sonnet")

    def test_history_dialog_multi_select_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(os.path.join(tmp, "h.db"))
            s1 = store.new_session("First session", "acp")
            s2 = store.new_session("Second session", "acp")
            s3 = store.new_session("Third session", "byok")
            store.add_message(s1, "user", "One")
            store.add_message(s2, "user", "Two")
            store.add_message(s3, "user", "Three")

            dlg = HistoryDialog(store)
            try:
                self.assertEqual(dlg.session_list.count(), 3)
                dlg.session_list.clearSelection()
                dlg.session_list.item(0).setSelected(True)
                dlg.session_list.item(1).setSelected(True)
                dlg._on_selection_changed()
                self.assertIn("2", dlg.delete_btn.text())

                dlg._on_delete()
                self.assertEqual(dlg.session_list.count(), 1)
                self.assertEqual(len(store.list_sessions()), 1)
            finally:
                dlg.deleteLater()

    def test_concise_response_style_prompt(self):
        normal = build_system_prompt("normal")
        concise = build_system_prompt("concise")
        self.assertNotIn("caveman", normal.lower())
        self.assertIn("caveman", concise.lower())

    def test_vectorcraft_ui_assets_and_brand_logo(self):
        from qgis.PyQt.QtSvg import QSvgRenderer
        from aigis.ui.icons import brand_icon, brand_pixmap, svg_icon

        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        icons_dir = os.path.join(repo_root, "aigis", "icons")
        ui_dir = os.path.join(icons_dir, "ui")
        expected = [
            "send", "stop", "attach", "plus", "history", "refresh", "settings",
            "undo", "copy", "check", "edit", "retry", "arrow_down",
            "chevron_right", "chevron_down", "close", "quote", "trash",
            "step_ok", "step_err", "step_run",
        ]
        for name in expected:
            svg_file = os.path.join(ui_dir, f"{name}.svg")
            self.assertTrue(os.path.isfile(svg_file), f"Missing VectorCraft SVG: {name}.svg")
            self.assertFalse(svg_icon(name, "#2563EB", 16).isNull(), f"Null QIcon: {name}")

        logo_svg = os.path.join(icons_dir, "aigis.svg")
        self.assertTrue(os.path.isfile(logo_svg))
        self.assertTrue(QSvgRenderer(logo_svg).isValid())
        self.assertFalse(brand_icon().isNull())
        self.assertFalse(brand_pixmap(24).isNull())


if __name__ == "__main__":
    unittest.main()
