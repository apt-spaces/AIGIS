"""Comprehensive unit and UI tests for AIGIS v1.4.0 features (Phases 1-4)."""

import os
import tempfile
import unittest
from unittest.mock import patch

from qgis.PyQt.QtCore import QMimeData, QUrl
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsApplication, QgsSettings

from aigis.agent.byok_agent import ByokAgent
from aigis.bridge.acp_client import (
    AcpClient,
    build_acp_process_environment,
    build_augmented_path,
    format_acp_exit_error,
    resolve_acp_command_and_args,
    which_in_augmented_path,
)
from aigis.llm.base import AssistantTurn, LlmAdapter, Message
from aigis.storage.secrets import clear_all_api_keys, get_api_key, set_api_key
from aigis.storage.settings import (
    ACP_PRESETS,
    AigisConfig,
    load_cached_models,
    load_config,
    model_cache_key,
    normalize_acp_args,
    normalize_acp_preset,
    save_cached_models,
    save_config,
    set_permission_mode,
)
from aigis.tools.executor import ToolExecutor, needs_confirmation
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec
from aigis.ui.dock import AigisDock, split_system_cancel_chunk
from aigis.ui.icons import svg_icon
from aigis.ui.message_card import MessageCard, split_leading_quote
from aigis.ui.settings_dialog import SettingsDialog
from aigis.ui.step_card import StepCard, TurnStepsGroup


class _FakeMultiModelAdapter(LlmAdapter):
    supports_images = True

    def __init__(self, models=None):
        super().__init__()
        self._models = models or ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"]
        self.seen_messages = []

    def stream_chat(self, messages, tools, model, temperature=0.2, on_text=None, cancel_flag=None):
        self.seen_messages.append(list(messages))
        if on_text:
            on_text("OK")
        return AssistantTurn(text="OK", tool_calls=[])

    def list_models(self):
        return list(self._models)


