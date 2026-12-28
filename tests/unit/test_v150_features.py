"""Comprehensive unit and UI tests for AIGIS v1.5.0 features (Phases 1-4)."""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtWidgets import QApplication, QMainWindow
from qgis.core import QgsApplication, QgsSettings

from aigis.agent.prompts import build_system_prompt
from aigis.i18n import JsonTranslator, SUPPORTED_LANGUAGES
from aigis.plugin import AigisPlugin
from aigis.storage.context_limits import (
    context_usage_level,
    format_token_count,
    get_context_limit,
)
from aigis.storage.history import HistoryStore
from aigis.storage.memory_store import MEMORY_LEARNING_INSTRUCTION, MemoryStore
from aigis.storage.secrets import clear_all_api_keys
from aigis.tools.core_mutate import _aigis_data_dir
from aigis.tools.memory_tools import register_memory_tools
from aigis.tools.registry import ToolRegistry, ToolRisk
from aigis.ui.bug_report import build_issue_url, collect_debug_info
from aigis.ui.dock import AigisDock, build_mention_candidates
from aigis.ui.history_dialog import HistoryDialog
from aigis.ui.image_preview_dialog import ClickableLabel, ImagePreviewDialog
from aigis.ui.layout_dock import AigisLayoutDock, describe_layout_context
from aigis.ui.message_card import MessageCard
from aigis.ui.settings_dialog import HELP_TOPICS, SettingsDialog
from aigis.ui.theme import card_colors, dialog_stylesheet


class _FakeBackend:
    status = "ready"
    is_running = True

    def __init__(self):
        self.handoff_text = ""
        self.compacted_with = None

    def set_handoff_context(self, text: str) -> None:
        self.handoff_text = text

    def compact_context(self, summary: str = "") -> bool:
        self.compacted_with = summary
        return True

    def stop(self) -> None:
        pass


class _FakeLayer:
    def __init__(self, lid: str, name: str, selected: int = 0):
        self._id = lid
        self._name = name
        self._selected = selected

    def id(self) -> str:
        return self._id

    def name(self) -> str:
        return self._name

    def selectedFeatureCount(self) -> int:
        return self._selected


def _make_sample_png(path: str) -> str:
    img = QImage(160, 120, QImage.Format.Format_ARGB32)
    img.fill(QColor("#2563EB"))
    img.save(path, "PNG")
    return path


