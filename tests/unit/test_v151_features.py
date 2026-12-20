"""Comprehensive unit and UI tests for AIGIS v1.5.1 features (REVIEW.docx items 1-7)."""

import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialogButtonBox,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QToolBar,
)
from qgis.core import QgsApplication, QgsSettings

from aigis.agent.byok_agent import ByokAgent
from aigis.llm.anthropic import AnthropicAdapter
from aigis.llm.base import Message
from aigis.llm.gemini import GeminiAdapter
from aigis.llm.openai_compat import OpenAICompatAdapter
from aigis.bridge.acp_client import (
    AcpClient,
    _is_effort_config_option,
    _normalize_effort_label,
    resolve_agy_command,
    resolve_cli_status,
    which_in_augmented_path,
)
from aigis.plugin import AigisPlugin
from aigis.storage.history import HistoryStore
from aigis.storage.secrets import clear_all_api_keys
from aigis.storage.settings import (
    AigisConfig,
    load_config,
    load_effort_level,
    save_config,
    save_effort_level,
)
from aigis.ui.bug_report import collect_debug_info
from aigis.ui.dock import AigisDock
from aigis.ui.layout_dock import AigisLayoutDock, describe_layout_context
from aigis.ui.notification_toast import (
    NotificationToast,
    dismiss_active_toast,
    notifications_enabled,
    set_notifications_enabled,
    show_notification_toast,
)
from aigis.ui.settings_dialog import SettingsDialog
from aigis.ui.theme import card_colors, dialog_stylesheet
from aigis.utils.sanitize import strip_markdown_bold, to_plain_text


class _FakeBackend:
    status = "ready"
    is_running = True

    def __init__(self):
        self.effort_calls: list[str] = []
        self.restored_context: list[tuple[int, bool]] = []
        self.available_efforts: list[dict] = []
        self.current_effort = ""

    def set_effort(self, effort_id: str) -> None:
        self.effort_calls.append(effort_id)
        self.current_effort = effort_id

    def restore_context_tokens(self, tokens: int, is_estimated: bool = True) -> None:
        self.restored_context.append((int(tokens), bool(is_estimated)))

    def set_model(self, model_id: str) -> None:
        pass

    def stop(self) -> None:
        pass


class _FakeAtlas:
    def __init__(self, enabled: bool = True, count: int = 12):
        self._enabled = enabled
        self._count = count

    def enabled(self) -> bool:
        return self._enabled

    def count(self) -> int:
        return self._count


class _FakeLayout:
    def __init__(self, name: str, atlas_enabled: bool = True, atlas_count: int = 8):
        self._name = name
        self._atlas = _FakeAtlas(atlas_enabled, atlas_count)

    def name(self) -> str:
        return self._name

    def atlas(self):
        return self._atlas


class _FakeDesigner:
    def __init__(self, name: str = "Peta_A3", has_toolbar: bool = True):
        self._win = QMainWindow()
        self._layout = _FakeLayout(name)
        self._toolbar = QToolBar("Layout", self._win) if has_toolbar else None
        self._menu = QMenu("Layout", self._win)
        self.added_docks: list = []

    def window(self):
        return self._win

    def layout(self):
        return self._layout

    def layoutToolbar(self):
        return self._toolbar

    def layoutMenu(self):
        return self._menu

    def addDockWidget(self, area, dock):
        self.added_docks.append((area, dock))
        self._win.addDockWidget(area, dock)