class V140FeaturesTests(unittest.TestCase):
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

    def test_acp_presets_copilot_and_legacy_migration(self):
        self.assertEqual(
            list(ACP_PRESETS.keys()),
            ["Antigravity", "Claude Code", "Codex", "GitHub Copilot", "Custom"],
        )
        self.assertEqual(ACP_PRESETS["Claude Code"], ("npx", ["-y", "@agentclientprotocol/claude-agent-acp"]))
        self.assertEqual(ACP_PRESETS["Codex"], ("npx", ["-y", "@agentclientprotocol/codex-acp"]))
        self.assertEqual(ACP_PRESETS["GitHub Copilot"], ("copilot", ["--acp"]))

        self.assertEqual(normalize_acp_preset("Antigravity (agy acp)"), "Antigravity")
        self.assertEqual(normalize_acp_preset("Claude Code (ACP adapter)"), "Claude Code")
        self.assertEqual(normalize_acp_preset("Codex (ACP adapter)"), "Codex")
        self.assertEqual(
            normalize_acp_args("Claude Code (ACP adapter)", "-y @zed-industries/claude-code-acp"),
            "-y @agentclientprotocol/claude-agent-acp",
        )
        self.assertEqual(
            normalize_acp_args("Codex (ACP adapter)", "-y @zed-industries/codex-acp"),
            "-y @agentclientprotocol/codex-acp",
        )

        s = QgsSettings()
        s.setValue("aigis/acp_preset", "Codex (ACP adapter)")
        s.setValue("aigis/acp_args", "-y @zed-industries/codex-acp")
        cfg = load_config()
        self.assertEqual(cfg.acp_preset, "Codex")
        self.assertEqual(cfg.acp_args, "-y @agentclientprotocol/codex-acp")

    def test_portable_augmented_path_and_process_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = os.path.join(tmp, "my_copilot_test.cmd" if os.name == "nt" else "my_copilot_test")
            with open(fake_exe, "w", encoding="utf-8") as fh:
                fh.write("@echo off\n" if os.name == "nt" else "#!/bin/sh\n")
            if os.name != "nt":
                os.chmod(fake_exe, 0o755)

            aug = build_augmented_path(base_path="", extra_dirs=[tmp])
            self.assertIn(tmp, aug)
            found = which_in_augmented_path("my_copilot_test", augmented_path=aug)
            self.assertIsNotNone(found)
            self.assertEqual(os.path.normcase(found), os.path.normcase(fake_exe))

            cfg = AigisConfig(backend="acp", acp_preset="Custom", acp_command="my_copilot_test", acp_args="--acp")
            cmd, args = resolve_acp_command_and_args(cfg, augmented_path=aug)
            self.assertEqual(os.path.normcase(cmd), os.path.normcase(fake_exe))
            self.assertEqual(args, ["--acp"])

            env = build_acp_process_environment(extra_dirs=[tmp])
            self.assertIn(tmp, env.value("PATH", ""))

    def test_acp_stderr_error_formatting_and_no_tool_duplicates(self):
        msg = format_acp_exit_error(
            1,
            [
                "npm warn exec The following package was not found and will be installed",
                "'node' is not recognized as an internal or external command",
            ],
            agent_label="Claude Code",
        )
        self.assertIn("Claude Code exited with code 1", msg)
        self.assertIn("Node.js", msg)
        self.assertNotIn("npm warn", msg)

        reg = ToolRegistry()
        reg.register(
            ToolSpec(
                name="get_layer_schema",
                description="schema",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {},
                risk=ToolRisk.READ,
            )
        )
        client = AcpClient(registry=reg)
        emitted = []
        client.toolCallEvent.connect(lambda cid, t, s, d: emitted.append((cid, t, s)))

        # First call is an AIGIS MCP tool; subsequent tool_call_update without title must be ignored too
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "mcp-1",
                        "title": "aigis/get_layer_schema",
                        "status": "in_progress",
                    }
                },
            }
        )
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "mcp-1",
                        "status": "completed",
                    }
                },
            }
        )
        # Nameless generic update without prior title must also be ignored
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "unknown-1",
                        "status": "completed",
                    }
                },
            }
        )
        self.assertEqual(emitted, [])

    def test_byok_multi_model_cache_and_dock_dropdown_enabled(self):
        cfg = AigisConfig(backend="byok", byok_provider="gemini", byok_model="gemini-2.5-flash")
        save_config(cfg)
        models = [
            {"id": "gemini-2.5-flash", "name": "gemini-2.5-flash"},
            {"id": "gemini-2.5-pro", "name": "gemini-2.5-pro"},
            {"id": "gemini-2.0-flash", "name": "gemini-2.0-flash"},
        ]
        save_cached_models(models, "gemini-2.5-flash", model_cache_key(cfg))

        reg = ToolRegistry()
        executor = ToolExecutor(reg)
        adapter = _FakeMultiModelAdapter()
        agent = ByokAgent(executor, adapter_factory=lambda _p, _k, _u: adapter)
        dock = AigisDock()
        try:
            dock.set_backend(agent)
            agent.start()
            QApplication.processEvents()

            self.assertEqual(dock.model_combo.count(), 3)
            self.assertTrue(dock.model_button.isEnabled())
            self.assertIn("gemini-2.5-flash", dock.model_button.text())

            # Switching model must preserve full list (never collapse to 1 item!)
            agent.set_model("gemini-2.5-pro")
            QApplication.processEvents()
            self.assertEqual(dock.model_combo.count(), 3)
            self.assertTrue(dock.model_button.isEnabled())
            self.assertEqual(load_config().byok_model, "gemini-2.5-pro")
            cached, cur = load_cached_models(model_cache_key(load_config()))
            self.assertEqual(len(cached), 3)
            self.assertEqual(cur, "gemini-2.5-pro")
        finally:
            agent.stop()
            dock.deleteLater()

    def test_settings_dialog_4_tabs_help_buttons_antiforgot_key_and_live_i18n(self):
        with patch("aigis.ui.settings_dialog.create_adapter", return_value=_FakeMultiModelAdapter(["m1", "m2"])):
            dlg = SettingsDialog()
            try:
                tab_names = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
                self.assertEqual(
                    tab_names,
                    ["General", "CLI", "API-Key", "Skills", "Users", "Help", "About"],
                )
                self.assertGreaterEqual(len(dlg.help_buttons), 13)
                self.assertIn("ollama", dlg.help_plain_text().lower())

                # Test live language switch -> Indonesian
                idx_id = dlg.lang_combo.findData("id")
                self.assertGreaterEqual(idx_id, 0)
                dlg.lang_combo.setCurrentIndex(idx_id)
                QApplication.processEvents()
                self.assertEqual(dlg.tabs.tabText(0), "Umum")
                self.assertEqual(dlg.tabs.tabText(3), "Skills")
                self.assertEqual(dlg.tabs.tabText(4), "Pengguna")
                self.assertEqual(dlg.tabs.tabText(5), "Bantuan")
                self.assertEqual(dlg.tabs.tabText(6), "Tentang")

                # Test anti-forgot API key saving on OK without pressing Save Key
                dlg.radio_byok.setChecked(True)
                dlg.provider_combo.setCurrentText("openai")
                dlg.api_key_edit.setText("sk-test-antiforgot-12345")
                dlg._on_refresh_models()
                self.assertEqual(dlg.model_combo.count(), 2)
                dlg._on_accept()

                self.assertEqual(get_api_key("openai"), "sk-test-antiforgot-12345")
                self.assertEqual(load_config().backend, "byok")
                self.assertEqual(load_config().byok_provider, "openai")
            finally:
                dlg.deleteLater()

    def test_composer_clipboard_paste_staging_resize_and_placeholder(self):
        dock = AigisDock()
        try:
            self.assertEqual(
                dock.input.placeholderText(),
                "Ask AIGIS anything about your map...",
            )
            self.assertEqual(dock.input.height(), 34)

            # Long single-paragraph wrapped text must grow height above 34px
            dock.resize(320, 600)
            dock.input.setPlainText(
                "Ini adalah kalimat pengujian yang cukup panjang agar otomatis terlipat ke beberapa baris di dalam kotak input AIGIS"
            )
            QApplication.processEvents()
            self.assertGreater(dock.input.height(), 40)

            # Paste QImage via Ctrl+V -> staged chip, NOT auto-sent
            img = QImage(64, 48, QImage.Format.Format_ARGB32)
            img.fill(QColor("#2563EB"))
            mime = QMimeData()
            mime.setImageData(img)
            dock.input.insertFromMimeData(mime)
            self.assertEqual(len(dock._staged_attachments), 1)
            self.assertEqual(dock._staged_attachments[0]["kind"], "image")
            self.assertFalse(dock.attachment_strip.isHidden())
            self.assertEqual(dock._turn_count, 0)

            # Also stage a file via URL mime and remove it
            with tempfile.NamedTemporaryFile(suffix=".geojson", delete=False) as tf:
                geo_path = tf.name
                tf.write(b'{"type":"FeatureCollection","features":[]}')
            try:
                url_mime = QMimeData()
                url_mime.setUrls([QUrl.fromLocalFile(geo_path)])
                dock.input.insertFromMimeData(url_mime)
                self.assertEqual(len(dock._staged_attachments), 2)
                dock.remove_staged_attachment(1)
                self.assertEqual(len(dock._staged_attachments), 1)
            finally:
                if os.path.exists(geo_path):
                    os.remove(geo_path)

            # Send staged image to mock backend
            sent_calls = []

            class _FakeBackend:
                status = "ready"
                is_running = True

                def __getattr__(self, _name):
                    class _Sig:
                        def connect(self, *_a): pass
                        def disconnect(self, *_a): pass
                    return _Sig()

                def send_prompt(self, text, images=None):
                    sent_calls.append((text, images))

            dock._backend = _FakeBackend()
            dock._mcp = type("M", (), {"stdio_server_config": staticmethod(lambda: {})})()
            dock.input.setPlainText("Cek gambar peta ini")
            dock._on_send_clicked()
            self.assertEqual(len(dock._staged_attachments), 0)
            self.assertTrue(dock.attachment_strip.isHidden())
            self.assertEqual(len(sent_calls), 1)
            self.assertIsNotNone(sent_calls[0][1])
            self.assertEqual(len(sent_calls[0][1]), 1)
            self.assertEqual(sent_calls[0][1][0]["mimeType"], "image/png")

            # Clean up staged temp image
            staged_path = sent_calls[0][1][0]["path"]
            if os.path.exists(staged_path):
                os.remove(staged_path)
        finally:
            dock.deleteLater()

    def test_permission_modes_and_quick_pill(self):
        set_permission_mode("review")
        self.assertTrue(needs_confirmation(ToolRisk.READ))
        self.assertTrue(needs_confirmation(ToolRisk.REVERSIBLE))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE))

        set_permission_mode("default")
        self.assertFalse(needs_confirmation(ToolRisk.READ))
        self.assertTrue(needs_confirmation(ToolRisk.REVERSIBLE))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE))
        self.assertTrue(needs_confirmation(ToolRisk.CODE))

        set_permission_mode("auto")
        self.assertFalse(needs_confirmation(ToolRisk.READ))
        self.assertFalse(needs_confirmation(ToolRisk.REVERSIBLE))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE))
        self.assertTrue(needs_confirmation(ToolRisk.CODE))

        set_permission_mode("turbo")
        self.assertFalse(needs_confirmation(ToolRisk.READ))
        self.assertFalse(needs_confirmation(ToolRisk.REVERSIBLE))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE))
        self.assertTrue(needs_confirmation(ToolRisk.CODE))
        self.assertTrue(needs_confirmation(ToolRisk.IRREVERSIBLE))

        dock = AigisDock()
        try:
            dock.set_permission_mode("turbo")
            self.assertEqual(dock.permission_button.text(), "Turbo ▾")
            self.assertEqual(load_config().permission_mode, "turbo")
            dock.set_permission_mode("default")
            self.assertEqual(dock.permission_button.text(), "Default ▾")
        finally:
            dock.deleteLater()

        # Verify new SVG assets load cleanly
        for icon_name in ("shield", "bolt", "image"):
            self.assertFalse(svg_icon(icon_name, "#2563EB", 16).isNull())

    def test_blockquote_cancel_separation_and_turn_steps_group(self):
        q, body = split_leading_quote("> Baris kutipan\n> Lanjut\n\nJawaban user")
        self.assertEqual(q, "Baris kutipan\nLanjut")
        self.assertEqual(body, "Jawaban user")

        card = MessageCard("user", "> Kutipan AI\n\nIni balasan saya")
        try:
            self.assertFalse(card.quote_box.isHidden())
            self.assertEqual(card.quote_label.text(), "Kutipan AI")
            self.assertEqual(card.text(), "> Kutipan AI\n\nIni balasan saya")
        finally:
            card.deleteLater()

        notice, rem = split_system_cancel_chunk("Info: Operation cancelled by userOh, baik")
        self.assertEqual(notice, "Info: Operation cancelled by user")
        self.assertEqual(rem, "Oh, baik")

        dock = AigisDock()
        try:
            dock._on_message_chunk("Info: Operation cancelled by userOh, baik")
            self.assertIsNotNone(dock._current_assistant_card)
            self.assertEqual(dock._current_assistant_card.text(), "Oh, baik")

            dock._on_stop_clicked()
            self.assertIsNone(dock._current_assistant_card)

            # Group multiple steps in TurnStepsGroup & auto-collapse when answer starts
            dock._on_executor_tool_started("c1", "get_project_context", {})
            dock._on_executor_tool_finished("c1", "get_project_context", True, "{}", 15, {})
            dock._on_executor_tool_started("c2", "get_layer_schema", {"layer": "desa"})
            dock._on_executor_tool_finished("c2", "get_layer_schema", True, "{}", 22, {})

            grp = dock._current_steps_group
            self.assertIsInstance(grp, TurnStepsGroup)
            self.assertEqual(len(grp.steps), 2)
            self.assertFalse(grp.steps_container.isHidden())

            # Generic "Tool" ACP event must be ignored completely
            dock._on_acp_tool_event("acp-empty", "Tool", "completed", "")
            self.assertEqual(len(grp.steps), 2)

            dock._on_message_chunk("Selesai memeriksa 2 layer.")
            self.assertIsNone(dock._current_steps_group)
            self.assertTrue(grp.steps_container.isHidden())
            self.assertIn("2 steps", grp.summary_label.text())

            grp.toggle_expanded()
            self.assertFalse(grp.steps_container.isHidden())
        finally:
            dock.deleteLater()


if __name__ == "__main__":
    unittest.main()