class V150FeaturesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def setUp(self):
        s = QgsSettings()
        s.beginGroup("aigis")
        s.remove("")
        s.endGroup()
        clear_all_api_keys()

    def tearDown(self):
        s = QgsSettings()
        s.beginGroup("aigis")
        s.remove("")
        s.endGroup()
        clear_all_api_keys()

    # ------------------------------------------------------------------
    # Fase 1: Dock toggle loop, shortcut removal, temp data dir
    # ------------------------------------------------------------------
    def test_fase1_toggle_dock_blocks_visibility_loop_and_no_ctrl_alt_g(self):
        win = QMainWindow()
        iface = MagicMock()
        iface.mainWindow.return_value = win

        plugin = AigisPlugin(iface)
        dock = AigisDock(win)
        plugin.dock = dock

        from qgis.PyQt.QtWidgets import QAction

        act = QAction("AIGIS", win)
        act.setCheckable(True)
        plugin.action = act

        triggered_calls = []
        act.triggered.connect(lambda checked: triggered_calls.append(checked))
        act.triggered.connect(plugin._toggle_dock)
        dock.visibilityChanged.connect(plugin._on_dock_visibility_changed)

        # Simulate dock visibility change -> must block action signals so triggered does not fire
        plugin._on_dock_visibility_changed(True)
        self.assertTrue(act.isChecked())
        self.assertEqual(triggered_calls, [])

        plugin._on_dock_visibility_changed(False)
        self.assertFalse(act.isChecked())
        self.assertEqual(triggered_calls, [])

        # _toggle_dock shows/hides dock cleanly
        plugin._toggle_dock(True)
        self.assertFalse(dock.isHidden())
        plugin._toggle_dock(False)
        self.assertTrue(dock.isHidden())

        # Verify Ctrl+Alt+G is not registered anywhere in plugin.py
        plugin_src = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "aigis",
            "plugin.py",
        )
        with open(plugin_src, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("Ctrl+Alt+G", src)

        dock.close()
        dock.deleteLater()
        win.deleteLater()

    def test_fase1_aigis_data_dir_in_system_temp(self):
        data_dir = _aigis_data_dir()
        self.assertTrue(os.path.isdir(data_dir))
        temp_root = os.path.abspath(tempfile.gettempdir())
        self.assertTrue(
            os.path.abspath(data_dir).startswith(temp_root),
            f"Expected {data_dir} to be inside {temp_root}",
        )

    # ------------------------------------------------------------------
    # Fase 2: i18n, retranslate_ui, composer min height, Dark theme
    # ------------------------------------------------------------------
    def test_fase2_json_translator_never_returns_empty_and_13_languages_complete(self):
        self.assertEqual(len(SUPPORTED_LANGUAGES), 13)
        i18n_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "aigis",
            "i18n",
        )
        for code, _label in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            path = os.path.join(i18n_dir, f"{code}.json")
            self.assertTrue(os.path.isfile(path), f"Missing translation file: {path}")
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertIsInstance(data, dict)
            for k, v in data.items():
                self.assertTrue(str(v).strip(), f"Empty translation in {code}.json for {k!r}")

            tr = JsonTranslator(lang_code=code)
            # Never return "" on OK/Cancel or missing/empty keys
            ok_val = tr.translate("QDialogButtonBox", "OK")
            cancel_val = tr.translate("QDialogButtonBox", "Cancel")
            self.assertNotEqual(ok_val, "")
            self.assertNotEqual(cancel_val, "")
            self.assertIsNone(tr.translate("AigisDock", "__missing_key_v150__"))
            self.assertIsNone(tr.translate("AigisDock", ""))

    def test_fase2_dock_retranslate_welcome_composer_height_and_dark_theme(self):
        s = QgsSettings()
        s.setValue("aigis/ui_theme", "dark")
        s.setValue("aigis/ui_language", "id")

        app = QApplication.instance()
        translator = JsonTranslator(lang_code="id", parent=app)
        app.installTranslator(translator)
        try:
            dock = AigisDock()
            dock.resize(420, 680)
            dock.retranslate_ui()
            dock.apply_theme()

            self.assertGreaterEqual(dock.input.height(), 34)
            self.assertIsNotNone(dock._welcome_widget)
            self.assertIsNotNone(dock._welcome_sub)
            self.assertTrue(dock._welcome_sub.text().strip())
            self.assertEqual(len(dock._welcome_chips), 0)

            # Dark theme stylesheets in theme.py, SettingsDialog, HistoryDialog
            dark_surface = card_colors(True)["ui"]["surface"]
            dark_css = dialog_stylesheet(True, "AigisSettingsDialog")
            self.assertIn(dark_surface, dark_css)
            self.assertIn("QTabBar::tab:selected", dark_css)

            sdlg = SettingsDialog()
            sdlg.theme_combo.setCurrentIndex(sdlg.theme_combo.findData("dark"))
            sdlg.apply_theme()
            self.assertIn(dark_surface, sdlg.styleSheet())
            sdlg.close()
            sdlg.deleteLater()

            with tempfile.TemporaryDirectory() as tmp:
                store = HistoryStore(os.path.join(tmp, "h.db"))
                hdlg = HistoryDialog(store)
                self.assertIn(dark_surface, hdlg.styleSheet())
                hdlg.close()
                hdlg.deleteLater()

            dock.close()
            dock.deleteLater()
        finally:
            app.removeTranslator(translator)

    # ------------------------------------------------------------------
    # Fase 3: Help accordion, @mention, Bug Report, Layout Dock, Image Preview
    # ------------------------------------------------------------------
    def test_fase3_help_tab_8_collapsible_topics_closed_by_default_and_13_langs(self):
        self.assertEqual(len(HELP_TOPICS), 8)
        sdlg = SettingsDialog()
        self.assertEqual(len(sdlg.help_topics), 8)
        for btn, body in sdlg.help_topics:
            self.assertFalse(btn.isChecked())
            self.assertTrue(body.isHidden())

        # Expand topic 0
        sdlg.help_topics[0][0].setChecked(True)
        self.assertFalse(sdlg.help_topics[0][1].isHidden())
        sdlg.help_topics[0][0].setChecked(False)
        self.assertTrue(sdlg.help_topics[0][1].isHidden())
        sdlg.close()
        sdlg.deleteLater()

        # Verify all 12 non-en JSON files translate all 8 Help topic titles
        i18n_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "aigis",
            "i18n",
        )
        for code, _ in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            with open(os.path.join(i18n_dir, f"{code}.json"), "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for title, items in HELP_TOPICS:
                self.assertIn(title, data, f"Missing help title {title!r} in {code}.json")
                for item in items:
                    self.assertIn(item, data, f"Missing help item in {code}.json")

    def test_fase3_mention_layer_autocomplete_and_tags(self):
        layers = [
            _FakeLayer("l1", "roads", selected=0),
            _FakeLayer("l2", "parcels_2025", selected=4),
            _FakeLayer("l3", "Admin Boundary", selected=2),
        ]
        cands = build_mention_candidates(layers, active_layer_id="l2", query="")
        self.assertEqual(cands[0]["name"], "parcels_2025")
        self.assertTrue(cands[0]["active"])
        self.assertEqual(cands[0]["selected"], 4)

        dock = AigisDock()
        dock.resize(420, 680)
        with patch.object(
            dock, "_loaded_layers_snapshot", return_value=(layers, "l2")
        ):
            dock.input.setPlainText("Check @")
            cursor = dock.input.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            dock.input.setTextCursor(cursor)
            dock._update_mention_popup()

            self.assertEqual(dock.mention_popup.count(), 3)
            first_text = dock.mention_popup.item(0).text()
            self.assertIn("parcels_2025", first_text)
            self.assertIn("active", first_text)
            self.assertIn("4 selected", first_text)

            # Insert item with space -> quoted @"Admin Boundary"
            admin_item = next(
                dock.mention_popup.item(i)
                for i in range(dock.mention_popup.count())
                if "Admin Boundary" in dock.mention_popup.item(i).text()
            )
            self.assertTrue(dock._insert_mention_item(admin_item))
            self.assertIn('@"Admin Boundary" ', dock.input.toPlainText())

            notes = dock._extract_mentioned_layer_notes(dock.input.toPlainText())
            self.assertIn("Admin Boundary", notes)
            self.assertIn("2 selected", notes)

        dock.close()
        dock.deleteLater()

    def test_fase3_report_bug_and_copy_debug_info_sanitized(self):
        raw_err = (
            "Auth failed for sk-proj-abc12345678901234567890 "
            "and AIzaSyDummySecretKey123456789012345 "
            "Bearer ghp_1234567890abcdef1234567890abcdef1234 "
            r"at C:\Users\Alice\Documents\secret.gpkg"
        )
        info = collect_debug_info(backend_label="BYOK", last_error=raw_err)
        self.assertNotIn("sk-proj-abc12345678901234567890", info)
        self.assertNotIn("AIzaSyDummySecretKey123456789012345", info)
        self.assertNotIn("ghp_1234567890abcdef1234567890abcdef1234", info)
        self.assertNotIn("Alice", info)
        self.assertIn("AIGIS:", info)
        self.assertIn("QGIS:", info)

        url = build_issue_url(info)
        self.assertTrue(url.startswith("https://github.com/apt-spaces/AIGIS/issues/new?"))
        self.assertNotIn("Alice", url)

        dock = AigisDock()
        dock._last_error_text = raw_err
        dock._copy_debug_info()
        cb_text = QApplication.clipboard().text()
        self.assertNotIn("Alice", cb_text)
        self.assertNotIn("sk-proj-", cb_text)
        dock.close()
        dock.deleteLater()

    def test_fase3_print_layout_designer_dock_and_atlas_context(self):
        atlas = MagicMock()
        atlas.enabled.return_value = True
        cov = MagicMock()
        cov.name.return_value = "desa_poly"
        atlas.coverageLayer.return_value = cov
        atlas.count.return_value = 12
        atlas.currentFeatureNumber.return_value = 2

        layout_obj = MagicMock()
        layout_obj.name.return_value = "Peta_Desa_A3"
        layout_obj.atlas.return_value = atlas

        designer = MagicMock()
        designer.masterLayout.return_value = layout_obj
        designer.layout.return_value = layout_obj
        designer.window.return_value = QMainWindow()

        ctx = describe_layout_context(designer)
        self.assertIn("Peta_Desa_A3", ctx)
        self.assertIn("Atlas enabled", ctx)
        self.assertIn("desa_poly", ctx)
        self.assertIn("feature 3 of 12", ctx)

        win = QMainWindow()
        iface = MagicMock()
        iface.mainWindow.return_value = win
        plugin = AigisPlugin(iface)
        plugin.dock = AigisDock(win)
        plugin._on_designer_opened(designer)
        self.assertEqual(len(plugin._designer_hosts), 1)
        host = plugin._designer_hosts[0]["host"]
        self.assertIsInstance(host, AigisLayoutDock)

        # Borrow container to layout dock and reclaim
        plugin.dock.borrow_container_to(host, lambda: ctx)
        self.assertIs(plugin.dock._borrower, host)
        self.assertEqual(plugin.dock._context_provider(), ctx)
        plugin._on_designer_will_be_closed(designer)
        self.assertEqual(len(plugin._designer_hosts), 0)
        self.assertIsNone(plugin.dock._borrower)

        plugin.dock.close()
        plugin.dock.deleteLater()
        win.deleteLater()

    def test_fase3_clickable_chips_and_thumbnails_open_image_preview_dialog(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = _make_sample_png(os.path.join(tmp, "map_thumb.png"))

            dock = AigisDock()
            dock.stage_attachment(png)
            chips = dock.attachment_strip.findChildren(ClickableLabel)
            self.assertGreaterEqual(len(chips), 1)
            with patch.object(dock, "_open_image_preview") as mock_open:
                chips[0].clicked.emit()
                mock_open.assert_called_once_with(png)

            card = MessageCard(
                "user",
                "Check this map",
                attachments=[{"path": png, "kind": "image", "name": "map_thumb.png"}],
            )
            thumbs = card.findChildren(ClickableLabel)
            self.assertGreaterEqual(len(thumbs), 1)
            with patch.object(card, "_open_image_preview") as mock_card_open:
                thumbs[0].clicked.emit()
                mock_card_open.assert_called_once_with(png)

            dlg = ImagePreviewDialog(png)
            self.assertFalse(dlg.image_label.pixmap().isNull())
            self.assertEqual(dlg.windowTitle(), "map_thumb.png")
            self.assertTrue(dlg.open_external_btn.isEnabled())
            dlg.close()
            dlg.deleteLater()

            card.deleteLater()
            dock.close()
            dock.deleteLater()

    # ------------------------------------------------------------------
    # Fase 4: Multi-user memory, auto-learning, context limits & handoff
    # ------------------------------------------------------------------
    def test_fase4_multi_user_memory_store_and_qgis_settings_dir(self):
        default_store = MemoryStore()
        qgis_dir = os.path.abspath(
            QgsApplication.qgisSettingsDirPath() or os.path.expanduser("~")
        )
        self.assertTrue(default_store.base_dir.startswith(qgis_dir))

        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(base_dir=tmp)
            u1 = store.add_user("Aptana")
            u2 = store.add_user("Budi")
            self.assertEqual(len(store.list_users()), 2)
            self.assertEqual(store.active_user()["slug"], u1["slug"])

            self.assertTrue(store.set_active_user(u2["slug"]))
            self.assertEqual(store.active_user()["slug"], u2["slug"])
            self.assertTrue(os.path.isfile(store.memory_path(u2["slug"])))

            # Path traversal rejected
            self.assertFalse(store.set_active_user("../evil"))
            self.assertFalse(store.delete_user("../evil"))

            # Delete active user clears active selection
            self.assertTrue(store.delete_user(u2["slug"]))
            self.assertIsNone(store.active_user())

    def test_fase4_memory_prompt_injection_and_auto_learning_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MemoryStore(base_dir=tmp)
            u = store.add_user("Aptana")
            store.write_memory("# Memory: Aptana\n\n- Always use EPSG:32749.\n", u["slug"])

            reg = ToolRegistry()
            register_memory_tools(reg, store=store)
            spec = reg.get("update_user_memory")
            self.assertIsNotNone(spec)
            self.assertEqual(spec.risk, ToolRisk.READ)

            res = spec.handler({"note": "Export layouts to A3 PDF.", "category": "workflow"})
            self.assertTrue(res["ok"])
            self.assertTrue(res["saved"])
            self.assertIn("Export layouts to A3 PDF.", store.read_memory(u["slug"]))

            # Duplicate suppressed
            dup = spec.handler({"note": "Export layouts to A3 PDF.", "category": "workflow"})
            self.assertTrue(dup["duplicate"])

            # Prompt injection contains <user_memory> and auto-learning instruction
            prompt = build_system_prompt(memory_section=store.build_prompt_section())
            self.assertIn("<user_memory>", prompt)
            self.assertIn("EPSG:32749", prompt)
            self.assertIn(MEMORY_LEARNING_INSTRUCTION, prompt)

            # Disabled auto-learn blocks update
            store.set_auto_learn_enabled(False)
            blocked = spec.handler({"note": "Should not save"})
            self.assertFalse(blocked["ok"])

    def test_fase4_context_limits_dynamic_indicator_colors_and_compact(self):
        self.assertEqual(get_context_limit("GitHub Copilot", ""), 512_000)
        self.assertEqual(get_context_limit("Codex", ""), 1_000_000)
        self.assertEqual(get_context_limit("gemini", "gemini-2.5-pro"), 1_000_000)
        self.assertEqual(get_context_limit("anthropic", "claude-sonnet-4"), 200_000)
        self.assertEqual(get_context_limit("openai", "gpt-4o"), 128_000)
        self.assertEqual(get_context_limit("openai", "gpt-5"), 400_000)
        self.assertEqual(get_context_limit("ollama", "llama3"), 32_000)

        self.assertEqual(format_token_count(512_000), "512k")
        self.assertEqual(format_token_count(1_000_000), "1M")

        self.assertEqual(context_usage_level(50_000, 100_000)[1], "normal")
        self.assertEqual(context_usage_level(75_000, 100_000)[1], "warn")
        self.assertEqual(context_usage_level(95_000, 100_000)[1], "danger")

        s = QgsSettings()
        s.setValue("aigis/backend", "acp")
        s.setValue("aigis/acp_preset", "GitHub Copilot")

        dock = AigisDock()
        fake = _FakeBackend()
        dock._backend = fake

        # Normal <=70%
        dock._context_tokens = 24_000
        dock._context_estimated = True
        dock._refresh_usage_label()
        self.assertIn("~24k / 512k", dock.usage_label.text())
        self.assertNotIn("5h", dock.usage_label.text().lower())
        self.assertNotIn("weekly", dock.usage_label.text().lower())

        # Warn >70% -> amber
        dock._context_tokens = 380_000
        dock._refresh_usage_label()
        warn_hex = card_colors(False)["ui"]["warn"]
        self.assertIn(warn_hex, dock.usage_label.styleSheet())

        # Danger >90% -> red
        dock._context_tokens = 470_000
        dock._refresh_usage_label()
        danger_hex = card_colors(False)["ui"]["danger"]
        self.assertIn(danger_hex, dock.usage_label.styleSheet())

        # Switch service -> immediate recalc (Codex 1M -> 47%)
        s.setValue("aigis/acp_preset", "Codex")
        dock._refresh_usage_label()
        self.assertIn("1M", dock.usage_label.text())
        self.assertIn("47%", dock.usage_label.text())

        # Compact button triggers backend.compact_context
        dock.compact_button.click()
        self.assertIsNotNone(fake.compacted_with)

        dock.close()
        dock.deleteLater()

    def test_fase4_cross_service_context_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(os.path.join(tmp, "history.db"))
            sid = store.new_session("Buffer sungai", "acp")
            store.add_message(sid, "user", "Buffer sungai 50m")
            store.add_message(sid, "assistant", "Selesai membuat buffer 50m.")

            handoff = store.build_handoff_context(sid)
            self.assertIn("[Context Handoff from previous conversation]", handoff)
            self.assertIn("User: Buffer sungai 50m", handoff)
            self.assertIn("Assistant: Selesai membuat buffer 50m.", handoff)

            dock = AigisDock()
            dock._history = store
            dock._history_session_id = sid
            fake = _FakeBackend()
            dock._backend = fake

            ok = dock.apply_history_handoff(announce=True)
            self.assertTrue(ok)
            self.assertIn("Buffer sungai 50m", fake.handoff_text)
            self.assertGreater(dock._context_tokens, 0)

            dock.close()
            dock.deleteLater()


if __name__ == "__main__":
    unittest.main()
