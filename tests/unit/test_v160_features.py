"""Unit tests covering all AIGIS v1.6.0 Redesign v2 features and acceptance criteria (AC-01 to AC-12)."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from qgis.PyQt.QtCore import QEvent, Qt
from qgis.PyQt.QtGui import QFontMetrics, QKeyEvent, QTextCursor
from qgis.PyQt.QtWidgets import QApplication, QSizePolicy
from qgis.core import QgsApplication, QgsSettings

from aigis.bridge.acp_client import AcpClient
from aigis.i18n.translator import SUPPORTED_LANGUAGES
from aigis.storage.settings import load_config, set_permission_mode
from aigis.tools.executor import needs_confirmation
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec
from aigis.ui.bug_report import (
    build_system_info_text,
    collect_debug_info,
    read_plugin_version,
    sanitize_path,
)
from aigis.ui.composer_widgets import (
    clean_model_family_name,
    format_model_effort_parts,
)
from aigis.ui.dock import (
    AigisDock,
    build_mention_candidates,
    detect_layer_mention_type,
)
from aigis.ui.icons import svg_icon, svg_pixmap
from aigis.ui.permission_card import (
    TIER_DESTRUCTIVE,
    TIER_MODIFY,
    TIER_READ,
    PermissionCard,
    classify_risk_tier,
    tier_palette,
    tier_requires_confirmation,
)
from aigis.ui.settings_dialog import (
    SIDEBAR_SETTING_KEY,
    SIDEBAR_WIDTH_COLLAPSED,
    SIDEBAR_WIDTH_EXPANDED,
    SettingsDialog,
    sidebar_collapsed_setting,
)
from aigis.ui.theme import (
    FONT_FAMILY,
    MENTION_TYPES,
    card_colors,
    context_ring_colors,
    contrast_ratio,
    load_ui_fonts,
    mention_colors,
    ui_font,
)
from tests.unit.test_i18n import collect_ui_source_strings

EXPECTED_46_ICONS = (
    "arrow_down", "attach", "bolt", "bug", "check", "chevron_down", "chevron_right",
    "close", "context_compact", "copy", "edit", "file_raster", "file_tabular",
    "file_vector", "history", "image", "mention_layer", "mention_line",
    "mention_point", "mention_polygon", "mention_raster", "mention_skill",
    "nav_about", "nav_apikey", "nav_cli", "nav_general", "nav_help", "nav_skills", "nav_users",
    "perm_auto", "perm_default", "perm_review", "perm_turbo", "plus",
    "provider_anthropic", "provider_antigravity", "provider_claude", "provider_codex",
    "provider_copilot", "provider_gemini", "provider_ollama", "provider_openai",
    "quote",
    "refresh", "retry", "send", "settings", "shield", "sidebar_toggle",
    "step_err", "step_ok", "step_run", "stop", "trash", "undo",
)

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2728\u26A1\u2705"
    "]"
)


class _FakeBackend:
    status = "ready"
    is_running = True

    def __init__(self):
        self.compacted = 0

    def __getattr__(self, _name):
        class _Sig:
            def connect(self, *_a):
                pass

            def disconnect(self, *_a):
                pass

        return _Sig()

    def compact_context(self, summary: str = "") -> bool:
        self.compacted += 1
        return True


class V160FeaturesTests(unittest.TestCase):
    """Comprehensive verification suite for AIGIS v1.6.0 Redesign v2."""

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
            "backend": s.value("aigis/backend", "acp", type=str),
            "preset": s.value("aigis/acp_preset", "Antigravity", type=str),
            "collapsed": s.value(SIDEBAR_SETTING_KEY, False, type=bool),
        }
        s.setValue("aigis/ui_theme", "light")
        s.setValue("aigis/permission_mode", "default")
        s.setValue("aigis/ui_language", "en")

    def tearDown(self):
        s = QgsSettings()
        s.setValue("aigis/ui_theme", self._saved["theme"])
        s.setValue("aigis/permission_mode", self._saved["perm"])
        s.setValue("aigis/ui_language", self._saved["lang"])
        s.setValue("aigis/backend", self._saved["backend"])
        s.setValue("aigis/acp_preset", self._saved["preset"])
        s.setValue(SIDEBAR_SETTING_KEY, self._saved["collapsed"])

    def test_ac01_46_curated_svg_icons_and_zero_emoji_or_em_dash(self):
        icons_dir = REPO_ROOT / "aigis" / "icons" / "ui"
        svg_files = sorted(p.stem for p in icons_dir.glob("*.svg"))
        self.assertGreaterEqual(len(svg_files), 56)
        for name in EXPECTED_46_ICONS:
            self.assertIn(name, svg_files)
            raw = (icons_dir / f"{name}.svg").read_text(encoding="utf-8")
            self.assertIn("#12192c", raw.lower(), f"{name}.svg missing #12192c base")
            self.assertFalse(svg_pixmap(name, "#0F172A", 16).isNull())
            self.assertFalse(svg_icon(name, "#EEF2F6", 16).isNull())

        for ui_str in collect_ui_source_strings():
            self.assertNotIn("\u2014", ui_str, f"Em dash in UI string: {ui_str!r}")
            self.assertIsNone(EMOJI_RE.search(ui_str), f"Emoji in UI string: {ui_str!r}")

        i18n_dir = REPO_ROOT / "aigis" / "i18n"
        for code, _label in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            data = json.loads((i18n_dir / f"{code}.json").read_text(encoding="utf-8"))
            for k, v in data.items():
                self.assertNotIn("\u2014", v, f"Em dash in {code}.json for {k!r}: {v!r}")

    def test_ac02_single_plus_jakarta_sans_font_tabular_nums_and_no_monospace(self):
        fonts_dir = REPO_ROOT / "aigis" / "fonts"
        ttf_files = sorted(p.name for p in fonts_dir.glob("*.ttf"))
        self.assertEqual(len(ttf_files), 7)
        self.assertTrue(load_ui_fonts())
        self.assertEqual(FONT_FAMILY, "Plus Jakarta Sans")

        fm_reg = QFontMetrics(ui_font(20, bold=False))
        self.assertEqual(
            fm_reg.horizontalAdvance("1111"),
            fm_reg.horizontalAdvance("0000"),
            "Tabular figures (tnum) must align digits equally",
        )

        from fontTools.ttLib import TTFont

        weights_found: set[int] = set()
        for ttf_path in sorted(fonts_dir.glob("*.ttf")):
            tt = TTFont(str(ttf_path))
            weights_found.add(int(tt["OS/2"].usWeightClass))
            cmap = tt.getBestCmap()
            advances = {tt["hmtx"][cmap[cp]][0] for cp in range(0x30, 0x3A)}
            self.assertEqual(
                len(advances),
                1,
                f"{ttf_path.name} digits 0-9 must share identical tabular advance width",
            )
            tt.close()
        self.assertEqual(weights_found, {200, 300, 400, 500, 600, 700, 800})

        for py_file in sorted((REPO_ROOT / "aigis" / "ui").glob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            self.assertNotIn("Consolas", src, f"{py_file.name} still references Consolas")
            self.assertNotIn("monospace", src, f"{py_file.name} still references monospace")
            self.assertNotIn("fonts.googleapis.com", src)

    def test_ac03_ac06_ac09_composer_single_row_model_effort_perm_and_280_reflow(self):
        self.assertEqual(clean_model_family_name("Gemini 4 Neon"), "Gemini Neon")
        self.assertEqual(
            format_model_effort_parts("Gemini 4 Neon (Medium)"),
            ("Neon", "Medium"),
        )
        self.assertEqual(
            format_model_effort_parts("Gemini 4 Neon (Medium)", compact=True),
            ("Neon", "Med"),
        )

        dock = AigisDock()
        try:
            self.assertFalse(hasattr(dock, "context_bar"))
            self.assertEqual(
                dock.permission_button.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Maximum,
            )
            self.assertEqual(
                dock.model_button.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Maximum,
            )

            dock._on_models_updated(
                [{"id": "gemini-4-neon-medium", "name": "Gemini 4 Neon (Medium)"}],
                "gemini-4-neon-medium",
                persist=False,
            )
            self.assertEqual(dock.model_button.model_part, "Neon")
            self.assertEqual(dock.model_button.effort_part, "Medium")
            self.assertNotIn("4", dock.model_button.text())

            for mode_id, expected_label in (
                ("review", "Request Review ▾"),
                ("default", "Default ▾"),
                ("auto", "Auto ▾"),
                ("turbo", "Turbo ▾"),
            ):
                dock.set_permission_mode(mode_id)
                self.assertEqual(load_config().permission_mode, mode_id)
                self.assertEqual(dock.permission_button.text(), expected_label)

            # Test layout geometry at 360 px and minimum 280 px (including longest label Request Review)
            # Activate layouts offscreen without dock.show() so headless qgis.testing.start_app() stays stable.
            dock.set_permission_mode("review")
            for target_w in (360, 280):
                dock.resize(target_w, 720)
                dock._container.resize(target_w, 720)
                dock._apply_responsive_composer(target_w)
                if dock._container.layout() is not None:
                    dock._container.layout().activate()
                if dock._body_layout is not None:
                    dock._body_layout.activate()
                if dock._comp_layout is not None:
                    dock._comp_layout.activate()
                QApplication.processEvents()
                comp_w = dock.composer_frame.width()
                self.assertLessEqual(comp_w, target_w)
                controls = [
                    dock.attach_button,
                    dock.model_button,
                    dock.permission_button,
                    dock.context_ring_button,
                    dock.send_button,
                ]
                prev_right = -1
                for ctrl in controls:
                    self.assertFalse(ctrl.isHidden())
                    geo = ctrl.geometry()
                    self.assertGreaterEqual(geo.left(), 0)
                    self.assertLessEqual(
                        geo.right(),
                        comp_w,
                        f"{ctrl.objectName()} overflows composer ({geo.right()} > {comp_w}) at {target_w}px",
                    )
                    self.assertGreaterEqual(
                        geo.left(),
                        prev_right,
                        f"{ctrl.objectName()} overlaps previous control at {target_w}px",
                    )
                    prev_right = geo.right()
                if target_w == 280:
                    self.assertEqual(dock.model_button.effort_part, "Med")
                    self.assertEqual(dock.permission_button.text(), "Review")
        finally:
            dock.close()
            dock.deleteLater()

    def test_ac04_two_stage_attach_4_categories_and_2_dialog_filters(self):
        dock = AigisDock()
        try:
            cats = dock.build_attach_categories()
            self.assertEqual(
                [c["id"] for c in cats],
                ["images", "vector", "raster", "tabular"],
            )
            for cat in cats:
                flt = dock.build_attach_dialog_filter(cat["id"])
                parts = flt.split(";;")
                self.assertEqual(len(parts), 2, f"Expected exactly 2 filters, got: {flt}")
                self.assertTrue(parts[0].startswith(cat["label"]))
                self.assertIn("All Supported Files", parts[1])

            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tf:
                csv_path = tf.name
                tf.write(b"id,name\n1,Desa\n")
            try:
                captured_filters = []

                def _fake_dialog(_parent, _title, _cwd, filter_str):
                    captured_filters.append(filter_str)
                    return ([csv_path], filter_str.split(";;")[0])

                with patch("aigis.ui.dock.QFileDialog.getOpenFileNames", side_effect=_fake_dialog):
                    staged = dock._open_attach_file_dialog("tabular")
                self.assertEqual(len(captured_filters), 1)
                self.assertEqual(len(captured_filters[0].split(";;")), 2)
                self.assertEqual(len(staged), 1)
                self.assertEqual(len(dock._staged_attachments), 1)
            finally:
                if os.path.exists(csv_path):
                    os.remove(csv_path)
        finally:
            dock.close()
            dock.deleteLater()

    def test_ac05_context_ring_segmented_popover_compact_and_hidden_usage(self):
        QgsSettings().setValue("aigis/backend", "acp")
        QgsSettings().setValue("aigis/acp_preset", "GitHub Copilot")
        dock = AigisDock()
        fake = _FakeBackend()
        dock._backend = fake
        try:
            self.assertEqual(dock.context_ring_button.width(), 24)
            self.assertEqual(dock.context_ring_button.height(), 24)
            dock._context_tokens = 385_000
            dock._context_estimated = True
            dock._turn_count = 3
            dock._refresh_usage_label()

            self.assertEqual(dock.context_ring_button.level, "warn")
            self.assertGreater(dock.context_ring_button.percentage, 70.0)
            self.assertTrue(dock.context_popup.usage_section.isHidden())
            self.assertTrue(dock.context_popup.instr_value_label.text())
            self.assertTrue(dock.context_popup.conv_value_label.text())
            self.assertEqual(dock.context_popup.free_value_label.text(), "127k")

            dock.set_quota_usage("Weekly quota: 80% remaining")
            self.assertFalse(dock.context_popup.usage_section.isHidden())
            dock.set_quota_usage(None)
            self.assertTrue(dock.context_popup.usage_section.isHidden())

            dock.compact_button.click()
            self.assertEqual(fake.compacted, 1)
        finally:
            dock.close()
            dock.deleteLater()

    def test_ac07_ac08_atomic_colored_mentions_6_types_and_single_backspace_delete(self):
        self.assertEqual(
            MENTION_TYPES,
            ("skill", "layer", "point", "line", "polygon", "raster"),
        )
        layers = [
            {"id": "l_poly", "name": "Batas Administrasi", "entity_type": "polygon", "selected": 2},
            {"id": "l_line", "name": "jalan_arteri", "entity_type": "line", "selected": 0},
            {"id": "l_pt", "name": "titik_kontrol", "entity_type": "point", "selected": 0},
            {"id": "l_ras", "name": "dem_sesayap.tif", "entity_type": "raster", "selected": 0},
            {"id": "l_gen", "name": "catatan_wilayah", "entity_type": "layer", "selected": 0},
        ]
        for lyr in layers:
            self.assertEqual(detect_layer_mention_type(lyr), lyr["entity_type"])

        skill_cands = build_mention_candidates([], None, "buffer", trigger="/")
        self.assertGreaterEqual(len(skill_cands), 1)
        self.assertEqual(skill_cands[0]["entity_type"], "skill")

        dock = AigisDock()
        try:
            with patch.object(dock, "_loaded_layers_snapshot", return_value=(layers, "l_poly")):
                dock.input.setPlainText("Buffer @")
                cur = dock.input.textCursor()
                cur.movePosition(QTextCursor.MoveOperation.End)
                dock.input.setTextCursor(cur)
                dock._update_mention_popup()

                self.assertEqual(dock.mention_popup.count(), 5)
                for i in range(dock.mention_popup.count()):
                    self.assertFalse(dock.mention_popup.item(i).icon().isNull())

                first_item = dock.mention_popup.item(0)
                self.assertIn("Batas Administrasi", first_item.text())
                self.assertTrue(dock._insert_mention_item(first_item))

                ser = dock.input.serialize()
                self.assertEqual(ser["text"], 'Buffer @"Batas Administrasi" ')
                self.assertEqual(len(ser["mentions"]), 1)
                self.assertEqual(ser["mentions"][0]["entity_type"], "polygon")
                self.assertEqual(ser["mentions"][0]["name"], "Batas Administrasi")

                # Place cursor immediately after the atomic mention token and send 1x Backspace
                raw_doc = dock.input.document_plain_text()
                chip_idx = raw_doc.index("\ufffc")
                cur = dock.input.textCursor()
                cur.setPosition(chip_idx + 1)
                dock.input.setTextCursor(cur)
                ev_bs = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_Backspace,
                    Qt.KeyboardModifier.NoModifier,
                )
                dock.input.keyPressEvent(ev_bs)

                after_bs = dock.input.serialize()
                self.assertEqual(after_bs["mentions"], [])
                self.assertNotIn("Batas", after_bs["text"])
                self.assertEqual(after_bs["text"], "Buffer  ")

                # Also test 1x Delete immediately before an atomic skill mention
                dock.input.clear()
                dock.input.insert_mention(
                    {"id": "skill:buffer-qa", "name": "buffer-qa", "entity_type": "skill", "trigger": "/"},
                    trailing_space=False,
                )
                self.assertEqual(dock.input.toPlainText(), "/buffer-qa")
                cur2 = dock.input.textCursor()
                cur2.setPosition(0)
                dock.input.setTextCursor(cur2)
                ev_del = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_Delete,
                    Qt.KeyboardModifier.NoModifier,
                )
                dock.input.keyPressEvent(ev_del)
                self.assertEqual(dock.input.toPlainText(), "")
                self.assertEqual(dock.input.mentions(), [])
        finally:
            dock.close()
            dock.deleteLater()

    def test_three_tier_permission_card_and_turbo_never_bypasses_tier3(self):
        reg = ToolRegistry()
        reg.register(ToolSpec("inspect_layers", "read", {}, lambda _a: {}, risk=ToolRisk.READ))
        reg.register(ToolSpec("apply_style", "mod", {}, lambda _a: {}, risk=ToolRisk.REVERSIBLE))
        reg.register(ToolSpec("delete_field", "del", {}, lambda _a: {}, risk=ToolRisk.DESTRUCTIVE))

        self.assertEqual(classify_risk_tier("inspect_layers", registry=reg), TIER_READ)
        self.assertEqual(classify_risk_tier("apply_style", registry=reg), TIER_MODIFY)
        self.assertEqual(classify_risk_tier("delete_field", registry=reg), TIER_DESTRUCTIVE)

        self.assertTrue(tier_requires_confirmation(TIER_READ, "review"))
        self.assertFalse(tier_requires_confirmation(TIER_READ, "default"))
        self.assertTrue(tier_requires_confirmation(TIER_MODIFY, "review"))
        self.assertFalse(tier_requires_confirmation(TIER_MODIFY, "turbo"))
        self.assertTrue(tier_requires_confirmation(TIER_DESTRUCTIVE, "turbo"))
        self.assertTrue(needs_confirmation(ToolRisk.DESTRUCTIVE, mode="turbo"))
        self.assertTrue(needs_confirmation(ToolRisk.CODE, mode="turbo"))

        # AcpClient in Turbo mode must still emit permissionRequested for permanent disk/data deletion
        set_permission_mode("turbo")
        client = AcpClient()
        emitted = []
        responded = []
        client.permissionRequested.connect(lambda rid, t, o: emitted.append((rid, t, o)))
        client.respond_permission = lambda rid, oid: responded.append((rid, oid))
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 77,
                "method": "session/request_permission",
                "params": {
                    "title": "delete_field [destructive]",
                    "options": [{"optionId": "allow", "kind": "allow_once"}],
                },
            }
        )
        self.assertEqual(len(emitted), 1)
        self.assertEqual(responded, [])

        card3 = PermissionCard(
            77,
            "delete_field [destructive]",
            [
                {"optionId": "allow", "kind": "allow_once"},
                {"optionId": "reject", "kind": "reject_once"},
            ],
        )
        try:
            self.assertEqual(card3.tier, TIER_DESTRUCTIVE)
            self.assertEqual(card3.approve_button.text(), "Allow Delete")
            self.assertEqual(card3.reject_button.text(), "Deny")
            decisions = []
            card3.decided.connect(lambda rid, oid: decisions.append((rid, oid)))
            ev_esc = QKeyEvent(
                QEvent.Type.KeyPress,
                Qt.Key.Key_Escape,
                Qt.KeyboardModifier.NoModifier,
            )
            card3.keyPressEvent(ev_esc)
            self.assertEqual(decisions, [(77, "reject")])
        finally:
            card3.deleteLater()

    def test_ac10_ac12_settings_collapsible_sidebar_about_tab_and_sanitization(self):
        QgsSettings().setValue(SIDEBAR_SETTING_KEY, False)
        dlg = SettingsDialog(initial_tab=6)
        try:
            self.assertEqual(dlg.tabs.count(), 7)
            self.assertEqual(dlg.tabs.currentIndex(), 6)
            self.assertEqual(dlg.tabs.tabText(6), "About")
            self.assertFalse(dlg.sidebar_collapsed)
            self.assertEqual(dlg.sidebar.width(), SIDEBAR_WIDTH_EXPANDED)
            self.assertEqual(dlg.rail_buttons[6].text(), "About")
            self.assertEqual(dlg.rail_buttons[6].toolTip(), "")

            dlg.toggle_sidebar()
            self.assertTrue(dlg.sidebar_collapsed)
            self.assertTrue(sidebar_collapsed_setting())
            self.assertEqual(dlg.sidebar.width(), SIDEBAR_WIDTH_COLLAPSED)
            self.assertEqual(dlg.rail_buttons[6].text(), "")
            self.assertEqual(dlg.rail_buttons[6].toolTip(), "About")

            meta_ver = read_plugin_version()
            self.assertEqual(meta_ver, "1.6.0")
            self.assertIn("1.6.0", dlg.about_version_lbl.text())
            self.assertNotIn("1.5.1", dlg.about_version_lbl.text())

            dlg._on_copy_system_info()
            copied = QApplication.clipboard().text()
            self.assertIn("AIGIS: 1.6.0", copied)
            self.assertIn("<QGIS_PROFILE>", copied)
            self.assertIn("<USER_HOME>", copied)
            self.assertEqual(dlg.about_copy_btn.text(), "Copied")
        finally:
            dlg.close()
            dlg.deleteLater()

        dlg_reopen = SettingsDialog()
        try:
            self.assertTrue(dlg_reopen.sidebar_collapsed)
            self.assertEqual(dlg_reopen.sidebar.width(), SIDEBAR_WIDTH_COLLAPSED)
        finally:
            dlg_reopen.close()
            dlg_reopen.deleteLater()

        san = sanitize_path(
            r"Profile at C:\Users\Tester\AppData\Roaming\QGIS\profiles\default and C:\Users\Tester\proj.qgz",
            home=r"C:\Users\Tester",
            profile=r"C:\Users\Tester\AppData\Roaming\QGIS\profiles\default",
        )
        self.assertNotIn("Tester", san)
        self.assertIn("<QGIS_PROFILE>", san)
        self.assertIn("<USER_HOME>", san)

        sys_txt = build_system_info_text(
            home=r"C:\Users\Tester",
            profile=r"C:\Users\Tester\AppData\Roaming\QGIS\profiles\default",
            plugin_dir=r"C:\Users\Tester\AppData\Roaming\QGIS\profiles\default\python\plugins\aigis",
        )
        self.assertNotIn("Tester", sys_txt)
        self.assertIn("<QGIS_PROFILE>", sys_txt)
        self.assertIn("<USER_HOME>", sys_txt)

        dbg = collect_debug_info("ACP", last_error="key=sk-secret1234567890")
        self.assertIn("AIGIS: 1.6.0", dbg)
        self.assertNotIn("sk-secret1234567890", dbg)

        # Audit rule: Ctrl+Alt+G must never be reintroduced, and 1.5.1 must not be hardcoded
        for py_file in [REPO_ROOT / "aigis" / "plugin.py", *sorted((REPO_ROOT / "aigis" / "ui").glob("*.py"))]:
            code = py_file.read_text(encoding="utf-8")
            self.assertNotIn("Ctrl+Alt+G", code, f"{py_file.name} reintroduced Ctrl+Alt+G")
            self.assertNotIn("1.5.1", code, f"{py_file.name} hardcodes 1.5.1")

    def test_ac11_wcag_aa_contrast_across_light_and_dark_tokens(self):
        for dark in (False, True):
            pal = card_colors(dark)
            u = pal["ui"]
            self.assertGreaterEqual(contrast_ratio(u["text"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["text"], u["surface"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["muted"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["on_accent"], u["accent"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["link"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["focus"], u["panel"]), 3.0)
            self.assertGreaterEqual(contrast_ratio(u["border_ui"], u["panel"]), 3.0)

            for mtype, mc in mention_colors(dark).items():
                self.assertGreaterEqual(
                    contrast_ratio(mc["fg"], mc["bg"]),
                    4.5,
                    f"Mention {mtype} dark={dark} failed WCAG AA",
                )

            ring = context_ring_colors(dark)
            for key in ("normal", "warn", "crit"):
                self.assertGreaterEqual(
                    contrast_ratio(ring[key], u["panel"]),
                    3.0,
                    f"Context ring {key} dark={dark} failed UI 3:1",
                )

            for tier in (TIER_READ, TIER_MODIFY, TIER_DESTRUCTIVE):
                tp = tier_palette(dark, tier)
                self.assertGreaterEqual(contrast_ratio(tp["text"], tp["bg"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(tp["solid_text"], tp["solid"]), 4.5)


if __name__ == "__main__":
    unittest.main()
