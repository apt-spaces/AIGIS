"""Unit tests covering AIGIS v1.6.1 review fixes (Q-01 through Q-10)."""

import configparser
import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from qgis.PyQt.QtCore import QEvent, QPoint, Qt
from qgis.PyQt.QtGui import QFontMetrics, QImage, QKeyEvent, QTextCharFormat, QTextCursor
from qgis.PyQt.QtWidgets import QApplication
from qgis.core import QgsApplication, QgsSettings

from aigis.i18n.translator import SUPPORTED_LANGUAGES
from aigis.scripting.ast_guard import (
    is_destructive_pyqgis_script,
    is_readonly_pyqgis_script,
)
from aigis.storage.settings import set_permission_mode
from aigis.tools.executor import ToolExecutor, needs_confirmation
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec
from aigis.ui.composer_widgets import format_model_effort_parts, make_mention_char_format
from aigis.ui.dock import AigisDock
from aigis.ui.message_card import MessageCard
from aigis.ui.permission_card import (
    TIER_DESTRUCTIVE,
    TIER_MODIFY,
    TIER_READ,
    PermissionCard,
    tier_palette,
)
from aigis.ui.settings_dialog import (
    SIDEBAR_SETTING_KEY,
    SIDEBAR_WIDTH_COLLAPSED,
    SIDEBAR_WIDTH_EXPANDED,
    SettingsDialog,
)
from aigis.ui.theme import (
    FONT_FAMILY,
    card_colors,
    context_ring_colors,
    contrast_ratio,
    mention_colors,
    menu_stylesheet,
    perm_mode_colors,
    ui_font,
)


