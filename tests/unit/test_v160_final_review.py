"""Unit tests covering AIGIS v1.6.0 Final (Living Topography + Q-01 through Q-06)."""

import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsApplication, QgsSettings

from aigis.bridge.acp_client import AcpClient
from aigis.scripting.ast_guard import is_destructive_pyqgis_script, is_turbo_safe_pyqgis_script
from aigis.storage.history import HistoryStore
from aigis.storage.settings import (
    load_config,
    save_always_on_skills,
    save_custom_skill_dirs,
    set_permission_mode,
)
from aigis.storage.skills import (
    SkillInfo,
    build_skill_injection_block,
    discover_skills,
    parse_skill_frontmatter,
)
from aigis.tools.core_mutate import register_core_mutate_tools
from aigis.tools.executor import needs_confirmation
from aigis.tools.registry import ToolRegistry, ToolRisk
from aigis.ui.composer_widgets import (
    MENTION_META_PROP,
    OBJECT_REPLACEMENT_CHAR,
    resolve_provider_icon_name,
)
from aigis.ui.dock import AigisDock
from aigis.ui.history_dialog import HistoryDialog
from aigis.ui.icons import brand_emblem_pixmap
from aigis.ui.layout_dock import AigisLayoutDock
from aigis.ui.message_card import MessageCard
from aigis.ui.native_notify import send_native_notification
from aigis.ui.permission_card import TIER_DESTRUCTIVE, TIER_MODIFY, PermissionCard
from aigis.ui.settings_dialog import TAB_ABOUT, TAB_SKILLS, SettingsDialog
from aigis.ui.theme import card_colors, contrast_ratio, mention_colors
from aigis.ui.welcome_canvas import WelcomeCanvas
from tests.unit.test_i18n import collect_ui_source_strings


class _DummyBackend:
    status = "ready"
    is_running = True

    def __init__(self):
        self.sent_prompts: list[str] = []

    def __getattr__(self, _name):
        class _Sig:
            def connect(self, *_a):
                pass

            def disconnect(self, *_a):
                pass

        return _Sig()

    def send_prompt(self, text: str, images=None) -> None:
        self.sent_prompts.append(text)