class V151FeaturesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def setUp(self):
        dismiss_active_toast()
        s = QgsSettings()
        s.beginGroup("aigis")
        s.remove("")
        s.endGroup()
        clear_all_api_keys()

    def tearDown(self):
        dismiss_active_toast()
        s = QgsSettings()
        s.beginGroup("aigis")
        s.remove("")
        s.endGroup()
        clear_all_api_keys()

    # ------------------------------------------------------------------
    # Item 1: Dark Theme persistence when reopening SettingsDialog
    # ------------------------------------------------------------------
    def test_item1_dark_theme_persists_on_settings_dialog_reopen(self):
        s = QgsSettings()
        s.setValue("aigis/ui_theme", "dark")

        # First open & close
        dlg1 = SettingsDialog()
        dlg1.show()
        dlg1.close()
        dlg1.deleteLater()

        # Reopen fresh SettingsDialog
        dlg2 = SettingsDialog()
        dlg2.show()
        try:
            dark_ui = card_colors(True)["ui"]
            qss = dlg2.styleSheet()
            self.assertIn("QDialog#AigisSettingsDialog", qss)
            self.assertIn(dark_ui["panel"], qss)
            self.assertIn(dark_ui["text"], qss)
            self.assertIn("QPushButton#AigisHelpBtn", qss)
            self.assertIn("QDialogButtonBox QPushButton", qss)
            self.assertIn("QRadioButton", qss)
            self.assertIn("QComboBox", qss)

            # Palette on dialog & child controls must be dark (low lightness Window, high lightness text)
            win_col = dlg2.palette().window().color()
            txt_col = dlg2.palette().windowText().color()
            self.assertLess(win_col.lightness(), 80)
            self.assertGreater(txt_col.lightness(), 150)

            for child in (
                dlg2.radio_acp,
                dlg2.radio_byok,
                dlg2.theme_combo,
                dlg2.lang_combo,
                dlg2.help_buttons[0],
            ):
                self.assertLess(child.palette().window().color().lightness(), 80)
                self.assertGreater(child.palette().windowText().color().lightness(), 150)

            bbox = dlg2.findChild(QDialogButtonBox)
            self.assertIsNotNone(bbox)
            ok_btn = bbox.button(QDialogButtonBox.StandardButton.Ok)
            cancel_btn = bbox.button(QDialogButtonBox.StandardButton.Cancel)
            self.assertIsNotNone(ok_btn)
            self.assertIsNotNone(cancel_btn)
            self.assertLess(ok_btn.palette().window().color().lightness(), 80)
            self.assertLess(cancel_btn.palette().window().color().lightness(), 80)
        finally:
            dlg2.close()
            dlg2.deleteLater()

        # Verify Light theme also applies cleanly on reopen
        s.setValue("aigis/ui_theme", "light")
        dlg3 = SettingsDialog()
        try:
            self.assertGreater(dlg3.palette().window().color().lightness(), 200)
            self.assertIn(card_colors(False)["ui"]["panel"], dialog_stylesheet(False, "AigisSettingsDialog"))
        finally:
            dlg3.close()
            dlg3.deleteLater()

    # ------------------------------------------------------------------
    # Item 2: NotificationToast & aigis/notify_on_complete toggle
    # ------------------------------------------------------------------
    def test_item2_notification_toast_and_settings_toggle(self):
        # Default enabled
        self.assertTrue(notifications_enabled())

        dlg = SettingsDialog()
        try:
            self.assertTrue(dlg.notify_complete_check.isChecked())
            dlg.notify_complete_check.setChecked(False)
            dlg._on_accept()
            self.assertFalse(notifications_enabled())
        finally:
            dlg.close()
            dlg.deleteLater()

        # Disabled -> show_notification_toast returns None
        self.assertIsNone(show_notification_toast("Done", "Body", kind="success"))

        # Re-enable and verify Light & Dark NotificationToast + Dock triggers
        set_notifications_enabled(True)
        self.assertTrue(notifications_enabled())

        QgsSettings().setValue("aigis/ui_theme", "light")
        toast_light = show_notification_toast("AIGIS finished", "Buffer created.", kind="success", timeout_ms=0)
        self.assertIsInstance(toast_light, NotificationToast)
        self.assertIn("#", toast_light.styleSheet())
        dismiss_active_toast()

        QgsSettings().setValue("aigis/ui_theme", "dark")
        toast_dark = show_notification_toast("AIGIS error", "Failed.", kind="error", timeout_ms=0)
        self.assertIsInstance(toast_dark, NotificationToast)
        self.assertIn(card_colors(True)["ui"]["panel"], toast_dark.styleSheet())
        dismiss_active_toast()

        dock = AigisDock()
        try:
            with patch("aigis.ui.dock.show_notification_toast") as mock_toast:
                # 1) Completion triggers success toast
                dock._on_prompt_finished("end_turn")
                self.assertEqual(mock_toast.call_count, 1)
                self.assertEqual(mock_toast.call_args.kwargs.get("kind"), "success")

                # Cancelled does NOT trigger toast
                mock_toast.reset_mock()
                dock._on_prompt_finished("cancelled")
                self.assertEqual(mock_toast.call_count, 0)

                # 2) Error triggers error toast (with plain text body)
                dock._on_error("**Fatal** `err`")
                self.assertEqual(mock_toast.call_count, 1)
                self.assertEqual(mock_toast.call_args.kwargs.get("kind"), "error")
                self.assertNotIn("**", mock_toast.call_args.kwargs.get("body", ""))

                # 3) Permission request (executor + ACP) triggers permission toast
                mock_toast.reset_mock()
                dock._on_executor_confirmation("c1", "remove_layer", {"layer": "tmp"}, "destructive")
                self.assertEqual(mock_toast.call_count, 1)
                self.assertEqual(mock_toast.call_args.kwargs.get("kind"), "permission")

                mock_toast.reset_mock()
                dock._on_permission_requested(7, "Run shell command", [{"optionId": "allow", "kind": "allow_once"}])
                self.assertEqual(mock_toast.call_count, 1)
                self.assertEqual(mock_toast.call_args.kwargs.get("kind"), "permission")
        finally:
            dock.close()
            dock.deleteLater()

    # ------------------------------------------------------------------
    # Item 3: AcpClient pending question screenshot fallback
    # ------------------------------------------------------------------
    def test_item3_acp_pending_question_screenshot_fallback(self):
        for err_text in (
            "Unsupported media type in prompt",
            "Failed to parse attachment payload",
            "Cannot attach screenshot while pending question is active",
        ):
            client = AcpClient()
            client._session_id = "sess-1"
            client._pending_methods[42] = "session/prompt"
            client._pending_image_fallback = ("Check this map", ["sample_shot.png"])

            errors = []
            client.errorOccurred.connect(errors.append)
            with patch.object(client, "send_prompt") as mock_send:
                client.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 42,
                        "error": {"code": -32602, "message": err_text},
                    }
                )
                self.assertEqual(errors, [], f"Should fallback without error for: {err_text}")
                self.assertIsNone(client._pending_image_fallback)
                mock_send.assert_called_once()
                sent_text = mock_send.call_args.args[0]
                self.assertIn("[Attached image file: sample_shot.png]", sent_text)
                self.assertIn("Check this map", sent_text)
                self.assertIsNone(mock_send.call_args.kwargs.get("images"))

        # Unrelated error should NOT fallback and MUST emit errorOccurred
        client2 = AcpClient()
        client2._session_id = "sess-2"
        client2._pending_methods[99] = "session/prompt"
        client2._pending_image_fallback = ("Check this map", ["sample_shot.png"])
        errors2 = []
        finished2 = []
        client2.errorOccurred.connect(errors2.append)
        client2.promptFinished.connect(finished2.append)
        with patch.object(client2, "send_prompt") as mock_send2:
            client2.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "error": {"code": -32000, "message": "Rate limit exceeded"},
                }
            )
            mock_send2.assert_not_called()
            self.assertEqual(len(errors2), 1)
            self.assertEqual(finished2, ["error"])

    # ------------------------------------------------------------------
    # Item 4: Effort / Reasoning level selection & persistence
    # ------------------------------------------------------------------
    def test_item4_effort_selection_and_persistence_across_backends(self):
        # Storage persistence scoped per backend
        save_effort_level("high", "acp:Antigravity")
        save_effort_level("xhigh", "acp:Codex")
        save_effort_level("medium", "acp:Claude Code")
        save_effort_level("low", "acp:GitHub Copilot")
        self.assertEqual(load_effort_level("acp:Antigravity"), "high")
        self.assertEqual(load_effort_level("acp:Codex"), "xhigh")
        self.assertEqual(load_effort_level("acp:Claude Code"), "medium")
        self.assertEqual(load_effort_level("acp:GitHub Copilot"), "low")

        # Helpers
        self.assertTrue(_is_effort_config_option({"id": "thought_level"}))
        self.assertTrue(_is_effort_config_option({"id": "reasoning_effort"}))
        self.assertTrue(_is_effort_config_option({"category": "effort"}))
        self.assertEqual(_normalize_effort_label("xhigh"), "Extra High")

        # ACP client configOptions parsing + set_effort via session/set_config_option
        client = AcpClient()
        sent_payloads = []
        client._send_json = lambda p: sent_payloads.append(p)
        client._pending_methods[1] = "session/new"
        effort_events = []
        client.effortUpdated.connect(lambda opts, cur: effort_events.append((opts, cur)))

        client.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "sessionId": "s-effort",
                    "models": {
                        "currentModelId": "gpt-5-codex",
                        "availableModels": [{"id": "gpt-5-codex", "name": "GPT-5 Codex"}],
                    },
                    "configOptions": [
                        {
                            "id": "reasoning_effort",
                            "currentValue": "medium",
                            "options": [
                                {"value": "low", "name": "low"},
                                {"value": "medium", "name": "medium"},
                                {"value": "xhigh", "name": "xhigh"},
                            ],
                        }
                    ],
                },
            }
        )
        self.assertEqual(client.current_effort, "medium")
        self.assertEqual([o["name"] for o in client.available_efforts], ["Low", "Medium", "Extra High"])
        self.assertTrue(len(effort_events) >= 1)

        sent_payloads.clear()
        with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
            client.set_effort("xhigh")
        self.assertEqual(len(sent_payloads), 1)
        self.assertEqual(sent_payloads[0]["method"], "session/set_config_option")
        self.assertEqual(sent_payloads[0]["params"]["configId"], "reasoning_effort")
        self.assertEqual(sent_payloads[0]["params"]["value"], "xhigh")

        # Model-ID suffix fallback (e.g. Antigravity Gemini variants)
        client_var = AcpClient()
        client_var._session_id = "s-var"
        client_var._current_model_id = "gemini-3-pro-high"
        client_var._available_models = [
            {"id": "gemini-3-pro-low", "name": "Gemini 3 Pro (Low)"},
            {"id": "gemini-3-pro-high", "name": "Gemini 3 Pro (High)"},
        ]
        with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
            with patch.object(client_var, "set_model") as mock_set_model:
                client_var.set_effort("low")
                mock_set_model.assert_called_once_with("gemini-3-pro-low")

        # BYOK reasoning models effort detection & persistence
        self.assertEqual(len(ByokAgent._efforts_for_model("claude-sonnet-4")), 3)
        self.assertEqual(len(ByokAgent._efforts_for_model("gpt-5")), 3)
        self.assertEqual(len(ByokAgent._efforts_for_model("gemini-2.5-pro")), 3)
        self.assertEqual(ByokAgent._efforts_for_model("llama3.2"), [])

        byok = ByokAgent(MagicMock())
        byok._available_efforts = ByokAgent._efforts_for_model("claude-sonnet-4")
        byok_events = []
        byok.effortUpdated.connect(lambda opts, cur: byok_events.append((opts, cur)))
        byok.set_effort("high")
        self.assertEqual(byok.current_effort, "high")
        self.assertEqual(byok_events[-1][1], "high")

        # Dock button label & selection routing
        dock = AigisDock()
        fake = _FakeBackend()
        dock._backend = fake
        try:
            dock._on_models_updated(
                [{"id": "claude-sonnet-4", "name": "Claude Sonnet 4"}],
                "claude-sonnet-4",
                persist=False,
            )
            dock._on_effort_updated(
                [
                    {"id": "low", "name": "Low"},
                    {"id": "high", "name": "High"},
                ],
                "high",
            )
            self.assertIn("(High)", dock.model_button.text())
            self.assertTrue(dock.model_button.isEnabled())

            dock._select_effort_id("low")
            self.assertIn("(Low)", dock.model_button.text())
            self.assertEqual(fake.effort_calls, ["low"])

            # No duplicate effort suffix when model name already includes (High)
            dock._on_models_updated(
                [{"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"}],
                "gemini-4-neon-high",
                persist=False,
            )
            dock._on_effort_updated([{"id": "high", "name": "High"}], "high")
            self.assertEqual(dock.model_button.text().count("(High)"), 1)
        finally:
            dock.close()
            dock.deleteLater()

    # ------------------------------------------------------------------
    # Item 5: Context Window persistence in HistoryStore & restoration
    # ------------------------------------------------------------------
    def test_item5_context_window_persistence_and_history_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Legacy DB migration test (sessions table without context columns)
            legacy_db = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(legacy_db)
            conn.execute(
                "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, backend TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT INTO sessions (id, title, backend, created_at) VALUES ('old-1', 'Old Session', 'acp', '2026-01-01T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at) VALUES ('old-1', 'user', ?, '2026-01-01T00:00:01Z')",
                ("A" * 4000,),
            )
            conn.commit()
            conn.close()

            store = HistoryStore(legacy_db)
            # Legacy session with stored 0 tokens must recompute non-zero estimate
            tok, is_est = store.get_session_context("old-1")
            self.assertGreaterEqual(tok, 1000)
            self.assertTrue(is_est)

            # Explicit persisted tokens must be returned verbatim
            sid = store.new_session("Active GIS Analysis", "acp")
            store.add_message(sid, "user", "Analyze drainage basin")
            store.add_message(sid, "assistant", "Done analyzing 50 features.")
            store.update_session_context(sid, 48_500, is_estimated=False)
            tok2, is_est2 = store.get_session_context(sid)
            self.assertEqual(tok2, 48_500)
            self.assertFalse(is_est2)

            # Reopening session in AigisDock restores context tokens (never resets to 0%)
            dock = AigisDock()
            fake = _FakeBackend()
            dock._backend = fake
            dock._history = store
            try:
                dock.load_history_session(sid)
                self.assertEqual(dock._context_tokens, 48_500)
                self.assertFalse(dock._context_estimated)
                self.assertEqual(fake.restored_context[-1], (48_500, False))
                self.assertNotIn("0%", dock.usage_label.text())
                self.assertIn("48k", dock.usage_label.text())
                self.assertIn("5%", dock.usage_label.text())

                # Reopening legacy session without stored tokens also yields non-zero estimate
                dock.load_history_session("old-1")
                self.assertGreaterEqual(dock._context_tokens, 1000)
                self.assertTrue(dock._context_estimated)
                self.assertNotEqual(dock._context_tokens, 0)
            finally:
                dock.close()
                dock.deleteLater()

    # ------------------------------------------------------------------
    # Item 6: Print Layout Designer toolbar icon & dock integration
    # ------------------------------------------------------------------
    def test_item6_print_layout_designer_integration(self):
        main_win = QMainWindow()
        pre_designer = _FakeDesigner("Layout_PreExisting", has_toolbar=True)
        post_designer = _FakeDesigner("Layout_OpenedLater", has_toolbar=False)

        iface = MagicMock()
        iface.mainWindow.return_value = main_win
        iface.openLayoutDesigners.return_value = [pre_designer]

        plugin = AigisPlugin(iface)
        dock = AigisDock(main_win)
        fake_backend = _FakeBackend()
        dock._backend = fake_backend
        plugin.dock = dock

        try:
            # Attach pre-existing designer (opened before plugin load)
            for d in iface.openLayoutDesigners():
                plugin._on_designer_opened(d)
            # Attach newly opened designer (without layoutToolbar -> fallback toolbar)
            plugin._on_designer_opened(post_designer)

            self.assertEqual(len(plugin._designer_hosts), 2)

            # Pre-existing designer has AigisLayoutAction in toolbar and menu
            tb_actions = pre_designer.layoutToolbar().actions()
            self.assertTrue(any(a.objectName() == "AigisLayoutAction" for a in tb_actions))
            menu_actions = pre_designer.layoutMenu().actions()
            self.assertTrue(any(a.objectName() == "AigisLayoutAction" for a in menu_actions))

            # Fallback toolbar created on post_designer window
            self.assertIsNotNone(plugin._designer_hosts[1]["toolbar"])
            self.assertTrue(plugin._designer_hosts[1]["created_toolbar"])

            # Triggering layout action borrows the SINGLE shared dock & sets layout/Atlas context
            entry0 = plugin._designer_hosts[0]
            entry0["action"].trigger()
            self.assertIs(dock._borrower, entry0["host"])
            self.assertIs(dock._backend, fake_backend)

            ctx = describe_layout_context(pre_designer)
            self.assertIn("Layout_PreExisting", ctx)
            self.assertIn("Atlas enabled", ctx)
            self.assertIsNotNone(dock._context_provider)
            self.assertIn("Layout_PreExisting", dock._context_provider())

            # Closing designer returns dock to main window cleanly
            plugin._on_designer_will_be_closed(pre_designer)
            self.assertIsNone(dock._borrower)
            self.assertEqual(len(plugin._designer_hosts), 1)

            plugin._on_designer_will_be_closed(post_designer)
            self.assertEqual(len(plugin._designer_hosts), 0)
        finally:
            dock.close()
            dock.deleteLater()
            pre_designer.window().close()
            post_designer.window().close()
            main_win.close()

    # ------------------------------------------------------------------
    # Item 7: Windows CLI auto-detect, Settings->CLI status+Browse,
    #         plain-text **...** sanitization, Open Settings -> CLI routing
    # ------------------------------------------------------------------
    def test_item7_cli_autodetect_settings_browse_sanitize_and_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Create fake .cmd and .exe CLIs in temp fallback dir (no personal paths)
            fake_bin = os.path.join(tmp, "cli_bin")
            os.makedirs(fake_bin, exist_ok=True)
            npx_cmd = os.path.join(fake_bin, "npx.cmd")
            with open(npx_cmd, "w", encoding="utf-8") as fh:
                fh.write("@echo off\r\n")
            copilot_exe = os.path.join(fake_bin, "copilot.exe")
            with open(copilot_exe, "w", encoding="utf-8") as fh:
                fh.write("stub")

            agy_dir = os.path.join(tmp, "Programs", "Antigravity", "bin")
            os.makedirs(agy_dir, exist_ok=True)
            agy_exe = os.path.join(agy_dir, "agy.exe")
            with open(agy_exe, "w", encoding="utf-8") as fh:
                fh.write("stub")

            # Auto-detect with minimal/empty process PATH
            found_npx = which_in_augmented_path("npx", augmented_path=fake_bin)
            self.assertEqual(os.path.normcase(found_npx or ""), os.path.normcase(npx_cmd))

            status_codex = resolve_cli_status("Codex", augmented_path=fake_bin)
            self.assertTrue(status_codex["found"])
            self.assertEqual(os.path.normcase(status_codex["path"]), os.path.normcase(npx_cmd))

            status_copilot = resolve_cli_status("GitHub Copilot", augmented_path=fake_bin)
            self.assertTrue(status_copilot["found"])
            self.assertEqual(os.path.normcase(status_copilot["path"]), os.path.normcase(copilot_exe))

            status_missing = resolve_cli_status("Codex", augmented_path=os.path.join(tmp, "empty_dir"))
            self.assertFalse(status_missing["found"])

            with patch.dict(os.environ, {"LOCALAPPDATA": tmp, "PATH": ""}, clear=False):
                found_agy = resolve_agy_command(augmented_path="")
                self.assertEqual(os.path.normcase(found_agy or ""), os.path.normcase(agy_exe))

            # Settings -> CLI real-time status + Browse manual path persistence across reopen
            custom_bat = os.path.join(fake_bin, "my_agent.bat")
            with open(custom_bat, "w", encoding="utf-8") as fh:
                fh.write("@echo off\r\n")

            dlg = SettingsDialog(initial_tab=1)
            try:
                self.assertEqual(dlg.tabs.currentIndex(), 1)
                with patch(
                    "aigis.ui.settings_dialog.QFileDialog.getOpenFileName",
                    return_value=(custom_bat, "Executables (*.exe *.cmd *.bat)"),
                ):
                    dlg._on_browse_cli_command()
                self.assertEqual(dlg.acp_cmd_edit.text(), custom_bat)
                self.assertIn("Found", dlg.cli_status_value.text())
                dlg._on_accept()
            finally:
                dlg.close()
                dlg.deleteLater()

            # Reopen SettingsDialog and confirm custom path persisted & status still Found
            dlg_reopen = SettingsDialog(initial_tab=1)
            try:
                self.assertEqual(dlg_reopen.acp_cmd_edit.text(), custom_bat)
                self.assertIn("Found", dlg_reopen.cli_status_value.text())
            finally:
                dlg_reopen.close()
                dlg_reopen.deleteLater()

        # Plain-text **...** sanitization
        raw_md = "**CLI not found:** Run `codex --version` or check __PATH__.\n```text\nerr\n```\n[Docs](https://example.com)"
        self.assertNotIn("**", strip_markdown_bold(raw_md))
        self.assertNotIn("__", strip_markdown_bold(raw_md))
        plain = to_plain_text(raw_md)
        self.assertNotIn("**", plain)
        self.assertNotIn("```", plain)
        self.assertNotIn("`", plain)
        self.assertIn("CLI not found:", plain)
        self.assertIn("Docs (https://example.com)", plain)

        dbg = collect_debug_info("ACP • Codex", last_error="**Details:** `codex` not found")
        self.assertNotIn("**", dbg)
        self.assertIn("Details:", dbg)

        # Dock CLI error action card & Open Settings -> CLI routing
        dock = AigisDock()
        routed_tabs = []
        dock.settingsTabRequested.connect(routed_tabs.append)
        try:
            dock._on_error(
                "CLI executable 'codex' not found.\n\n**Next step:** Open **Settings -> CLI** to browse."
            )
            self.assertNotIn("**", dock._last_error_text)
            btn = dock.findChild(QPushButton, "AigisOpenCliSettingsBtn")
            self.assertIsNotNone(btn)
            btn.click()
            self.assertEqual(routed_tabs, [1])
        finally:
            dock.close()
            dock.deleteLater()

    # ------------------------------------------------------------------
    # Item 4b: Regression test for ACP dual configOptions vs variants & BYOK effort params
    # ------------------------------------------------------------------
    def test_item4b_effort_switching_no_snapback_and_byok_params(self):
        client = AcpClient()
        dock = AigisDock()
        sent_payloads: list[dict] = []
        client._send_json = lambda p: sent_payloads.append(p)
        client.modelsUpdated.connect(dock._on_models_updated)
        client.effortUpdated.connect(dock._on_effort_updated)
        dock._backend = client

        avail_models = [
            {"modelId": "gemini-4-neon-high", "name": "Gemini Neon (High)"},
            {"modelId": "gemini-4-neon-low", "name": "Gemini Neon (Low)"},
            {"modelId": "gemini-4-hydrogen-high", "name": "Gemini Hydrogen (High)"},
            {"modelId": "gemini-4-hydrogen-xhigh", "name": "Gemini Hydrogen (XHigh)"},
            {"modelId": "gemini-4-hydrogen-medium", "name": "Gemini Hydrogen (Medium)"},
            {"modelId": "gemini-4-hydrogen-low", "name": "Gemini Hydrogen (Low)"},
            {"modelId": "gemini-pro-orchestrator-neon", "name": "Orchestrator (Neon)"},
        ]
        cfg_model_opt = {
            "id": "model",
            "category": "model",
            "currentValue": "gemini-4-hydrogen",
            "options": [
                {"value": "gemini-4-neon", "name": "Gemini Neon"},
                {"value": "gemini-4-hydrogen", "name": "Gemini Hydrogen"},
                {"value": "gemini-pro-orchestrator-neon", "name": "Orchestrator (Neon)"},
            ],
        }
        cfg_effort_opt = {
            "id": "thought_level",
            "category": "thought_level",
            "currentValue": "high",
            "options": [
                {"value": "low", "name": "Low"},
                {"value": "medium", "name": "Medium"},
                {"value": "high", "name": "High"},
                {"value": "xhigh", "name": "Extra"},
            ],
        }

        try:
            client._pending_methods[1] = "session/new"
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "sessionId": "s-dual",
                        "models": {
                            "currentModelId": "gemini-4-hydrogen-high",
                            "availableModels": avail_models,
                        },
                        "configOptions": [cfg_model_opt, cfg_effort_opt],
                    },
                }
            )
            self.assertEqual(dock._current_model_id, "gemini-4-hydrogen-high")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (High) ▾")

            # Selecting Low variant inside same model family must only send thought_level (not model)
            sent_payloads.clear()
            with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
                dock._select_model_variant("gemini-4-hydrogen-low", "Low")
            self.assertEqual(len(sent_payloads), 1)
            self.assertEqual(sent_payloads[0]["params"]["configId"], "thought_level")
            self.assertEqual(sent_payloads[0]["params"]["value"], "low")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (Low) ▾")

            # Agent replies with base model ID + thought_level=low -> must NOT snap back to High!
            rpc_id = sent_payloads[0]["id"]
            cfg_effort_low = dict(cfg_effort_opt, currentValue="low")
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {"configOptions": [cfg_model_opt, cfg_effort_low]},
                }
            )
            self.assertEqual(dock._current_model_id, "gemini-4-hydrogen-low")
            self.assertEqual(dock._current_effort_id, "low")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (Low) ▾")

            # Selecting Extra High variant maps 'Extra High' -> 'xhigh'
            sent_payloads.clear()
            with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
                dock._select_model_variant("gemini-4-hydrogen-xhigh", "Extra High")
            self.assertEqual(len(sent_payloads), 1)
            self.assertEqual(sent_payloads[0]["params"]["configId"], "thought_level")
            self.assertEqual(sent_payloads[0]["params"]["value"], "xhigh")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (Extra High) ▾")

            # Agent replies with xhigh -> stays Extra High
            rpc_id2 = sent_payloads[0]["id"]
            cfg_effort_xhigh = dict(cfg_effort_opt, currentValue="xhigh")
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id2,
                    "result": {"configOptions": [cfg_model_opt, cfg_effort_xhigh]},
                }
            )
            self.assertEqual(dock._current_model_id, "gemini-4-hydrogen-xhigh")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (Extra High) ▾")

            # Selecting via Effort / Reasoning submenu updates variant & button label directly
            sent_payloads.clear()
            with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
                dock._select_effort_id("medium")
            self.assertEqual(dock._current_model_id, "gemini-4-hydrogen-medium")
            self.assertEqual(dock.model_button.text(), "Gemini Hydrogen (Medium) ▾")
            self.assertEqual(sent_payloads[0]["params"]["value"], "medium")

            # Switching to a model WITHOUT thought_level clears effort options
            sent_payloads.clear()
            with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
                dock._select_model_id("gemini-pro-orchestrator-neon")
            rpc_id3 = sent_payloads[0]["id"]
            cfg_orch = dict(cfg_model_opt, currentValue="gemini-pro-orchestrator-neon")
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id3,
                    "result": {"configOptions": [cfg_orch]},
                }
            )
            self.assertEqual(client.available_efforts, [])
            self.assertEqual(dock._effort_options, [])
            self.assertEqual(dock.model_button.text(), "Orchestrator (Neon) ▾")
        finally:
            dock.close()
            dock.deleteLater()

        # Non-configOptions fallback must stay inside same model family
        client_fam = AcpClient()
        client_fam._session_id = "s-fam"
        client_fam._current_model_id = "gemini-4-hydrogen-high"
        client_fam._available_models = [
            {"id": "gemini-4-neon-low", "name": "Gemini Neon (Low)"},
            {"id": "gemini-4-hydrogen-high", "name": "Gemini Hydrogen (High)"},
            {"id": "gemini-4-hydrogen-low", "name": "Gemini Hydrogen (Low)"},
        ]
        with patch.object(AcpClient, "is_running", new_callable=PropertyMock, return_value=True):
            with patch.object(client_fam, "set_model") as mock_sm:
                client_fam.set_effort("low")
                mock_sm.assert_called_once_with("gemini-4-hydrogen-low")

        # BYOK _on_worker_models_fetched emits effortUpdated + adapters forward reasoning_effort
        byok = ByokAgent(MagicMock())
        eff_emits = []
        byok.effortUpdated.connect(lambda opts, cur: eff_emits.append((opts, cur)))
        byok._model = "gemini-4-neon"
        byok._on_worker_models_fetched([{"id": "gemini-4-neon", "name": "gemini-4-neon"}], "gemini-4-neon")
        self.assertTrue(eff_emits)
        self.assertEqual(len(eff_emits[-1][0]), 3)

        msgs = [Message(role="user", content="Hi")]
        oai_body = OpenAICompatAdapter().build_request_body(msgs, [], "gpt-5", 0.2, reasoning_effort="xhigh")
        self.assertEqual(oai_body["reasoning_effort"], "xhigh")

        gem_body_25 = GeminiAdapter().build_request_body(msgs, [], 0.2, model="gemini-2.5-pro", reasoning_effort="high")
        self.assertEqual(gem_body_25["generationConfig"]["thinkingConfig"]["thinkingBudget"], 24576)
        gem_body_4 = GeminiAdapter().build_request_body(msgs, [], 0.2, model="gemini-4-neon", reasoning_effort="low")
        self.assertEqual(gem_body_4["generationConfig"]["thinkingConfig"]["thinkingLevel"], "LOW")

        ant_body = AnthropicAdapter().build_request_body(msgs, [], "claude-sonnet-4", 0.2, reasoning_effort="high")
        self.assertEqual(ant_body["thinking"]["type"], "enabled")
        self.assertGreater(ant_body["max_tokens"], ant_body["thinking"]["budget_tokens"])
        self.assertNotIn("temperature", ant_body)


if __name__ == "__main__":
    unittest.main()
