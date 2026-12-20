"""Render pixel-accurate screenshots of AIGIS v1.5.1 UI/UX into docs/screenshots/."""

import os
import sys
import tempfile
from unittest.mock import patch

from qgis.PyQt.QtCore import QPoint
from qgis.PyQt.QtGui import QColor, QImage, QPainter
from qgis.PyQt.QtWidgets import QAction, QMenu
from qgis.core import QgsApplication, QgsSettings

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.storage.history import HistoryStore
from aigis.storage.memory_store import MemoryStore
from aigis.ui.dock import AigisDock
from aigis.ui.history_dialog import HistoryDialog
from aigis.ui.image_card import ImagePreviewCard
from aigis.ui.image_preview_dialog import ImagePreviewDialog
from aigis.ui.message_card import MessageCard
from aigis.ui.notification_toast import NotificationToast
from aigis.ui.permission_card import PermissionCard
from aigis.ui.settings_dialog import SettingsDialog
from aigis.ui.step_card import StepCard, TurnStepsGroup
from aigis.ui.theme import menu_stylesheet


def _grab(widget, app, path: str) -> None:
    widget.show()
    for _ in range(4):
        app.processEvents()
    pix = widget.grab()
    pix.save(path, "PNG")
    print(f"Saved: {path}")


def _ensure_preview_png(tmp_dir: str) -> str:
    out = os.path.join(tmp_dir, "sample_preview.png")
    img = QImage(480, 280, QImage.Format.Format_ARGB32)
    img.fill(QColor("#F8FAFC"))
    p = QPainter(img)
    p.setPen(QColor("#CBD5E1"))
    p.drawRect(18, 18, 340, 236)
    p.setPen(QColor("#991B1B"))
    p.setBrush(QColor("#DC2626"))
    p.drawRect(120, 42, 74, 58)
    p.drawRect(138, 114, 86, 92)
    p.drawRect(64, 184, 52, 34)
    p.setPen(QColor("#0F172A"))
    p.drawText(28, 36, "Peta Uji AIGIS")
    p.drawText(374, 42, "Legend")
    p.setBrush(QColor("#DC2626"))
    p.drawRect(374, 52, 14, 10)
    p.drawText(394, 61, "Desa")
    p.drawLine(32, 240, 102, 240)
    p.drawText(32, 235, "0   250   500 m")
    p.end()
    img.save(out, "PNG")
    return out