class V161ReviewTests(unittest.TestCase):
    """Verification suite for REVIEW-QGIS.docx findings Q-01 to Q-10."""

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
            "collapsed": s.value(SIDEBAR_SETTING_KEY, False, type=bool),
        }
        s.setValue("aigis/ui_theme", "light")
        s.setValue("aigis/permission_mode", "default")
        s.setValue("aigis/ui_language", "en")
        s.setValue(SIDEBAR_SETTING_KEY, False)

    def tearDown(self):
        s = QgsSettings()
        s.setValue("aigis/ui_theme", self._saved["theme"])
        s.setValue("aigis/permission_mode", self._saved["perm"])
        s.setValue("aigis/ui_language", self._saved["lang"])
        s.setValue(SIDEBAR_SETTING_KEY, self._saved["collapsed"])

    def test_q01_turbo_readonly_pyqgis_and_contextual_permission_labels(self):
        readonly_code = (
            "counts = {}\n"
            "for lyr in QgsProject.instance().mapLayers().values():\n"
            "    counts[lyr.name()] = lyr.featureCount()\n"
            "print('TOTAL=' + str(sum(counts.values())))\n"
        )
        mutating_code = (
            "lyr = next(iter(QgsProject.instance().mapLayers().values()))\n"
            "lyr.startEditing()\n"
            "lyr.addFeature(QgsFeature())\n"
            "lyr.commitChanges()\n"
        )
        destructive_code = (
            "lyr = next(iter(QgsProject.instance().mapLayers().values()))\n"
            "lyr.dataProvider().deleteAttributes([0])\n"
        )
        file_write_code = "open('out.txt', 'w').write('data')\n"
        dangerous_code = "import os\nos.remove('x.shp')\n"
        net_code = "import requests\nrequests.get('https://example.com')\n"

        self.assertTrue(is_readonly_pyqgis_script(readonly_code))
        self.assertFalse(is_destructive_pyqgis_script(readonly_code))

        for risky in (mutating_code, destructive_code, file_write_code, dangerous_code, net_code):
            self.assertFalse(is_readonly_pyqgis_script(risky))

        self.assertFalse(is_destructive_pyqgis_script(mutating_code))
        self.assertTrue(is_destructive_pyqgis_script(destructive_code))
        self.assertTrue(is_destructive_pyqgis_script(file_write_code))
        self.assertTrue(is_destructive_pyqgis_script(dangerous_code))

        # Turbo auto-runs non-destructive run_pyqgis_script (read-only & temp project edits),
        # still gates permanent disk/data deletions and AST violations
        self.assertFalse(
            needs_confirmation(
                ToolRisk.CODE,
                mode="turbo",
                tool_name="run_pyqgis_script",
                args={"code": readonly_code},
            )
        )
        self.assertFalse(
            needs_confirmation(
                ToolRisk.CODE,
                mode="turbo",
                tool_name="run_pyqgis_script",
                args={"code": mutating_code},
            )
        )
        self.assertTrue(
            needs_confirmation(
                ToolRisk.CODE,
                mode="default",
                tool_name="run_pyqgis_script",
                args={"code": readonly_code},
            )
        )
        for risky in (destructive_code, file_write_code, dangerous_code, net_code):
            self.assertTrue(
                needs_confirmation(
                    ToolRisk.CODE,
                    mode="turbo",
                    tool_name="run_pyqgis_script",
                    args={"code": risky},
                )
            )

        # ToolExecutor end-to-end under Turbo mode
        set_permission_mode("turbo")
        reg = ToolRegistry()
        reg.register(
            ToolSpec(
                name="run_pyqgis_script",
                description="pyqgis",
                input_schema={"type": "object", "properties": {"code": {"type": "string"}}},
                handler=lambda a: {"stdout": a["code"]},
                risk=ToolRisk.CODE,
            )
        )
        executor = ToolExecutor(reg)
        asked = []
        outcomes = []
        executor.confirmationRequested.connect(
            lambda cid, n, _a, r: asked.append((cid, n, r))
        )

        executor.execute_async("run_pyqgis_script", {"code": readonly_code}, outcomes.append)
        self.assertEqual(len(asked), 0)
        self.assertEqual(len(outcomes), 1)
        self.assertTrue(outcomes[0]["ok"])

        executor.execute_async("run_pyqgis_script", {"code": destructive_code}, outcomes.append)
        self.assertEqual(len(asked), 1)
        executor.reject_all_pending()

        # PermissionCard button labels match action context
        opts = [
            {"optionId": "allow", "kind": "allow_once"},
            {"optionId": "reject", "kind": "reject_once"},
        ]
        card_ro = PermissionCard(1, "run_pyqgis_script [code]", opts, detail=readonly_code)
        card_mut = PermissionCard(2, "run_pyqgis_script [code]", opts, detail=mutating_code)
        card_del_code = PermissionCard(3, "run_pyqgis_script [code]", opts, detail=destructive_code)
        card_del_layer = PermissionCard(4, "remove_layer [reversible]", opts)
        card_mod = PermissionCard(5, "set_single_symbol [reversible]", opts)
        try:
            self.assertEqual(card_ro.approve_button.text(), "Allow Run")
            self.assertEqual(card_ro.tier, TIER_MODIFY)
            self.assertEqual(card_mut.approve_button.text(), "Allow Run")
            self.assertEqual(card_mut.tier, TIER_MODIFY)
            self.assertEqual(card_del_code.approve_button.text(), "Allow Delete")
            self.assertEqual(card_del_layer.approve_button.text(), "Allow")
            self.assertEqual(card_del_layer.tier, TIER_MODIFY)
            self.assertEqual(card_mod.approve_button.text(), "Allow")
        finally:
            for c in (card_ro, card_mut, card_del_code, card_del_layer, card_mod):
                c.deleteLater()

    def test_q02_mention_chip_vertical_alignment_and_atomic_delete(self):
        fmt = make_mention_char_format(
            {"id": "l1", "name": "0._DAERAH_FUNGSIONAL", "entity_type": "polygon", "trigger": "@"}
        )
        self.assertEqual(
            fmt.verticalAlignment(),
            QTextCharFormat.VerticalAlignment.AlignBottom,
        )

        dock = AigisDock()
        try:
            for theme_name in ("light", "dark"):
                QgsSettings().setValue("aigis/ui_theme", theme_name)
                dock.apply_theme()
                dock.input.clear()
                dock.input.insert_mention(
                    {"id": "l1", "name": "0._DAERAH_FUNGSIONAL", "entity_type": "polygon", "trigger": "@"},
                    trailing_space=True,
                )
                cur = dock.input.textCursor()
                cur.movePosition(QTextCursor.MoveOperation.End)
                cur.insertText("asdasd @ /")
                dock.input.setTextCursor(cur)

                dock.input.resize(320, 44)
                img = QImage(320, 44, QImage.Format.Format_ARGB32)
                dock.input.render(img)

                ed_fm = dock.input.fontMetrics()
                block = dock.input.document().firstBlock()
                line = block.layout().lineAt(0)
                # Chip height matches editor line metrics without pushing trailing text downward
                self.assertLessEqual(abs(line.height() - ed_fm.height()), 3.0)

            # Single Backspace deletes atomic mention chip cleanly
            raw = dock.input.document_plain_text()
            idx = raw.index("\ufffc")
            cur = dock.input.textCursor()
            cur.setPosition(idx + 1)
            dock.input.setTextCursor(cur)
            dock.input.keyPressEvent(
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
            )
            self.assertEqual(dock.input.mentions(), [])
        finally:
            dock.close()
            dock.deleteLater()

    def test_q03_attach_menu_soft_hover_and_right_aligned_extensions(self):
        for dark in (False, True):
            u = card_colors(dark)["ui"]
            qss = menu_stylesheet(dark)
            self.assertIn(f"background-color: {u['ghost_hover']};", qss)
            self.assertNotIn(f"background-color: {u['accent']};", qss)

        dock = AigisDock()
        try:
            menu = dock.build_attach_menu()
            try:
                rows = getattr(menu, "_attach_rows", [])
                self.assertEqual(len(rows), 4)
                self.assertEqual(rows[0].title_label.text(), "Images")
                self.assertEqual(rows[0].ext_label.text(), ".png .jpg .webp")
                self.assertEqual(rows[1].ext_label.text(), ".gpkg .shp .geojson")
                self.assertEqual(rows[2].ext_label.text(), ".tif .tiff .img")
                self.assertEqual(rows[3].ext_label.text(), ".csv .xlsx .dbf")
                self.assertTrue(
                    bool(rows[0].ext_label.alignment() & Qt.AlignmentFlag.AlignRight)
                )
                rows[0].set_highlighted(True)
                self.assertIn(card_colors(False)["ui"]["ghost_hover"], rows[0].styleSheet())
            finally:
                menu.deleteLater()
        finally:
            dock.close()
            dock.deleteLater()

    def test_q04_settings_sidebar_seamless_layout_and_calm_active_state(self):
        dlg = SettingsDialog(initial_tab=0)
        try:
            self.assertEqual(dlg._root_layout.spacing(), 0)
            self.assertEqual(dlg._body_layout.spacing(), 0)
            m = dlg._root_layout.contentsMargins()
            self.assertEqual((m.left(), m.top(), m.right(), m.bottom()), (0, 0, 0, 0))
            self.assertIsNotNone(dlg.footer_frame)

            for dark in (False, True):
                dlg.theme_combo.setCurrentIndex(dlg.theme_combo.findData("dark" if dark else "light"))
                dlg.apply_theme()
                u = card_colors(dark)["ui"]
                qss = dlg.styleSheet()
                self.assertIn(f"border-right: 1px solid {u['border']};", qss)
                self.assertIn(f"background-color: {u['accent_soft']};", qss)
                self.assertNotIn(
                    f"QPushButton#AigisRailItem:checked {{\n            background-color: {u['accent']};",
                    qss,
                )

            self.assertEqual(dlg.sidebar.width(), SIDEBAR_WIDTH_EXPANDED)
            dlg.toggle_sidebar()
            self.assertEqual(dlg.sidebar.width(), SIDEBAR_WIDTH_COLLAPSED)
        finally:
            dlg.close()
            dlg.deleteLater()

    def test_q05_quote_selection_and_quote_response_in_13_languages(self):
        dock = AigisDock()
        try:
            card = dock._make_message_card("assistant", "First line.\nSecond line to quote.")
            dock._append_card(card)

            # Quote response action button populates composer quote banner
            quote_btn = next(b for k, b in card._action_buttons if k == "quote")
            self.assertEqual(quote_btn.toolTip(), "Quote response")
            quote_btn.click()
            self.assertFalse(dock.quote_frame.isHidden())
            self.assertIn("First line.", dock.quote_label.text())

            # Right-click context menu shows "Quote selection" when text is highlighted
            dock._clear_quote()
            cur = card.browser.textCursor()
            cur.setPosition(0)
            cur.setPosition(10, QTextCursor.MoveMode.KeepAnchor)
            card.browser.setTextCursor(cur)
            ctx_menu = card.build_context_menu(QPoint(4, 4))
            try:
                labels = [a.text() for a in ctx_menu.actions() if not a.isSeparator()]
                self.assertIn("Quote selection", labels)
                self.assertIn("Copy", labels)
                ctx_menu.actions()[0].trigger()
                self.assertFalse(dock.quote_frame.isHidden())
                self.assertIn("First line", dock._quoted_text)
            finally:
                ctx_menu.deleteLater()
        finally:
            dock.close()
            dock.deleteLater()

        i18n_dir = REPO_ROOT / "aigis" / "i18n"
        for code, _lbl in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            data = json.loads((i18n_dir / f"{code}.json").read_text(encoding="utf-8"))
            self.assertTrue(data.get("Quote selection", "").strip(), f"Missing Quote selection in {code}")
            self.assertTrue(data.get("Quote response", "").strip(), f"Missing Quote response in {code}")
            self.assertTrue(data.get("Allow Run", "").strip(), f"Missing Allow Run in {code}")

    def test_q06_calm_light_and_dark_palette_passes_wcag_aa(self):
        dark_ui = card_colors(True)["ui"]
        light_ui = card_colors(False)["ui"]
        self.assertNotEqual(dark_ui["accent"], "#34D399")
        self.assertNotEqual(dark_ui["surface"], "#0F1419")
        self.assertNotEqual(light_ui["border"], "#CBD5E1")

        for dark in (False, True):
            u = card_colors(dark)["ui"]
            self.assertGreaterEqual(contrast_ratio(u["text"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["text"], u["surface"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["muted"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["on_accent"], u["accent"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["ok"], u["accent_soft"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["link"], u["panel"]), 4.5)
            self.assertGreaterEqual(contrast_ratio(u["border_ui"], u["panel"]), 3.0)
            self.assertGreaterEqual(contrast_ratio(u["focus"], u["panel"]), 3.0)

            turbo = perm_mode_colors(dark)["turbo"]
            self.assertGreaterEqual(contrast_ratio(turbo["fg"], turbo["bg"]), 4.5)

            for _mt, mc in mention_colors(dark).items():
                self.assertGreaterEqual(contrast_ratio(mc["fg"], mc["bg"]), 4.5)
            for _tier in (TIER_READ, TIER_MODIFY, TIER_DESTRUCTIVE):
                tp = tier_palette(dark, _tier)
                self.assertGreaterEqual(contrast_ratio(tp["text"], tp["bg"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(tp["solid_text"], tp["solid"]), 4.5)
            ring = context_ring_colors(dark)
            for k in ("normal", "warn", "crit"):
                self.assertGreaterEqual(contrast_ratio(ring[k], u["panel"]), 3.0)

    def test_q07_new_message_pill_does_not_overlap_response_text(self):
        dock = AigisDock()
        try:
            dock.resize(360, 680)
            dock._container.resize(360, 680)
            dock._hide_welcome()
            dock._append_card(MessageCard("assistant", "Basemap Esri World Imagery loaded.", dock.feed_container))
            dock._on_status_changed("busy")
            dock._user_scrolled_up = True
            dock._has_unread_below = True
            dock._update_jump_button()
            if dock._body_layout is not None:
                dock._body_layout.activate()
            dock._reposition_jump_button()

            # When activity bar is visible, jump button sits in the activity row below scroll_area
            self.assertIs(dock.jump_bottom_button.parent(), dock._body_widget)
            self.assertGreaterEqual(
                dock.jump_bottom_button.geometry().top(),
                dock.scroll_area.geometry().bottom() - 2,
            )

            # When activity bar is hidden, feed_layout reserves safe bottom margin
            dock._stop_activity()
            dock._reposition_jump_button()
            self.assertGreater(dock.feed_layout.contentsMargins().bottom(), 10)

            dock._jump_to_latest()
            self.assertEqual(dock.feed_layout.contentsMargins().bottom(), 2)
        finally:
            dock.close()
            dock.deleteLater()

    def test_q08_inline_code_uses_plus_jakarta_sans_and_tabular_spacing(self):
        card = MessageCard("assistant", "Layer `desa_poly` has 42 features in `EPSG:32749`.")
        try:
            doc = card.browser.document()
            self.assertEqual(doc.defaultFont().family(), FONT_FAMILY)
            found_code = False
            block = doc.begin()
            while block.isValid():
                it = block.begin()
                while not it.atEnd():
                    frag = it.fragment()
                    if frag.isValid() and frag.text().strip():
                        fmt = frag.charFormat()
                        self.assertFalse(fmt.fontFixedPitch())
                        self.assertEqual(fmt.fontFamily(), FONT_FAMILY)
                        if "desa_poly" in frag.text() or "EPSG:32749" in frag.text():
                            found_code = True
                            self.assertNotEqual(fmt.background().style(), Qt.BrushStyle.NoBrush)
                    it += 1
                block = block.next()
            self.assertTrue(found_code)
        finally:
            card.deleteLater()

        f = ui_font(14, bold=False)
        self.assertGreater(f.letterSpacing(), 0.0)
        fm = QFontMetrics(f)
        self.assertEqual(fm.horizontalAdvance("1111"), fm.horizontalAdvance("0000"))

    def test_q09_model_pill_auto_fallback_and_tooltip(self):
        self.assertEqual(format_model_effort_parts("Auto", ""), ("Auto", "· Default"))
        self.assertEqual(format_model_effort_parts("Auto", "High"), ("Auto", "High"))
        self.assertEqual(format_model_effort_parts("Auto", "", compact=True), ("Auto", "Default"))

        dock = AigisDock()
        try:
            dock._on_models_updated([], "", persist=False)
            self.assertEqual(dock.model_button.model_part, "Auto")
            self.assertEqual(dock.model_button.effort_part, "· Default")
            self.assertIn("Model:", dock.model_button.toolTip())
            self.assertIn("Effort:", dock.model_button.toolTip())

            dock._on_connected_info("Antigravity · Google AI Pro")
            dock._on_models_updated([{"id": "auto", "name": "Auto"}], "auto", persist=False)
            self.assertEqual(dock.model_button.model_part, "Auto")
            self.assertEqual(dock.model_button.effort_part, "· Default")
            self.assertIn("Antigravity", dock.model_button.toolTip())
        finally:
            dock.close()
            dock.deleteLater()

    def test_q10_version_161_and_gpl3_changelog_consistency(self):
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(REPO_ROOT / "aigis" / "metadata.txt", encoding="utf-8")
        self.assertEqual(parser["general"]["version"].strip(), "1.6.0")

        changelog = (REPO_ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## v1.6.0", changelog)
        self.assertNotIn("`LICENSE` (MIT)", changelog)
        self.assertIn("`LICENSE` (GPL-3.0)", changelog)


if __name__ == "__main__":
    unittest.main()