class V160FinalReviewTests(unittest.TestCase):
    """Verification suite for AIGIS v1.6.0 Final (Q-01 through Q-06)."""

    @classmethod
    def setUpClass(cls):
        if QgsApplication.instance() is None:
            cls._app = QgsApplication([], False)
            cls._app.initQgis()

    def setUp(self):
        s = QgsSettings()
        self._saved = {
            "theme": s.value("aigis/ui_theme", "auto", type=str),
            "perm": s.value("aigis/permission_mode", "default", type=str),
            "lang": s.value("aigis/ui_language", "en", type=str),
            "anim": s.value("aigis/welcome_animation", "subtle", type=str),
            "always": s.value("aigis/always_on_skills_json", "", type=str),
            "cdirs": s.value("aigis/custom_skill_dirs_json", "", type=str),
        }
        s.setValue("aigis/ui_theme", "light")
        s.setValue("aigis/permission_mode", "default")
        s.setValue("aigis/ui_language", "en")
        s.setValue("aigis/welcome_animation", "subtle")
        save_always_on_skills([])
        save_custom_skill_dirs([])

    def tearDown(self):
        s = QgsSettings()
        s.setValue("aigis/ui_theme", self._saved["theme"])
        s.setValue("aigis/permission_mode", self._saved["perm"])
        s.setValue("aigis/ui_language", self._saved["lang"])
        s.setValue("aigis/welcome_animation", self._saved["anim"])
        s.setValue("aigis/always_on_skills_json", self._saved["always"])
        s.setValue("aigis/custom_skill_dirs_json", self._saved["cdirs"])

    def test_q01_sent_atomic_chips_and_history_sqlite_migration_restore(self):
        mentions = [
            {"id": "skill:caveman", "name": "caveman", "entity_type": "skill", "trigger": "/"},
            {"id": "l_rst", "name": "Reprojected", "entity_type": "raster", "trigger": "@"},
        ]
        card = MessageCard("user", "/caveman Clip @Reprojected now", mentions=mentions)
        try:
            self.assertEqual(card.text(), "/caveman Clip @Reprojected now")
            plain_doc = card.browser.document().toPlainText()
            self.assertEqual(plain_doc.count(OBJECT_REPLACEMENT_CHAR), 2)

            found_metas = []
            block = card.browser.document().begin()
            while block.isValid():
                it = block.begin()
                while not it.atEnd():
                    frag = it.fragment()
                    if frag.isValid() and OBJECT_REPLACEMENT_CHAR in frag.text():
                        found_metas.append(frag.charFormat().property(MENTION_META_PROP))
                    it += 1
                block = block.next()
            self.assertEqual(len(found_metas), 2)
            self.assertEqual(found_metas[0]["entity_type"], "skill")
            self.assertEqual(found_metas[1]["entity_type"], "raster")
        finally:
            card.deleteLater()

        # Pre-v1.6.0 SQLite DB migration without mentions_json
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, backend TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.commit()
            conn.close()

            store = HistoryStore(db_path)
            sid = store.new_session("Chip Test", "acp")
            store.add_message(sid, "user", "/caveman Clip @Reprojected", mentions=mentions)
            msgs = store.get_messages(sid)
            self.assertEqual(len(msgs), 1)
            self.assertEqual(len(msgs[0]["mentions"]), 2)

            dock = AigisDock()
            dock._history = store
            try:
                dock.load_history_session(sid)
                cards = dock.feed_container.findChildren(MessageCard)
                self.assertEqual(len(cards), 1)
                self.assertEqual(cards[0].browser.document().toPlainText().count(OBJECT_REPLACEMENT_CHAR), 2)
            finally:
                dock.close()
                dock.deleteLater()

            hdlg = HistoryDialog(store)
            try:
                self.assertGreaterEqual(hdlg.session_list.count(), 1)
                preview_cards = hdlg.preview_container.findChildren(MessageCard)
                self.assertEqual(len(preview_cards), 1)
                self.assertEqual(
                    preview_cards[0].browser.document().toPlainText().count(OBJECT_REPLACEMENT_CHAR),
                    2,
                )
            finally:
                hdlg.close()
                hdlg.deleteLater()

        # WCAG AA on sent user bubble (#E2F0FA Light, #0F2A3A Dark)
        for dark, bubble_bg in ((False, "#E2F0FA"), (True, "#0F2A3A")):
            for mtype, cols in mention_colors(dark).items():
                self.assertGreaterEqual(contrast_ratio(cols["fg"], cols["bg"]), 4.5, mtype)
                self.assertGreaterEqual(contrast_ratio(cols["border"], bubble_bg), 3.0, mtype)

    def test_q02_4x3_permission_matrix_remove_layer_tier2a_and_no_tier3_jargon(self):
        reg = ToolRegistry()
        register_core_mutate_tools(reg, None, None)
        remove_spec = reg.get("remove_layer")
        self.assertIsNotNone(remove_spec)
        self.assertEqual(remove_spec.risk, ToolRisk.REVERSIBLE)

        # 4x3 Matrix checks
        for r in (ToolRisk.READ, ToolRisk.REVERSIBLE, ToolRisk.CODE, ToolRisk.DESTRUCTIVE):
            self.assertTrue(needs_confirmation(r, mode="review"))

        self.assertFalse(needs_confirmation(ToolRisk.READ, mode="default"))
        self.assertTrue(needs_confirmation(ToolRisk.REVERSIBLE, mode="default"))
        self.assertTrue(needs_confirmation(ToolRisk.CODE, mode="default"))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE, mode="default"))

        self.assertFalse(needs_confirmation(ToolRisk.READ, mode="auto"))
        self.assertFalse(needs_confirmation(ToolRisk.REVERSIBLE, mode="auto"))
        self.assertTrue(needs_confirmation(ToolRisk.CODE, mode="auto"))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE, mode="auto"))

        self.assertFalse(needs_confirmation(ToolRisk.READ, mode="turbo"))
        self.assertFalse(needs_confirmation(ToolRisk.REVERSIBLE, mode="turbo"))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE, mode="turbo"))
        self.assertTrue(needs_confirmation(ToolRisk.IRREVERSIBLE, mode="turbo"))

        temp_layer_script = (
            "mem = QgsVectorLayer('Point?crs=EPSG:4326', 'tmp_pts', 'memory')\n"
            "QgsProject.instance().addMapLayer(mem)\n"
        )
        disk_delete_script = "import os\nos.remove('perm.gpkg')\n"
        self.assertTrue(is_turbo_safe_pyqgis_script(temp_layer_script))
        self.assertFalse(is_destructive_pyqgis_script(temp_layer_script))
        self.assertFalse(
            needs_confirmation(
                ToolRisk.CODE, mode="turbo", tool_name="run_pyqgis_script", args={"code": temp_layer_script}
            )
        )
        self.assertTrue(
            needs_confirmation(
                ToolRisk.CODE, mode="turbo", tool_name="run_pyqgis_script", args={"code": disk_delete_script}
            )
        )

        # ACP client auto-approves remove_layer in Auto and Turbo
        for mode in ("auto", "turbo"):
            set_permission_mode(mode)
            client = AcpClient()
            emitted = []
            responded = []
            client.permissionRequested.connect(lambda rid, t, o: emitted.append((rid, t, o)))
            client.respond_permission = lambda rid, oid: responded.append((rid, oid))
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 9,
                    "method": "session/request_permission",
                    "params": {
                        "title": "remove_layer [reversible]",
                        "options": [{"optionId": "allow", "kind": "allow_once"}],
                    },
                }
            )
            self.assertEqual(emitted, [])
            self.assertEqual(responded, [(9, "allow")])

        # Zero "Tier 3" jargon in any UI string
        for s in collect_ui_source_strings():
            self.assertNotIn("Tier 3", s)

        c_rev = PermissionCard(1, "remove_layer [reversible]", [{"optionId": "allow", "kind": "allow_once"}])
        c_del = PermissionCard(2, "delete_field [destructive]", [{"optionId": "allow", "kind": "allow_once"}])
        try:
            self.assertEqual(c_rev.tier, TIER_MODIFY)
            self.assertEqual(c_rev.tier_label.text(), "Reversible Project Edit")
            self.assertEqual(c_rev.approve_button.text(), "Allow")
            self.assertEqual(c_rev.reject_button.text(), "Deny")
            self.assertEqual(c_del.tier, TIER_DESTRUCTIVE)
            self.assertEqual(c_del.tier_label.text(), "Permanent Disk Change")
            self.assertEqual(c_del.approve_button.text(), "Allow Delete")
        finally:
            c_rev.deleteLater()
            c_del.deleteLater()

    def test_q03_custom_toast_retired_and_native_notify_with_header_fallback(self):
        self.assertFalse((REPO_ROOT / "aigis" / "ui" / "notification_toast.py").exists())
        with patch("aigis.ui.native_notify._is_headless_platform", return_value=True):
            self.assertFalse(send_native_notification("AIGIS", "Done", kind="info"))

        dock = AigisDock()
        try:
            with patch("aigis.ui.dock.send_native_notification", return_value=False):
                dock._notify_user("AIGIS", "Task complete", kind="info")
                self.assertFalse(dock.header_notice_badge.isHidden())
                self.assertEqual(dock.header_notice_badge.text(), "Done")
                self.assertTrue(dock._header_badge_timer.isActive())
                dock._header_badge_timer.stop()
        finally:
            dock.close()
            dock.deleteLater()

    def test_q04_non_locking_dock_width_below_280px(self):
        dock = AigisDock()
        ldock = AigisLayoutDock()
        try:
            self.assertEqual(dock.minimumWidth(), 0)
            self.assertEqual(dock.minimumSizeHint().width(), 0)
            self.assertEqual(ldock.minimumWidth(), 0)
            self.assertEqual(ldock.minimumSizeHint().width(), 0)

            for w in (360, 280, 230):
                dock.resize(w, 700)
                dock._container.resize(w, 700)
                dock._apply_responsive_composer(w)
                if dock._container.layout() is not None:
                    dock._container.layout().activate()
                self.assertLessEqual(dock._container.minimumSizeHint().width(), 220)

            self.assertTrue(dock._ultra_compact_composer)
            self.assertEqual(dock.permission_button.text(), "")
            self.assertFalse(dock.permission_button.icon().isNull())
        finally:
            dock.close()
            dock.deleteLater()
            ldock.close()
            ldock.deleteLater()

    def test_q05_portable_skill_scanner_settings_tab_and_dual_backend_injection(self):
        # 5 real built-in SKILL.md files
        for name in ("inspect-layers", "buffer-qa", "crs-check", "style-map", "layout-a3"):
            p = REPO_ROOT / "aigis" / "skills" / name / "SKILL.md"
            self.assertTrue(p.is_file(), f"Missing built-in {p}")

        meta, body = parse_skill_frontmatter(
            '---\nname: sample-skill\ndescription: >\n  Line one\n  line two.\n---\n# Body\nDo X.'
        )
        self.assertEqual(meta["name"], "sample-skill")
        self.assertEqual(meta["description"], "Line one line two.")
        self.assertIn("Do X.", body)

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            proj_dir = Path(tmp) / "proj"
            custom_dir = Path(tmp) / "custom"
            (fake_home / ".gemini" / "config" / "skills" / "user-skill").mkdir(parents=True)
            (fake_home / ".gemini" / "config" / "skills" / "user-skill" / "SKILL.md").write_text(
                "---\nname: user-skill\ndescription: User home skill.\n---\nFollow user rules.",
                encoding="utf-8",
            )
            (proj_dir / ".aigis" / "skills" / "proj-skill").mkdir(parents=True)
            (proj_dir / ".aigis" / "skills" / "proj-skill" / "SKILL.md").write_text(
                "---\nname: proj-skill\ndescription: Project skill.\n---\nFollow project rules.",
                encoding="utf-8",
            )
            (custom_dir / "custom-skill").mkdir(parents=True)
            (custom_dir / "custom-skill" / "SKILL.md").write_text(
                "---\nname: custom-skill\ndescription: Custom folder skill.\n---\nFollow custom rules.",
                encoding="utf-8",
            )

            with patch("aigis.storage.skills.Path.home", return_value=fake_home):
                found = discover_skills(project_dir=str(proj_dir), custom_dirs=[str(custom_dir)])
            by_name = {s.name: s for s in found}
            self.assertEqual(by_name["buffer-qa"].source, "Built-in")
            self.assertEqual(by_name["user-skill"].source, "User")
            self.assertEqual(by_name["custom-skill"].source, "User")
            self.assertEqual(by_name["proj-skill"].source, "Project")

            block_byok = build_skill_injection_block([by_name["user-skill"]], for_acp=False)
            block_acp = build_skill_injection_block([by_name["user-skill"]], for_acp=True)
            self.assertIn("Follow user rules.", block_byok)
            self.assertIn("/user-skill", block_acp)

        # Settings -> Skills 7th tab + Always/Manual toggle
        dlg = SettingsDialog(initial_tab=TAB_SKILLS)
        try:
            self.assertEqual(dlg.tabs.count(), 7)
            self.assertEqual(dlg.tabs.currentIndex(), TAB_SKILLS)
            self.assertEqual(dlg.tabs.tabText(TAB_SKILLS), "Skills")
            self.assertGreaterEqual(len(dlg._skill_toggle_buttons), 5)
            dlg.skills_search_edit.setText("buffer-qa")
            self.assertEqual(len(dlg._skill_toggle_buttons), 1)
            dlg._skill_toggle_buttons[0][1].click()
            dlg._on_accept()
            self.assertIn("buffer-qa", load_config().always_on_skills)
        finally:
            dlg.close()
            dlg.deleteLater()

        # Dual backend injection from AigisDock._on_send_clicked()
        dock = AigisDock()
        fake_be = _DummyBackend()
        dock._backend = fake_be
        dock._auto_started = True
        try:
            dock.input.insert_mention(
                {"id": "skill:crs-check", "name": "crs-check", "entity_type": "skill", "trigger": "/"},
                trailing_space=True,
            )
            cur = dock.input.textCursor()
            cur.insertText("Check CRS")
            dock.input.setTextCursor(cur)
            dock._on_send_clicked()
            self.assertEqual(len(fake_be.sent_prompts), 1)
            self.assertIn("[Active Agent Skill: /crs-check", fake_be.sent_prompts[0])
            self.assertIn("[Active Agent Skill: /buffer-qa", fake_be.sent_prompts[0])
            self.assertGreater(dock._last_skill_tokens, 0)
        finally:
            dock.close()
            dock.deleteLater()

    def test_q06_living_topography_welcome_canvas_transparent_emblem_and_provider_icons(self):
        # 58/58 WCAG AA check from contrast_v3.json spec
        contrast_file = Path(r"E:\APT.SPACES\AIGIS - UI UX PLAN\04_AIGIS_Redesign_v3\assets\contrast_v3.json")
        if contrast_file.is_file():
            data = json.loads(contrast_file.read_text(encoding="utf-8"))
            self.assertEqual(data["total"], 58)
            self.assertEqual(data["passed"], 58)
            self.assertEqual(data["failed"], 0)

        # Light & Dark palette tokens match Living Topography
        self.assertEqual(card_colors(False)["ui"]["surface"], "#F0F5FA")
        self.assertEqual(card_colors(False)["user"]["bg"], "#E2F0FA")
        self.assertEqual(card_colors(True)["ui"]["surface"], "#08111F")
        self.assertEqual(card_colors(True)["user"]["bg"], "#0F2A3A")

        # Transparent Light Mode emblem (corner pixels must be transparent alpha == 0)
        emblem = brand_emblem_pixmap(56)
        self.assertFalse(emblem.isNull())
        img = emblem.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        self.assertEqual(img.pixelColor(0, 0).alpha(), 0)

        # WelcomeCanvas respects animation mode and pauses when hidden
        dock = AigisDock()
        try:
            self.assertIsInstance(dock._welcome_widget, WelcomeCanvas)
            self.assertEqual(dock._welcome_chips, [])
            self.assertIn("mapping", dock._welcome_title.text())
            dock._welcome_widget.set_animation_mode("off")
            self.assertFalse(dock._welcome_widget.is_animating())
            dock._hide_welcome()
            self.assertIsNone(dock._welcome_widget)
        finally:
            dock.close()
            dock.deleteLater()

        # Provider silhouette icons
        self.assertEqual(resolve_provider_icon_name(preset="Antigravity", model_name="Auto"), "provider_antigravity")
        self.assertEqual(resolve_provider_icon_name(model_name="Claude Sonnet"), "provider_claude")
        self.assertEqual(resolve_provider_icon_name(model_name="Gemini Neon"), "provider_gemini")
        self.assertEqual(resolve_provider_icon_name(provider="openai", model_name="gpt-4o"), "provider_openai")
        self.assertEqual(resolve_provider_icon_name(provider="openai_compatible", model_name="llama3.2"), "provider_ollama")
        self.assertEqual(resolve_provider_icon_name(preset="GitHub Copilot"), "provider_copilot")
        self.assertEqual(resolve_provider_icon_name(preset="Codex"), "provider_codex")

    def test_audit_v160_welcome_full_height_reticle_header_model_pill_and_fallback_chips(self):
        dock = AigisDock()
        try:
            dock._on_models_updated(
                [{"id": "gemini-4-neon-medium", "name": "Gemini 4 Neon (Medium)"}],
                "gemini-4-neon-medium",
                persist=False,
            )
            dock.setFloating(True)
            for w in (360, 280, 230):
                dock.resize(w, 720)
                dock.show()
                QApplication.processEvents()
                QApplication.processEvents()
                self.assertIsNotNone(dock._welcome_widget)
                self.assertGreaterEqual(
                    dock._welcome_widget.height(),
                    dock.scroll_area.viewport().height() - 2,
                    f"WelcomeCanvas not full height at {w}px",
                )
                icon_lbl = dock._welcome_widget.findChild(object, "AigisWelcomeIcon")
                self.assertIs(dock._welcome_widget._anchor_widget, icon_lbl)
                if w == 360:
                    self.assertGreaterEqual(
                        dock.status_label.width(),
                        dock.status_label.sizeHint().width(),
                    )
                    self.assertGreaterEqual(
                        dock.model_button.width(),
                        dock.model_button.sizeHint().width(),
                    )
                    self.assertEqual(dock.model_button.model_part, "Neon")
                    self.assertEqual(dock.model_button.effort_part, "Medium")
                elif w == 280:
                    self.assertEqual(dock.model_button.model_part, "Neon")
                    self.assertGreaterEqual(dock.model_button.width(), 60)

            dock.show_header_badge("Done", kind="info", duration_ms=4000)
            QApplication.processEvents()
            self.assertGreaterEqual(
                dock.header_notice_badge.width(),
                dock.header_notice_badge.sizeHint().width(),
            )
            dock._header_badge_timer.stop()
        finally:
            dock.close()
            dock.deleteLater()

        # MessageCard fallback parser without explicit mentions arg (must skip email/URL)
        card = MessageCard(
            "user",
            'Add a 50 m buffer on @"Batas Administrasi" and run /buffer-qa; email a@b.co https://x.dev/a',
        )
        try:
            plain = card.browser.document().toPlainText()
            self.assertEqual(plain.count(OBJECT_REPLACEMENT_CHAR), 2)
            self.assertIn("a@b.co", plain)
            self.assertIn("https://x.dev/a", plain)
        finally:
            card.deleteLater()

        # PermissionCard normalizes contradictory [destructive] tag on remove_layer
        pcard = PermissionCard(
            99,
            "remove_layer [destructive]",
            [{"optionId": "allow", "kind": "allow_once"}],
        )
        try:
            self.assertEqual(pcard.tier, TIER_MODIFY)
            self.assertIn("remove_layer [reversible]", pcard.prompt_label.text())
        finally:
            pcard.deleteLater()

        # Native OS notifications suppressed under unittest
        self.assertFalse(send_native_notification("AIGIS", "Done", kind="info"))


if __name__ == "__main__":
    unittest.main()