def main() -> None:
    app = QgsApplication([], True)
    app.initQgis()

    out_dir = os.path.join(REPO_ROOT, "docs", "screenshots")
    os.makedirs(out_dir, exist_ok=True)

    settings = QgsSettings()
    orig_theme = settings.value("aigis/ui_theme", "auto", type=str)
    orig_perm = settings.value("aigis/permission_mode", "", type=str)
    orig_lang = settings.value("aigis/ui_language", "en", type=str)
    orig_active_user = settings.value("aigis/active_user", "", type=str)
    orig_auto_learn = settings.value("aigis/memory_auto_learn", True, type=bool)
    orig_backend = settings.value("aigis/backend", "acp", type=str)
    orig_preset = settings.value("aigis/acp_preset", "Antigravity", type=str)

    with tempfile.TemporaryDirectory() as tmp_dir:
        preview_png = _ensure_preview_png(tmp_dir)

        try:
            # 1 & 2: Welcome Hero + Quick Chips + Permission Pill (Light & Dark)
            settings.setValue("aigis/ui_theme", "light")
            settings.setValue("aigis/permission_mode", "default")
            dock = AigisDock()
            dock.setFloating(True)
            dock.resize(420, 680)
            dock._on_models_updated(
                [
                    {"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"},
                    {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5"},
                    {"id": "claude-opus-5-5", "name": "Claude Opus 5.5"},
                ],
                "gemini-4-neon-high",
            )
            dock._on_connected_info("Antigravity • Google AI Pro • gemini-4-neon-high")
            dock._on_status_changed("ready")
            dock.apply_theme()
            _grab(dock, app, os.path.join(out_dir, "01_welcome_light.png"))

            settings.setValue("aigis/ui_theme", "dark")
            dock.apply_theme()
            _grab(dock, app, os.path.join(out_dir, "02_welcome_dark.png"))

            # 3 & 4: Active Chat Flow with Blockquote, TurnStepsGroup, Staged Chip, & Preview (Light & Dark)
            dock._hide_welcome()
            dock._append_card(
                MessageCard(
                    "user",
                    "> Pastikan raster tersisa konsisten.\n\nTambahkan basemap esri_world_imagery lalu render preview peta",
                    dock.feed_container,
                )
            )
            grp = TurnStepsGroup(dock.feed_container)
            step1 = StepCard(
                "add_basemap",
                detail='{\n  "name": "esri_world_imagery"\n}',
                parent=grp.steps_container,
            )
            step1.set_finished(True, "Added Esri World Imagery at bottom of layer tree", 142)
            grp.add_step(step1)
            step2 = StepCard(
                "render_map_preview",
                detail='{\n  "width": 480,\n  "height": 280\n}',
                parent=grp.steps_container,
            )
            step2.set_finished(True, "Rendered PNG preview", 95)
            grp.add_step(step2)
            grp.finalize(collapse=True, duration_s=1.4)
            dock._append_card(grp)

            dock._append_card(
                ImagePreviewCard(preview_png, caption="Peta_Uji_AIGIS_preview.png", parent=dock.feed_container)
            )

            dock._append_card(
                MessageCard(
                    "assistant",
                    "Basemap **Esri World Imagery** sudah dimuat ke bagian bawah panel Layers.\n\n"
                    "- Layer: `desa` (`EPSG:32650`, 5 fitur)\n"
                    "- Basemap: `Esri World Imagery` (`XYZ`)",
                    dock.feed_container,
                )
            )

            perm = PermissionCard(
                101,
                "remove_layer [destructive]",
                [
                    {"optionId": "allow", "kind": "allow_once"},
                    {"optionId": "reject", "kind": "reject_once"},
                ],
                detail='{\n  "layer": "desa_temp"\n}',
                parent=dock.feed_container,
            )
            dock._append_card(perm)
            dock.stage_attachment(preview_png)
            dock._sync_undo_button(2)
            dock._on_status_changed("busy")
            dock._user_scrolled_up = True
            dock._has_unread_below = True
            dock._update_jump_button()

            settings.setValue("aigis/ui_theme", "light")
            dock.apply_theme()
            _grab(dock, app, os.path.join(out_dir, "03_chat_flow_light.png"))

            settings.setValue("aigis/ui_theme", "dark")
            dock.apply_theme()
            _grab(dock, app, os.path.join(out_dir, "04_chat_flow_dark.png"))
            dock.close()
            dock.deleteLater()

            # 5, 7, 8, 9, 10: Settings Dialog (4 Tabs, ? Hint Popover, Live Bahasa Indonesia)
            settings.setValue("aigis/ui_theme", "light")
            sdlg = SettingsDialog()
            sdlg.resize(580, 480)
            sdlg.tabs.setCurrentIndex(0)  # General tab
            _grab(sdlg, app, os.path.join(out_dir, "08_settings_general_cli.png"))

            sdlg.tabs.setCurrentIndex(1)  # CLI tab + open ? hint popup for cli_preset
            sdlg.show()
            with patch(
                "aigis.ui.settings_dialog.resolve_cli_status",
                return_value={
                    "found": True,
                    "path": r"C:\Program Files\Antigravity\bin\agy.exe",
                    "command": "agy",
                    "preset": "Antigravity",
                    "is_custom": False,
                },
            ):
                sdlg._refresh_cli_status()
            for _ in range(4):
                app.processEvents()
            cli_btn = next(
                (b for b in sdlg.help_buttons if b.property("helpKey") == "cli_preset"),
                None,
            )
            if cli_btn is not None:
                sdlg._show_help_popup("cli_preset", cli_btn)
                for _ in range(3):
                    app.processEvents()
            pix_cli = sdlg.grab()
            if sdlg._active_popup is not None:
                pop_pix = sdlg._active_popup.grab()
                rel_pos = sdlg.mapFromGlobal(sdlg._active_popup.pos())
                painter = QPainter(pix_cli)
                painter.drawPixmap(rel_pos, pop_pix)
                painter.end()
                sdlg._active_popup.close()
            cli_out = os.path.join(out_dir, "09_settings_cli_hint.png")
            pix_cli.save(cli_out, "PNG")
            print(f"Saved: {cli_out}")

            sdlg.tabs.setCurrentIndex(2)  # Show API-Key tab with top-aligned stretch & ? buttons
            _grab(sdlg, app, os.path.join(out_dir, "05_settings_dialog.png"))
            sdlg.tabs.setCurrentIndex(4)  # Help tab (English)
            _grab(sdlg, app, os.path.join(out_dir, "07_settings_help.png"))

            # Live i18n switch to Indonesian on Help tab
            idx_id = sdlg.lang_combo.findData("id")
            if idx_id >= 0:
                sdlg.lang_combo.setCurrentIndex(idx_id)
                for _ in range(3):
                    app.processEvents()
            _grab(sdlg, app, os.path.join(out_dir, "10_settings_help_id.png"))

            # Reset language to English for v1.5.0 Dark Theme Settings shots
            idx_en = sdlg.lang_combo.findData("en")
            if idx_en >= 0:
                sdlg.lang_combo.setCurrentIndex(idx_en)
            idx_dark = sdlg.theme_combo.findData("dark")
            if idx_dark >= 0:
                sdlg.theme_combo.setCurrentIndex(idx_dark)
            sdlg.apply_theme()

            # 15: Settings Dialog Dark Theme — Users & Memory tab (using temp profile)
            mem_tmp = os.path.join(tmp_dir, "users_mem")
            mem_store = MemoryStore(base_dir=mem_tmp)
            u_demo = mem_store.add_user("Aptana")
            mem_store.write_memory(
                "# Memory: Aptana\n\n## Preferences\n"
                "- Default CRS: EPSG:32749 (UTM Zone 49S)\n"
                "- Export Print Layouts to A3 PDF at 300 DPI.\n\n"
                "## Learned notes\n"
                "- [2026-12-13] (naming) Prefix clipped layers with clip_.\n",
                u_demo["slug"],
            )
            sdlg._memory_store = mem_store
            sdlg._reload_users_ui(select_slug=u_demo["slug"])
            sdlg.tabs.setCurrentIndex(3)
            _grab(sdlg, app, os.path.join(out_dir, "15_settings_dark_users.png"))

            # 16: Settings Dialog Dark Theme — Help Accordion (topics 1 & 5 expanded)
            sdlg.tabs.setCurrentIndex(4)
            sdlg.help_topics[0][0].setChecked(True)
            sdlg.help_topics[4][0].setChecked(True)
            _grab(sdlg, app, os.path.join(out_dir, "16_settings_help_accordion_dark.png"))

            sdlg.close()
            sdlg.deleteLater()

            # 11: Expanded TurnStepsGroup, Inline Image Attachment, Cancel Separation, Red ! Error, Multi-line Composer & Turbo Pill
            settings.setValue("aigis/ui_theme", "light")
            settings.setValue("aigis/permission_mode", "turbo")
            dock2 = AigisDock()
            dock2.setFloating(True)
            dock2.resize(420, 740)
            dock2._hide_welcome()
            dock2._on_models_updated(
                [
                    {"id": "gemini-2.5-flash", "name": "gemini-2.5-flash"},
                    {"id": "gemini-2.5-pro", "name": "gemini-2.5-pro"},
                ],
                "gemini-2.5-flash",
                persist=False,
            )
            dock2._append_card(
                MessageCard(
                    "user",
                    "Tolong periksa area pada screenshot peta ini lalu cek schema layernya.",
                    dock2.feed_container,
                    attachments=[
                        {"path": preview_png, "kind": "image", "name": "sample_preview.png"}
                    ],
                )
            )
            grp2 = TurnStepsGroup(dock2.feed_container)
            st1 = StepCard(
                "get_project_context",
                detail='{\n  "include_extent": true\n}',
                parent=grp2.steps_container,
            )
            st1.set_finished(True, '{"crs": "EPSG:32650", "layer_count": 3}', 18)
            st1.toggle_details()
            grp2.add_step(st1)
            st2 = StepCard(
                "get_layer_schema",
                detail='{\n  "layer": "desa"\n}',
                parent=grp2.steps_container,
            )
            st2.set_finished(True, '{"fields": ["kode_desa", "luas_ha"]}', 24)
            grp2.add_step(st2)
            grp2.finalize(collapse=False, duration_s=2.1)
            dock2._append_card(grp2)

            dock2._append_card(
                MessageCard("system", "Info: Operation cancelled by user", dock2.feed_container)
            )
            dock2._append_card(
                MessageCard(
                    "assistant",
                    "Siap, proses sebelumnya dibatalkan. Silakan lanjutkan perintah baru.",
                    dock2.feed_container,
                )
            )
            dock2._append_card(
                MessageCard(
                    "system",
                    "Claude Code exited with code 1.\n\n**Details (`stderr`):**\n```text\n'node' is not recognized as an internal or external command\n```\n\n**Next step:** Install Node.js LTS, restart QGIS, and verify `node -v` in a terminal.",
                    dock2.feed_container,
                    is_error=True,
                )
            )
            dock2.input.setPlainText(
                "Sekarang buatkan layout A3 landscape untuk layer desa beserta legenda, skala batang, dan panah utara yang rapi."
            )
            dock2.apply_theme()
            _grab(dock2, app, os.path.join(out_dir, "11_steps_expanded_error_cancel.png"))
            dock2.close()
            dock2.deleteLater()

            # 6: History Dialog
            db_path = os.path.join(tmp_dir, "history_preview.db")
            store = HistoryStore(db_path)
            s1 = store.new_session("Analisis Buffer Saluran 50m", "acp")
            store.add_message(s1, "user", "Buat buffer 50m dari layer SALURAN-LN_50N")
            store.add_message(s1, "tool", "run_algorithm ✔ (171 ms)")
            store.add_message(s1, "assistant", "Buffer 50 meter selesai dibuat (92 fitur, EPSG:32650).")
            s2 = store.new_session("Print Layout Peta Desa A3", "acp")
            store.add_message(s2, "user", "Buatkan Print Layout A3 landscape dan export ke PDF")
            store.add_message(s2, "tool", "create_print_layout ✔ (95 ms)")
            store.add_message(s2, "assistant", "Layout selesai diekspor ke Peta_Uji_AIGIS.pdf.")
            s3 = store.new_session("Klasifikasi Tutupan Lahan Sentinel-2", "acp")
            store.add_message(s3, "user", "Cari citra Sentinel-2 terbaru di area kanvas")
            store.add_message(s3, "assistant", "Ditemukan 3 scene Sentinel-2 L2A dengan tutupan awan < 10%.")

            hdlg = HistoryDialog(store)
            hdlg.resize(740, 480)
            _grab(hdlg, app, os.path.join(out_dir, "06_history_dialog.png"))
            hdlg.close()
            hdlg.deleteLater()

            # 12: Light dock with @mention autocomplete popup + context window indicator
            settings.setValue("aigis/ui_theme", "light")
            settings.setValue("aigis/ui_language", "en")
            settings.setValue("aigis/backend", "acp")
            settings.setValue("aigis/acp_preset", "GitHub Copilot")
            settings.setValue("aigis/permission_mode", "default")
            dock3 = AigisDock()
            dock3.setFloating(True)
            dock3.resize(420, 680)
            dock3._hide_welcome()
            dock3._append_card(
                MessageCard("user", "Inspect @desa_poly and summarize attribute fields.", dock3.feed_container)
            )
            dock3._append_card(
                MessageCard("assistant", "Layer `desa_poly` has 42 features in `EPSG:32749`.", dock3.feed_container)
            )
            dock3._context_tokens = 24_000
            dock3._context_estimated = True
            dock3._turn_count = 1
            dock3.apply_theme()

            fake_layers = [
                {"id": "l1", "name": "desa_poly", "selected": 4},
                {"id": "l2", "name": "jalan_arteri", "selected": 0},
                {"id": "l3", "name": "sungai_utama", "selected": 2},
            ]
            with patch.object(dock3, "_loaded_layers_snapshot", return_value=(fake_layers, "l1")):
                dock3.show()
                for _ in range(4):
                    app.processEvents()
                dock3.input.setPlainText("Buffer @")
                cur = dock3.input.textCursor()
                cur.movePosition(cur.MoveOperation.End)
                dock3.input.setTextCursor(cur)
                dock3._update_mention_popup()
                _grab(dock3, app, os.path.join(out_dir, "12_dock_mention_context_light.png"))

            # 13: Dark dock with >70% amber context warning + Report a Bug button
            dock3.mention_popup.setVisible(False)
            dock3.input.clear()
            settings.setValue("aigis/ui_theme", "dark")
            dock3._context_tokens = 385_000
            dock3._context_estimated = True
            dock3.apply_theme()
            _grab(dock3, app, os.path.join(out_dir, "13_dock_context_warn_dark.png"))

            # 17: Report a Bug menu overlay on Light dock
            settings.setValue("aigis/ui_theme", "light")
            dock3._context_tokens = 24_000
            dock3.apply_theme()
            dock3.show()
            for _ in range(4):
                app.processEvents()
            bug_menu = QMenu(dock3)
            bug_menu.setStyleSheet(menu_stylesheet(False))
            bug_menu.addAction(QAction("Open GitHub Issue", bug_menu))
            bug_menu.addAction(QAction("Copy Debug Info", bug_menu))
            menu_w = bug_menu.sizeHint().width()
            bug_pos = dock3.bug_button.mapToGlobal(
                QPoint(dock3.bug_button.width() - menu_w, dock3.bug_button.height() + 2)
            )
            bug_menu.popup(bug_pos)
            for _ in range(3):
                app.processEvents()
            pix_bug = dock3.grab()
            menu_pix = bug_menu.grab()
            rel_bug = dock3.mapFromGlobal(bug_menu.pos())
            painter = QPainter(pix_bug)
            painter.drawPixmap(rel_bug, menu_pix)
            painter.end()
            bug_menu.close()
            bug_out = os.path.join(out_dir, "17_bug_report_menu.png")
            pix_bug.save(bug_out, "PNG")
            print(f"Saved: {bug_out}")

            dock3.close()
            dock3.deleteLater()

            # 14: ImagePreviewDialog (Light)
            settings.setValue("aigis/ui_theme", "light")
            img_dlg = ImagePreviewDialog(preview_png)
            _grab(img_dlg, app, os.path.join(out_dir, "14_image_preview_dialog.png"))
            img_dlg.close()
            img_dlg.deleteLater()

            # 18 & 19: v1.5.1 Dark SettingsDialog reopened fresh + Settings -> CLI detection status & Browse
            settings.setValue("aigis/ui_theme", "dark")
            settings.setValue("aigis/ui_language", "en")
            sdlg_dark = SettingsDialog(initial_tab=0)
            sdlg_dark.resize(580, 480)
            _grab(sdlg_dark, app, os.path.join(out_dir, "18_settings_dark_reopened.png"))

            sdlg_dark.tabs.setCurrentIndex(1)  # CLI tab with real-time status & Browse button
            with patch(
                "aigis.ui.settings_dialog.resolve_cli_status",
                return_value={
                    "found": True,
                    "path": r"C:\Program Files\GitHub Copilot CLI\copilot.exe",
                    "command": "copilot",
                    "preset": "GitHub Copilot",
                    "is_custom": False,
                },
            ):
                sdlg_dark._refresh_cli_status()
            _grab(sdlg_dark, app, os.path.join(out_dir, "19_settings_cli_status_dark.png"))
            sdlg_dark.close()
            sdlg_dark.deleteLater()

            # 20 & 21: v1.5.1 NotificationToast (Light & Dark)
            settings.setValue("aigis/ui_theme", "light")
            toast_light = NotificationToast(
                title="AIGIS finished",
                body="Buffer 50m layer created (92 features, EPSG:32650).",
                kind="success",
                timeout_ms=0,
            )
            _grab(toast_light, app, os.path.join(out_dir, "20_toast_light.png"))
            toast_light.close()
            toast_light.deleteLater()

            settings.setValue("aigis/ui_theme", "dark")
            toast_dark = NotificationToast(
                title="AIGIS needs approval",
                body="remove_layer [destructive] — waiting for confirmation.",
                kind="permission",
                timeout_ms=0,
            )
            _grab(toast_dark, app, os.path.join(out_dir, "21_toast_dark.png"))
            toast_dark.close()
            toast_dark.deleteLater()
        finally:
            settings.setValue("aigis/ui_theme", orig_theme)
            settings.setValue("aigis/ui_language", orig_lang)
            settings.setValue("aigis/active_user", orig_active_user)
            settings.setValue("aigis/memory_auto_learn", orig_auto_learn)
            settings.setValue("aigis/backend", orig_backend)
            settings.setValue("aigis/acp_preset", orig_preset)
            if orig_perm:
                settings.setValue("aigis/permission_mode", orig_perm)
            else:
                settings.remove("aigis/permission_mode")
            settings.remove("aigis/cached_models_by_backend_json")

    app.exitQgis()


if __name__ == "__main__":
    main()
