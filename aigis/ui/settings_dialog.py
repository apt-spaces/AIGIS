"""Settings dialog with a collapsible left sidebar and 6 pages (General, CLI, API-Key, Users, Help, About)."""

import html
import os
import re
import sys
from typing import Optional

from qgis.PyQt.QtCore import QPoint, QSize, Qt, QTimer, QUrl, qVersion
from qgis.PyQt.QtGui import QDesktopServices, QKeySequence
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from qgis.core import Qgis, QgsSettings

try:
    from qgis.PyQt.QtGui import QShortcut
except ImportError:  # Qt5 places QShortcut in QtWidgets
    from qgis.PyQt.QtWidgets import QShortcut

from ..bridge.acp_client import resolve_cli_status
from ..i18n.translator import SUPPORTED_LANGUAGES, JsonTranslator, resolve_language
from ..llm.factory import create_adapter
from ..storage.memory_store import MemoryStore
from ..storage.secrets import get_api_key, set_api_key
from ..storage.settings import (
    ACP_PRESETS,
    AigisConfig,
    load_cached_models,
    load_config,
    model_cache_key,
    normalize_acp_preset,
    save_cached_models,
    save_config,
)
from ..storage.skills import SkillInfo, discover_skills
from .bug_report import (
    build_system_info_text,
    detect_qt_binding,
    read_plugin_version,
    sanitize_path,
)
from .icons import brand_pixmap, svg_icon, svg_pixmap
from .native_notify import notifications_enabled, set_notifications_enabled
from .theme import FONT_FAMILY, card_colors, dialog_palette, dialog_stylesheet, is_dark, mention_colors

SIDEBAR_WIDTH_EXPANDED = 148
SIDEBAR_WIDTH_COLLAPSED = 48
SIDEBAR_SETTING_KEY = "aigis/settings_sidebar_collapsed"
GITHUB_URL = "https://github.com/apt-spaces/AIGIS"
LICENSE_NAME = "GPL-3.0"
TAB_GENERAL = 0
TAB_CLI = 1
TAB_API_KEY = 2
TAB_SKILLS = 3
TAB_USERS = 4
TAB_HELP = 5
TAB_ABOUT = 6
_NAV_ICONS = (
    "nav_general",
    "nav_cli",
    "nav_apikey",
    "nav_skills",
    "nav_users",
    "nav_help",
    "nav_about",
)


def sidebar_collapsed_setting() -> bool:
    """Return the saved sidebar state (True when collapsed to 48 px icon rail)."""
    try:
        return bool(QgsSettings().value(SIDEBAR_SETTING_KEY, False, type=bool))
    except Exception:
        return False


def _rail_palette(dark: bool) -> dict[str, str]:
    """Return calm WCAG AA color tokens for the unified Settings rail and About page."""
    u = card_colors(dark)["ui"]
    return {
        "text": u["text"],
        "muted": u["muted"],
        "surface": u["surface"],
        "panel": u["panel"],
        "primary": u["accent"],
        "primary_text": u["on_accent"],
        "active_bg": u["accent_soft"],
        "active_border": u["accent_border"],
        "active_fg": u["ok"],
        "link": u["link"],
        "focus": u["focus"],
        "border": u["border"],
        "border_ui": u["border_ui"],
        "hover": u["ghost_hover"],
    }


class _RailButton(QPushButton):
    """Keyboard-accessible sidebar item: Enter/Space activates, Up/Down moves focus."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(32)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            self.click()
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            event.accept()
            self.focusNextPrevChild(key == Qt.Key.Key_Down)
            return
        super().keyPressEvent(event)


def _N(text: str) -> str:
    """Identity marker so i18n collectors discover static translatable strings."""
    return text


_SKILL_SOURCE_KEYS = (_N("Built-in"), _N("User"), _N("Project"))


_CODE_SPAN_RE = re.compile(r"`([^`]+)`")


def _format_inline_code(text: str, code_bg: str) -> str:
    """Escape *text* for HTML and style backtick spans as <code> blocks."""
    escaped = html.escape(text)
    return _CODE_SPAN_RE.sub(
        lambda m: (
            f"<code style='background-color: {code_bg}; padding: 1px 4px; "
            f"border-radius: 4px; font-family: \"{FONT_FAMILY}\"; font-weight: 600; font-size: 11px;'>"
            f"{m.group(1)}</code>"
        ),
        escaped,
    )


HELP_TOPICS: list[tuple[str, list[str]]] = [
    (
        _N("1. Choose how AIGIS connects to an AI"),
        [
            _N("Local Agent CLI uses a coding agent already signed in on your computer (Antigravity, Claude Code, Codex, or GitHub Copilot). No separate API key is needed."),
            _N("Direct API Key connects straight to Gemini, OpenAI, or Anthropic using your own key."),
            _N("Local AI works 100% offline through Ollama or LM Studio using the `openai_compatible` provider."),
            _N("Switch between modes anytime in the General tab; AIGIS keeps your credentials and chat history separate."),
        ],
    ),
    (
        _N("2. Prepare and check a Local Agent CLI"),
        [
            _N("Install and sign in to your chosen CLI in a terminal before starting chat."),
            _N("Antigravity: run `agy --version` and `agy usage` to confirm you are logged in."),
            _N("Claude Code & Codex: install Node.js and verify `node -v` and `npx -v`, plus `claude --version` or `codex --version`."),
            _N("GitHub Copilot: verify `copilot --version` and ensure you have signed in."),
            _N("Pick the matching preset in the CLI tab and leave Command blank so AIGIS finds the binary automatically."),
        ],
    ),
    (
        _N("3. Set up API keys and offline Ollama / LM Studio"),
        [
            _N("In General, pick Direct API Key / Local AI, then open the API-Key tab."),
            _N("For cloud models (Gemini, OpenAI, Anthropic), choose the Provider and paste your API key. Keys typed in the field save automatically when you click OK."),
            _N("For Ollama, pull a tool-capable model such as `ollama pull qwen2.5`, set Provider to `openai_compatible`, and set Base URL to `http://localhost:11434/v1`."),
            _N("For LM Studio, start the local server and set Base URL to `http://localhost:1234/v1` with Provider `openai_compatible`."),
            _N("Click Refresh models to populate both the Settings list and the model selector in the chat bar."),
        ],
    ),
    (
        _N("4. Permission modes and Undo"),
        [
            _N("Review asks for Approve or Reject before every layer change, SQL write, or script."),
            _N("Default runs read and reversible layer edits automatically, and asks before destructive actions or PyQGIS code."),
            _N("Auto only asks before irreversible actions or PyQGIS scripts."),
            _N("Turbo runs tools and non-destructive scripts automatically, while permanent file deletion or system commands always require manual approval."),
            _N("Click the Undo button in the panel header to roll back reversible changes from the latest task."),
        ],
    ),
    (
        _N("5. Attachments, screenshots, @mention, and Quote"),
        [
            _N("Press `Ctrl+V` inside the input box to paste a screenshot, or drag and drop `.png`, `.jpg`, `.gpkg`, `.shp`, `.geojson`, `.tif`, `.csv`, or `.kml` files."),
            _N("Click any staged image chip or sent image thumbnail to open a full-size preview window."),
            _N("Type `@` in the chat box to search loaded QGIS layers and see which layer is active or how many features are selected."),
            _N("Use the Quote button on any message card to reply to a specific snippet without retyping it."),
        ],
    ),
    (
        _N("6. Everyday GIS commands you can ask"),
        [
            _N("Layers & CRS: `List all loaded layers with their CRS and feature count` or `Reproject roads to EPSG:32749`."),
            _N("Processing: `Buffer rivers by 100 m and clip the result to the district boundary`."),
            _N("Basemaps & Open Data: `Add Esri satellite basemap` or `Download hospital points from OpenStreetMap in the current extent`."),
            _N("SQL & Joins: `Run a SELECT query on my GeoPackage to sum area by land use` or `Join population.csv to districts by kode_kec`."),
            _N("Cartography & Layouts: `Style parcels by land_use, add labels, and export an A3 PDF layout`."),
            _N("PyQGIS fallback: `Write and run a PyQGIS script to export each atlas feature to PNG`."),
        ],
    ),
    (
        _N("7. Common troubleshooting"),
        [
            _N("CLI not found: run the CLI command in a system terminal to verify it is on PATH, or enter its full executable path in CLI -> Command."),
            _N("Claude Code or Codex fails to launch: check that `node` and `npx` work from a fresh terminal."),
            _N("Empty model list: click Refresh models after saving your API key or starting Ollama/LM Studio."),
            _N("Connection dropped: click the Reconnect icon in the header bar or restart the session with New Chat."),
            _N("Still stuck? Click the bug icon in the header to copy sanitized diagnostics or open a GitHub issue."),
        ],
    ),
    (
        _N("8. Keyboard shortcuts and panel tips"),
        [
            _N("Press `Enter` to send a message, `Shift+Enter` for a new line, and `Esc` to stop an active reply."),
            _N("Use the History clock icon to search, reopen, or delete past conversations stored in SQLite."),
            _N("Switch between 13 UI languages and Follow QGIS / Light / Dark themes in General."),
            _N("Open AIGIS inside any Print Layout Designer window from its toolbar icon to work with layout and Atlas context."),
        ],
    ),
]


class _HintPopup(QFrame):
    """Non-blocking popup card explaining a Settings option."""

    def __init__(self, title: str, html_body: str, dark: bool, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        u = card_colors(dark)["ui"]
        self.setObjectName("AigisHintPopup")
        self.setMaximumWidth(340)
        self.setStyleSheet(
            f"QFrame#AigisHintPopup {{ background-color: {u['panel']}; color: {u['text']}; "
            f"border: 1px solid {u['border']}; border-radius: 10px; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        hdr = QLabel(title, self)
        hdr.setWordWrap(True)
        hdr.setStyleSheet(
            f"color: {u['accent']}; font-size: 12px; font-weight: 700; "
            f"border: none; background: transparent;"
        )
        lay.addWidget(hdr)

        body = QLabel(html_body, self)
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setOpenExternalLinks(True)
        body.setStyleSheet(
            f"color: {u['text']}; font-size: 11px; line-height: 1.4; "
            f"border: none; background: transparent;"
        )
        lay.addWidget(body)
        self.adjustSize()


class SettingsDialog(QDialog):
    """6-page configuration dialog with collapsible sidebar: General, CLI, API-Key, Users, Help, About."""

    def __init__(
        self,
        mcp_url: str = "",
        conn_file_path: str = "",
        parent=None,
        memory_store: Optional[MemoryStore] = None,
        initial_tab: int = 0,
    ):
        super().__init__(parent)
        self.setObjectName("AigisSettingsDialog")
        self.resize(680, 540)
        self.setMinimumWidth(460)
        self._mcp_url = mcp_url
        self._conn_file_path = conn_file_path
        self._memory_store = memory_store or MemoryStore()
        self._selected_user_slug = ""
        self._config = load_config()
        self._last_provider = self._config.byok_provider
        self._typed_keys: dict[str, str] = {}
        self._active_popup: Optional[_HintPopup] = None
        self._live_translator: Optional[JsonTranslator] = None
        self._shown_once = False
        self._dark = False
        self._sidebar_collapsed = False
        self._copy_reset_timer: Optional[QTimer] = None

        self.help_buttons: list[QPushButton] = []
        self.help_topics: list[tuple[QToolButton, QLabel]] = []
        self._help_Specs: dict[str, tuple[str, str, str, str]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._root_layout = root

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._body_layout = body
        self.sidebar = QFrame(self)
        self.sidebar.setObjectName("AigisSettingsRail")
        body.addWidget(self.sidebar, 0)

        self.tabs = QTabWidget(self)
        self.tabs.tabBar().hide()
        body.addWidget(self.tabs, 1)
        root.addLayout(body, 1)

        self._build_general_tab()
        self._build_cli_tab()
        self._build_api_key_tab()
        self._build_skills_tab()
        self._build_users_tab()
        self._build_help_tab()
        self._build_about_tab()
        self._build_sidebar()

        self.footer_frame = QFrame(self)
        self.footer_frame.setObjectName("AigisSettingsFooter")
        footer_lay = QHBoxLayout(self.footer_frame)
        footer_lay.setContentsMargins(14, 9, 16, 9)
        footer_lay.setSpacing(8)
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self.footer_frame,
        )
        self.button_box.accepted.connect(self._on_accept)
        self.button_box.rejected.connect(self.reject)
        footer_lay.addWidget(self.button_box)
        root.addWidget(self.footer_frame, 0)

        self._load_into_ui()
        self._sync_live_translator()
        self.retranslate_ui()
        self.apply_theme()
        self.set_sidebar_collapsed(sidebar_collapsed_setting(), persist=False)
        if isinstance(initial_tab, int) and 0 <= initial_tab < self.tabs.count():
            self.tabs.setCurrentIndex(initial_tab)
        self._sync_rail_selection()

    def _t(self, text: str) -> str:
        """Translate *text* using the currently selected UI language inside the dialog."""
        if self._live_translator is not None:
            translated = self._live_translator.translate("SettingsDialog", text)
            if translated:
                return translated
        return self.tr(text)

    def _sync_live_translator(self) -> None:
        selected_lang = str(self.lang_combo.currentData() or "en")
        code = resolve_language(selected_lang)
        if code == "en":
            self._live_translator = None
        else:
            self._live_translator = JsonTranslator(lang_code=code, parent=self)

    def _make_help_btn(self, key: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("AigisHelpBtn")
        btn.setFixedSize(20, 20)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setProperty("helpKey", key)
        btn.clicked.connect(lambda _=False, k=key, b=btn: self._show_help_popup(k, b))
        self.help_buttons.append(btn)
        return btn

    def _wrap_with_help(self, widget_or_layout, key: str, parent) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        if isinstance(widget_or_layout, QWidget):
            row.addWidget(widget_or_layout, 1)
        else:
            row.addLayout(widget_or_layout, 1)
        row.addWidget(self._make_help_btn(key))
        return row

    @staticmethod
    def _hint_label(text: str, parent) -> QLabel:
        lbl = QLabel(text, parent)
        lbl.setWordWrap(True)
        lbl.setObjectName("AigisSettingsSubtitle")
        return lbl

    def _build_general_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        self.general_intro_lbl = self._hint_label("", tab)
        layout.addWidget(self.general_intro_lbl)

        mode_box = QVBoxLayout()
        mode_box.setSpacing(4)
        self.radio_acp = QRadioButton("", tab)
        self.radio_byok = QRadioButton("", tab)
        mode_box.addWidget(self.radio_acp)
        mode_box.addWidget(self.radio_byok)
        layout.addLayout(self._wrap_with_help(mode_box, "connection_mode", tab))

        form = QFormLayout()
        form.setSpacing(8)

        self.lang_lbl = QLabel("", tab)
        self.lang_combo = QComboBox(tab)
        self.lang_combo.addItem("", "auto")
        for code, label in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(label, code)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        form.addRow(self.lang_lbl, self._wrap_with_help(self.lang_combo, "ui_language", tab))

        self.theme_lbl = QLabel("", tab)
        self.theme_combo = QComboBox(tab)
        self.theme_combo.addItem("", "auto")
        self.theme_combo.addItem("", "light")
        self.theme_combo.addItem("", "dark")
        self.theme_combo.currentIndexChanged.connect(self.apply_theme)
        form.addRow(self.theme_lbl, self._wrap_with_help(self.theme_combo, "ui_theme", tab))

        self.style_lbl = QLabel("", tab)
        self.style_combo = QComboBox(tab)
        self.style_combo.addItem("", "normal")
        self.style_combo.addItem("", "concise")
        form.addRow(self.style_lbl, self._wrap_with_help(self.style_combo, "response_style", tab))

        anim_lbl_row = QHBoxLayout()
        anim_lbl_row.setContentsMargins(0, 0, 0, 0)
        anim_lbl_row.setSpacing(6)
        self.anim_icon_lbl = QLabel(tab)
        self.anim_icon_lbl.setFixedSize(16, 16)
        self.anim_lbl = QLabel("", tab)
        anim_lbl_row.addWidget(self.anim_icon_lbl)
        anim_lbl_row.addWidget(self.anim_lbl)
        anim_lbl_widget = QWidget(tab)
        anim_lbl_widget.setLayout(anim_lbl_row)
        self.anim_combo = QComboBox(tab)
        self.anim_combo.addItem("", "subtle")
        self.anim_combo.addItem("", "reduced")
        self.anim_combo.addItem("", "off")
        form.addRow(anim_lbl_widget, self._wrap_with_help(self.anim_combo, "welcome_animation", tab))

        layout.addLayout(form)

        self.notify_complete_check = QCheckBox("", tab)
        self.notify_complete_check.setObjectName("AigisNotifyCompleteCheck")
        layout.addLayout(
            self._wrap_with_help(self.notify_complete_check, "notify_on_complete", tab)
        )

        layout.addStretch(1)
        self.tabs.addTab(tab, "General")

    def _build_cli_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        self.cli_intro_lbl = self._hint_label("", tab)
        layout.addWidget(self.cli_intro_lbl)

        form = QFormLayout()
        form.setSpacing(8)

        self.cli_preset_lbl = QLabel("", tab)
        self.acp_preset_combo = QComboBox(tab)
        for name in ACP_PRESETS.keys():
            self.acp_preset_combo.addItem(name)
        self.acp_preset_combo.currentTextChanged.connect(self._on_preset_changed)
        form.addRow(
            self.cli_preset_lbl,
            self._wrap_with_help(self.acp_preset_combo, "cli_preset", tab),
        )

        self.cli_cmd_lbl = QLabel("", tab)
        cmd_row = QHBoxLayout()
        cmd_row.setContentsMargins(0, 0, 0, 0)
        cmd_row.setSpacing(6)
        self.acp_cmd_edit = QLineEdit(tab)
        self.acp_cmd_edit.textChanged.connect(self._refresh_cli_status)
        cmd_row.addWidget(self.acp_cmd_edit, 1)
        self.cli_browse_btn = QPushButton("", tab)
        self.cli_browse_btn.setObjectName("AigisCliBrowseBtn")
        self.cli_browse_btn.clicked.connect(self._on_browse_cli_command)
        cmd_row.addWidget(self.cli_browse_btn)
        form.addRow(
            self.cli_cmd_lbl,
            self._wrap_with_help(cmd_row, "cli_command", tab),
        )

        self.cli_args_lbl = QLabel("", tab)
        self.acp_args_edit = QLineEdit(tab)
        form.addRow(
            self.cli_args_lbl,
            self._wrap_with_help(self.acp_args_edit, "cli_args", tab),
        )

        self.cli_status_lbl = QLabel("", tab)
        self.cli_status_value = QLabel("", tab)
        self.cli_status_value.setObjectName("AigisCliStatusValue")
        self.cli_status_value.setWordWrap(True)
        self.cli_status_value.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.cli_status_lbl, self.cli_status_value)

        layout.addLayout(form)
        layout.addStretch(1)
        self.tabs.addTab(tab, "CLI")

    def _build_api_key_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        self.api_intro_lbl = self._hint_label("", tab)
        layout.addWidget(self.api_intro_lbl)

        form = QFormLayout()
        form.setSpacing(8)

        self.provider_lbl = QLabel("", tab)
        self.provider_combo = QComboBox(tab)
        self.provider_combo.addItems(
            ["gemini", "openai", "anthropic", "openai_compatible"]
        )
        self.provider_combo.currentTextChanged.connect(self._on_provider_changed)
        form.addRow(
            self.provider_lbl,
            self._wrap_with_help(self.provider_combo, "provider", tab),
        )

        self.base_url_lbl = QLabel("", tab)
        self.base_url_edit = QLineEdit(tab)
        form.addRow(
            self.base_url_lbl,
            self._wrap_with_help(self.base_url_edit, "base_url", tab),
        )

        self.model_lbl = QLabel("", tab)
        model_row = QHBoxLayout()
        model_row.setContentsMargins(0, 0, 0, 0)
        model_row.setSpacing(6)
        self.model_combo = QComboBox(tab)
        self.model_combo.setEditable(True)
        model_row.addWidget(self.model_combo, 1)
        self.refresh_models_btn = QPushButton("", tab)
        self.refresh_models_btn.clicked.connect(self._on_refresh_models)
        model_row.addWidget(self.refresh_models_btn)
        form.addRow(self.model_lbl, self._wrap_with_help(model_row, "model", tab))

        self.api_key_lbl = QLabel("", tab)
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        self.api_key_edit = QLineEdit(tab)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        key_row.addWidget(self.api_key_edit, 1)
        self.save_key_btn = QPushButton("", tab)
        self.save_key_btn.clicked.connect(self._on_save_api_key)
        key_row.addWidget(self.save_key_btn)
        form.addRow(self.api_key_lbl, self._wrap_with_help(key_row, "api_key", tab))

        self.temp_lbl = QLabel("", tab)
        self.temp_spin = QDoubleSpinBox(tab)
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        form.addRow(
            self.temp_lbl,
            self._wrap_with_help(self.temp_spin, "temperature", tab),
        )

        self.max_steps_lbl = QLabel("", tab)
        self.max_steps_spin = QSpinBox(tab)
        self.max_steps_spin.setRange(1, 100)
        form.addRow(
            self.max_steps_lbl,
            self._wrap_with_help(self.max_steps_spin, "max_steps", tab),
        )

        layout.addLayout(form)
        layout.addStretch(1)
        self.tabs.addTab(tab, "API-Key")

    def _build_skills_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        self.skills_intro_lbl = self._hint_label("", tab)
        layout.addWidget(self.skills_intro_lbl)

        self.skills_search_edit = QLineEdit(tab)
        self.skills_search_edit.setObjectName("AigisSkillsSearch")
        self.skills_search_edit.textChanged.connect(self._render_skills_rows)
        layout.addWidget(self.skills_search_edit)

        self._skills_scroll = QScrollArea(tab)
        self._skills_scroll.setWidgetResizable(True)
        self._skills_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._skills_container = QWidget(self._skills_scroll)
        self._skills_list_layout = QVBoxLayout(self._skills_container)
        self._skills_list_layout.setContentsMargins(0, 0, 2, 0)
        self._skills_list_layout.setSpacing(6)
        self._skills_list_layout.addStretch(1)
        self._skills_scroll.setWidget(self._skills_container)
        layout.addWidget(self._skills_scroll, 1)

        self.custom_dirs_lbl = QLabel("", tab)
        layout.addWidget(self.custom_dirs_lbl)

        self.custom_dirs_list = QListWidget(tab)
        self.custom_dirs_list.setMaximumHeight(88)
        layout.addWidget(self.custom_dirs_list)

        dir_btn_row = QHBoxLayout()
        dir_btn_row.setContentsMargins(0, 0, 0, 0)
        dir_btn_row.setSpacing(6)
        self.add_skill_dir_btn = QPushButton("", tab)
        self.add_skill_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_skill_dir_btn.clicked.connect(self._on_add_skill_dir)
        self.remove_skill_dir_btn = QPushButton("", tab)
        self.remove_skill_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_skill_dir_btn.clicked.connect(self._on_remove_skill_dir)
        dir_btn_row.addWidget(self.add_skill_dir_btn)
        dir_btn_row.addWidget(self.remove_skill_dir_btn)
        dir_btn_row.addStretch(1)
        layout.addLayout(dir_btn_row)

        self._detected_skills: list[SkillInfo] = []
        self._always_on_set: set[str] = set()
        self._custom_skill_dirs: list[str] = []
        self._skill_toggle_buttons: list[tuple[str, QPushButton]] = []
        self.tabs.addTab(tab, "Skills")

    def _current_custom_skill_dirs(self) -> list[str]:
        return list(self._custom_skill_dirs)

    def _rescan_skills(self) -> None:
        self._detected_skills = discover_skills(custom_dirs=self._custom_skill_dirs)
        self._render_skills_rows()

    def _render_skills_rows(self) -> None:
        t = self._t
        while self._skills_list_layout.count() > 1:
            item = self._skills_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._skill_toggle_buttons.clear()

        query = (self.skills_search_edit.text() or "").strip().lower()
        filtered = [
            sk
            for sk in self._detected_skills
            if not query
            or query in sk.name.lower()
            or query in sk.description.lower()
            or query in sk.source.lower()
        ]
        u = card_colors(self._dark)["ui"]
        sk_col = mention_colors(self._dark)["skill"]

        if not filtered:
            empty_lbl = QLabel(t("No matching skills found."), self._skills_container)
            empty_lbl.setStyleSheet(f"color: {u['muted']}; font-size: 12px; padding: 8px;")
            self._skills_list_layout.insertWidget(0, empty_lbl)
            return

        for sk in filtered:
            row = QFrame(self._skills_container)
            row.setObjectName("AigisSkillRow")
            row.setStyleSheet(
                f"QFrame#AigisSkillRow {{ background-color: {u['surface']}; border: 1px solid {u['border']}; border-radius: 6px; }}"
            )
            rlay = QHBoxLayout(row)
            rlay.setContentsMargins(10, 7, 10, 7)
            rlay.setSpacing(8)

            icon_lbl = QLabel(row)
            icon_lbl.setFixedSize(16, 16)
            icon_lbl.setPixmap(svg_pixmap("mention_skill", sk_col["fg"], 15))
            rlay.addWidget(icon_lbl)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(2)

            top_line = QHBoxLayout()
            top_line.setContentsMargins(0, 0, 0, 0)
            top_line.setSpacing(6)
            name_lbl = QLabel(f"/{sk.name}", row)
            name_lbl.setStyleSheet(f"font-weight: 700; font-size: 12px; color: {u['text']}; border: none;")
            top_line.addWidget(name_lbl)

            src_badge = QLabel(t(sk.source), row)
            src_badge.setStyleSheet(
                f"font-size: 10px; font-weight: 600; color: {sk_col['fg']}; "
                f"background-color: {sk_col['bg']}; border: 1px solid {sk_col['border']}; "
                "border-radius: 3px; padding: 1px 5px;"
            )
            top_line.addWidget(src_badge)
            top_line.addStretch(1)
            text_col.addLayout(top_line)

            desc_txt = sk.description or sk.path
            desc_lbl = QLabel(desc_txt, row)
            desc_lbl.setToolTip(desc_txt)
            desc_lbl.setMinimumWidth(0)
            desc_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            desc_lbl.setStyleSheet(f"font-size: 11px; color: {u['muted']}; border: none;")
            desc_lbl.setMaximumHeight(16)
            desc_elided = desc_lbl.fontMetrics().elidedText(
                desc_txt, Qt.TextElideMode.ElideRight, 340
            )
            desc_lbl.setText(desc_elided)
            text_col.addWidget(desc_lbl)
            rlay.addLayout(text_col, 1)

            is_always = sk.name.lower() in self._always_on_set
            tog = QPushButton(t("Always") if is_always else t("Manual"), row)
            tog.setCheckable(True)
            tog.setChecked(is_always)
            tog.setCursor(Qt.CursorShape.PointingHandCursor)
            tog.setMinimumWidth(68)
            self._style_skill_toggle(tog, is_always, u)
            tog.toggled.connect(
                lambda checked, sname=sk.name, btn=tog: self._on_skill_always_toggled(sname, checked, btn)
            )
            rlay.addWidget(tog)
            self._skill_toggle_buttons.append((sk.name, tog))
            self._skills_list_layout.insertWidget(self._skills_list_layout.count() - 1, row)

    @staticmethod
    def _style_skill_toggle(btn: QPushButton, active: bool, u: dict) -> None:
        if active:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {u['accent']}; color: {u['on_accent']}; "
                f"border: 1px solid {u['accent']}; border-radius: 6px; padding: 3px 10px; font-size: 11px; font-weight: 600; }}"
            )
        else:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {u['panel']}; color: {u['text']}; "
                f"border: 1px solid {u['border_ui']}; border-radius: 6px; padding: 3px 10px; font-size: 11px; font-weight: 600; }}"
            )

    def _on_skill_always_toggled(self, skill_name: str, checked: bool, btn: QPushButton) -> None:
        key = skill_name.strip().lower()
        if checked:
            self._always_on_set.add(key)
        else:
            self._always_on_set.discard(key)
        btn.setText(self._t("Always") if checked else self._t("Manual"))
        self._style_skill_toggle(btn, checked, card_colors(self._dark)["ui"])

    def _refresh_custom_dirs_list(self) -> None:
        self.custom_dirs_list.clear()
        for raw_dir in self._custom_skill_dirs:
            item = QListWidgetItem(sanitize_path(raw_dir), self.custom_dirs_list)
            item.setData(Qt.ItemDataRole.UserRole, raw_dir)
            item.setToolTip(sanitize_path(raw_dir))

    def _on_add_skill_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self._t("Select Skill Folder"))
        if not chosen:
            return
        norm = os.path.abspath(chosen)
        if norm not in self._custom_skill_dirs:
            self._custom_skill_dirs.append(norm)
            self._refresh_custom_dirs_list()
            self._rescan_skills()

    def _on_remove_skill_dir(self) -> None:
        row = self.custom_dirs_list.currentRow()
        if row < 0:
            return
        item = self.custom_dirs_list.item(row)
        raw_dir = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if raw_dir in self._custom_skill_dirs:
            self._custom_skill_dirs.remove(raw_dir)
        elif 0 <= row < len(self._custom_skill_dirs):
            self._custom_skill_dirs.pop(row)
        self._refresh_custom_dirs_list()
        self._rescan_skills()

    def _build_users_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        self.users_intro_lbl = self._hint_label("", tab)
        layout.addWidget(self.users_intro_lbl)

        user_row = QHBoxLayout()
        user_row.setSpacing(6)
        self.active_user_lbl = QLabel("", tab)
        user_row.addWidget(self.active_user_lbl)

        self.user_combo = QComboBox(tab)
        self.user_combo.setObjectName("AigisUserCombo")
        self.user_combo.currentIndexChanged.connect(self._on_user_selected)
        user_row.addWidget(self.user_combo, 1)

        self.add_user_btn = QPushButton("", tab)
        self.add_user_btn.clicked.connect(self._on_add_user)
        user_row.addWidget(self.add_user_btn)

        self.delete_user_btn = QPushButton("", tab)
        self.delete_user_btn.clicked.connect(self._on_delete_user)
        user_row.addWidget(self.delete_user_btn)
        layout.addLayout(user_row)

        self.auto_learn_check = QCheckBox("", tab)
        layout.addWidget(self.auto_learn_check)

        self.memory_path_lbl = self._hint_label("", tab)
        layout.addWidget(self.memory_path_lbl)

        self.memory_lbl = QLabel("", tab)
        layout.addWidget(self.memory_lbl)

        self.memory_editor = QPlainTextEdit(tab)
        self.memory_editor.setObjectName("AigisMemoryEditor")
        layout.addWidget(self.memory_editor, 1)

        mem_btn_row = QHBoxLayout()
        mem_btn_row.addStretch(1)
        self.save_memory_btn = QPushButton("", tab)
        self.save_memory_btn.clicked.connect(self._on_save_memory)
        mem_btn_row.addWidget(self.save_memory_btn)
        layout.addLayout(mem_btn_row)

        self.tabs.addTab(tab, "Users")

    def _build_help_tab(self) -> None:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(6)

        self.help_intro_lbl = self._hint_label("", tab)
        outer.addWidget(self.help_intro_lbl)

        scroll = QScrollArea(tab)
        scroll.setObjectName("AigisHelpScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        container = QWidget(scroll)
        lay = QVBoxLayout(container)
        lay.setContentsMargins(2, 2, 4, 2)
        lay.setSpacing(6)

        self.help_topics = []
        for idx, (_title, _items) in enumerate(HELP_TOPICS):
            btn = QToolButton(container)
            btn.setObjectName("AigisHelpTopicBtn")
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setIconSize(QSize(13, 13))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

            body = QLabel(container)
            body.setObjectName("AigisHelpTopicBody")
            body.setWordWrap(True)
            body.setTextFormat(Qt.TextFormat.RichText)
            body.setOpenExternalLinks(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            body.setVisible(False)
            body.setContentsMargins(12, 4, 8, 8)

            btn.toggled.connect(
                lambda checked, i=idx: self._on_help_topic_toggled(i, checked)
            )
            lay.addWidget(btn)
            lay.addWidget(body)
            self.help_topics.append((btn, body))

        lay.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll, 1)
        self.tabs.addTab(tab, "Help")

    def _build_about_tab(self) -> None:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(tab)
        scroll.setObjectName("AigisAboutScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        container = QWidget(scroll)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(12)
        self.about_logo = QLabel(container)
        self.about_logo.setFixedSize(56, 56)
        self.about_logo.setPixmap(brand_pixmap(56))
        self.about_logo.setStyleSheet("background: transparent; border: none;")
        head.addWidget(self.about_logo, 0, Qt.AlignmentFlag.AlignTop)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.about_name_lbl = QLabel("AIGIS", container)
        self.about_name_lbl.setObjectName("AigisAboutName")
        title_col.addWidget(self.about_name_lbl)

        self.about_version_lbl = QLabel("", container)
        self.about_version_lbl.setObjectName("AigisAboutVersion")
        self.about_version_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        title_col.addWidget(self.about_version_lbl)

        self.about_runtime_lbl = QLabel("", container)
        self.about_runtime_lbl.setObjectName("AigisAboutMuted")
        self.about_runtime_lbl.setWordWrap(True)
        title_col.addWidget(self.about_runtime_lbl)
        head.addLayout(title_col, 1)
        layout.addLayout(head)

        self.about_desc_lbl = QLabel("", container)
        self.about_desc_lbl.setWordWrap(True)
        layout.addWidget(self.about_desc_lbl)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(12)
        self.about_license_lbl = QLabel("", container)
        self.about_license_lbl.setObjectName("AigisAboutMuted")
        meta_row.addWidget(self.about_license_lbl)

        self.about_github_btn = QPushButton("", container)
        self.about_github_btn.setObjectName("AigisAboutLink")
        self.about_github_btn.setAutoDefault(False)
        self.about_github_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.about_github_btn.setToolTip(GITHUB_URL)
        self.about_github_btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.about_github_btn.clicked.connect(self._open_github)
        meta_row.addWidget(self.about_github_btn)
        meta_row.addStretch(1)
        layout.addLayout(meta_row)

        self.about_info_title_lbl = QLabel("", container)
        self.about_info_title_lbl.setObjectName("AigisAboutSectionTitle")
        layout.addWidget(self.about_info_title_lbl)

        self.about_info_box = QPlainTextEdit(container)
        self.about_info_box.setObjectName("AigisAboutInfoBox")
        self.about_info_box.setReadOnly(True)
        self.about_info_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.about_info_box.setMinimumHeight(140)
        self.about_info_box.setMaximumHeight(152)
        layout.addWidget(self.about_info_box)

        btn_row = QHBoxLayout()
        self.about_copy_btn = QPushButton("", container)
        self.about_copy_btn.setObjectName("AigisAboutCopyBtn")
        self.about_copy_btn.setAutoDefault(False)
        self.about_copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.about_copy_btn.clicked.connect(self._on_copy_system_info)
        btn_row.addWidget(self.about_copy_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)
        layout.addStretch(1)

        scroll.setWidget(container)
        self.tabs.addTab(tab, "About")

    def _build_sidebar(self) -> None:
        lay = QVBoxLayout(self.sidebar)
        lay.setContentsMargins(8, 10, 8, 10)
        lay.setSpacing(4)
        self._sidebar_layout = lay

        self.sidebar_toggle = _RailButton(self.sidebar)
        self.sidebar_toggle.setObjectName("AigisRailToggle")
        self.sidebar_toggle.clicked.connect(lambda _=False: self.toggle_sidebar())
        lay.addWidget(self.sidebar_toggle)

        self.rail_buttons: list[_RailButton] = []
        for index in range(self.tabs.count()):
            btn = _RailButton(self.sidebar)
            btn.setObjectName("AigisRailItem")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, i=index: self.tabs.setCurrentIndex(i))
            lay.addWidget(btn)
            self.rail_buttons.append(btn)
        lay.addStretch(1)

        self.tabs.currentChanged.connect(self._sync_rail_selection)
        self._toggle_shortcut = QShortcut(QKeySequence("Ctrl+B"), self)
        self._toggle_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._toggle_shortcut.activated.connect(self.toggle_sidebar)

        prev = self.sidebar_toggle
        for btn in self.rail_buttons:
            QWidget.setTabOrder(prev, btn)
            prev = btn

    @property
    def sidebar_collapsed(self) -> bool:
        """True when the left navigation rail is collapsed to 48 px icons only."""
        return self._sidebar_collapsed

    def toggle_sidebar(self) -> None:
        """Toggle between 148 px icon+label rail and 48 px icon+tooltip rail."""
        self.set_sidebar_collapsed(not self._sidebar_collapsed)

    def set_sidebar_collapsed(self, collapsed: bool, persist: bool = True) -> None:
        """Set left sidebar collapsed state and optionally store it in QgsSettings."""
        self._sidebar_collapsed = bool(collapsed)
        if persist:
            QgsSettings().setValue(SIDEBAR_SETTING_KEY, self._sidebar_collapsed)
        self.sidebar.setFixedWidth(
            SIDEBAR_WIDTH_COLLAPSED
            if self._sidebar_collapsed
            else SIDEBAR_WIDTH_EXPANDED
        )
        if hasattr(self, "_sidebar_layout"):
            if self._sidebar_collapsed:
                self._sidebar_layout.setContentsMargins(6, 10, 6, 10)
            else:
                self._sidebar_layout.setContentsMargins(8, 10, 8, 10)
        self._refresh_rail_labels()

    def _refresh_rail_labels(self) -> None:
        if not hasattr(self, "rail_buttons"):
            return
        collapsed = self._sidebar_collapsed
        toggle_word = self._t("Expand") if collapsed else self._t("Collapse")
        self.sidebar_toggle.setText("" if collapsed else toggle_word)
        self.sidebar_toggle.setToolTip(f"{toggle_word} (Ctrl+B)")
        self.sidebar_toggle.setAccessibleName(toggle_word)
        self.sidebar_toggle.setProperty("collapsed", collapsed)
        for index, btn in enumerate(self.rail_buttons):
            label = self.tabs.tabText(index)
            btn.setText("" if collapsed else label)
            btn.setToolTip(label if collapsed else "")
            btn.setAccessibleName(label)
            btn.setProperty("collapsed", collapsed)
        self._refresh_rail_icons()
        for btn in [self.sidebar_toggle, *self.rail_buttons]:
            st = btn.style()
            if st is not None:
                st.unpolish(btn)
                st.polish(btn)

    def _refresh_rail_icons(self) -> None:
        if not hasattr(self, "rail_buttons"):
            return
        pal = _rail_palette(self._dark)
        self.sidebar_toggle.setIcon(svg_icon("sidebar_toggle", pal["muted"], 16))
        self.sidebar_toggle.setIconSize(QSize(16, 16))
        for index, btn in enumerate(self.rail_buttons):
            color = pal["active_fg"] if btn.isChecked() else pal["muted"]
            btn.setIcon(svg_icon(_NAV_ICONS[index], color, 16))
            btn.setIconSize(QSize(16, 16))

    def _sync_rail_selection(self, *_args) -> None:
        if not hasattr(self, "rail_buttons"):
            return
        current = self.tabs.currentIndex()
        for index, btn in enumerate(self.rail_buttons):
            btn.blockSignals(True)
            btn.setChecked(index == current)
            btn.blockSignals(False)
        self._refresh_rail_icons()

    def _settings_extra_qss(self, dark: bool) -> str:
        c = _rail_palette(dark)
        r = "QDialog#AigisSettingsDialog"
        return f"""
        {r} QFrame#AigisSettingsRail {{
            background-color: {c['surface']};
            border: none;
            border-right: 1px solid {c['border']};
            border-radius: 0px;
        }}
        {r} QTabWidget::pane {{
            background-color: {c['panel']};
            border: none;
            border-radius: 0px;
            padding: 12px 16px;
        }}
        {r} QFrame#AigisSettingsFooter {{
            background-color: {c['surface']};
            border: none;
            border-top: 1px solid {c['border']};
            border-radius: 0px;
        }}
        {r} QPushButton#AigisRailItem, {r} QPushButton#AigisRailToggle {{
            background-color: transparent;
            color: {c['muted']};
            border: 1px solid transparent;
            border-radius: 7px;
            padding: 5px 8px;
            min-height: 24px;
            text-align: left;
            font-size: 11.5px;
            font-weight: 600;
        }}
        {r} QPushButton#AigisRailItem[collapsed="true"],
        {r} QPushButton#AigisRailToggle[collapsed="true"] {{
            padding: 5px 0px;
            text-align: center;
        }}
        {r} QPushButton#AigisRailToggle {{
            background-color: {c['panel']};
            color: {c['text']};
            border: 1px solid {c['border']};
            font-weight: 600;
            margin-bottom: 4px;
        }}
        {r} QPushButton#AigisRailItem:hover, {r} QPushButton#AigisRailToggle:hover {{
            background-color: {c['hover']};
            color: {c['text']};
        }}
        {r} QPushButton#AigisRailItem:checked {{
            background-color: {c['active_bg']};
            border: 1px solid {c['active_border']};
            color: {c['active_fg']};
        }}
        {r} QPushButton#AigisRailItem:focus, {r} QPushButton#AigisRailToggle:focus {{
            border: 2px solid {c['focus']};
        }}
        {r} QLabel#AigisAboutName {{
            color: {c['text']};
            font-size: 18px;
            font-weight: 800;
        }}
        {r} QLabel#AigisAboutVersion {{
            color: {c['active_fg']};
            font-size: 12px;
            font-weight: 700;
        }}
        {r} QLabel#AigisAboutMuted {{
            color: {c['muted']};
            font-size: 11px;
        }}
        {r} QLabel#AigisAboutSectionTitle {{
            color: {c['text']};
            font-size: 11.5px;
            font-weight: 700;
        }}
        {r} QPushButton#AigisAboutLink {{
            background: transparent;
            color: {c['link']};
            border: 2px solid transparent;
            border-radius: 4px;
            padding: 2px 4px;
            text-align: left;
            text-decoration: underline;
            font-size: 11.5px;
            font-weight: 600;
        }}
        {r} QPushButton#AigisAboutLink:focus {{
            border: 2px solid {c['focus']};
        }}
        {r} QPushButton#AigisAboutCopyBtn {{
            background-color: {c['primary']};
            color: {c['primary_text']};
            border: 2px solid {c['primary']};
            border-radius: 7px;
            padding: 5px 14px;
            min-height: 22px;
            font-size: 11.5px;
            font-weight: 600;
        }}
        {r} QPushButton#AigisAboutCopyBtn:focus {{
            border: 2px solid {c['focus']};
        }}
        {r} QPlainTextEdit#AigisAboutInfoBox {{
            background-color: {c['surface']};
            color: {c['text']};
            border: 1px solid {c['border_ui']};
            border-radius: 6px;
            font-size: 11px;
        }}
        {r} QPlainTextEdit#AigisAboutInfoBox:focus {{
            border: 2px solid {c['focus']};
        }}
        """

    def about_system_info(self) -> str:
        """Return sanitized runtime and configuration lines for the About tab."""
        return build_system_info_text()

    def _open_github(self) -> None:
        QDesktopServices.openUrl(QUrl(GITHUB_URL))

    def _on_copy_system_info(self) -> None:
        text = self.about_info_box.toPlainText() or self.about_system_info()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self.about_copy_btn.setText(self._t("Copied"))
        if self._copy_reset_timer is None:
            self._copy_reset_timer = QTimer(self)
            self._copy_reset_timer.setSingleShot(True)
            self._copy_reset_timer.timeout.connect(self._reset_copy_button)
        self._copy_reset_timer.start(1800)

    def _reset_copy_button(self) -> None:
        self.about_copy_btn.setText(self._t("Copy System Info"))

    def _retranslate_about(self) -> None:
        t = self._t
        version = read_plugin_version()
        try:
            qgis_ver = str(Qgis.QGIS_VERSION)
        except Exception:
            qgis_ver = "unknown"
        py_ver = sys.version.split()[0]
        self.about_version_lbl.setText(t("Version {0}").format(version))
        self.about_runtime_lbl.setText(
            f"QGIS {qgis_ver}  |  Qt {qVersion()} ({detect_qt_binding()})  |  Python {py_ver}"
        )
        self.about_desc_lbl.setText(
            t(
                "AIGIS is a geospatial AI assistant dock inside QGIS. It inspects active layers, "
                "runs Processing tools, styles maps, builds Print Layouts, and records reversible actions in TaskJournal."
            )
        )
        self.about_license_lbl.setText(t("License: GPL-3.0"))
        self.about_github_btn.setText(t("Open on GitHub"))
        self.about_info_title_lbl.setText(t("System information (sanitized)"))
        self.about_info_box.setPlainText(self.about_system_info())
        if self._copy_reset_timer is None or not self._copy_reset_timer.isActive():
            self.about_copy_btn.setText(t("Copy System Info"))

    def _on_help_topic_toggled(self, index: int, checked: bool) -> None:
        if not (0 <= index < len(self.help_topics)):
            return
        btn, body = self.help_topics[index]
        body.setVisible(bool(checked))
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        u = card_colors(dark)["ui"]
        icon_name = "chevron_down" if checked else "chevron_right"
        btn.setIcon(svg_icon(icon_name, u["accent"] if checked else u["muted"], 13))

    def help_plain_text(self) -> str:
        """Return all Help topic titles and items joined as plain text."""
        parts: list[str] = []
        for btn, body in self.help_topics:
            parts.append(btn.text())
            txt = re.sub(r"<[^>]+>", " ", body.text())
            parts.append(html.unescape(re.sub(r"\s+", " ", txt).strip()))
        return "\n".join(parts)

    def _build_help_specs(self) -> dict[str, tuple[str, str, str, str]]:
        """Return localized (title, function, requirement, example) tuples for each ? button."""
        t = self._t
        return {
            "connection_mode": (
                t("Connection Mode"),
                t("Choose whether AIGIS runs through an installed CLI agent or calls an API / local model directly."),
                t("CLI mode requires an installed agent CLI; API-Key mode requires an API key or a running local server such as Ollama."),
                t("Select Local Agent CLI for Antigravity/Claude/Codex/Copilot, or Direct API Key / Local AI for Gemini/OpenAI/Ollama."),
            ),
            "ui_language": (
                t("UI Language"),
                t("Sets the language used in the AIGIS sidebar, Settings tabs, ? hints, and Help guide."),
                t("None. Works immediately across 13 built-in languages."),
                t("Choose Auto (Follow QGIS) or pick Indonesia / English directly."),
            ),
            "ui_theme": (
                t("Theme"),
                t("Controls light or dark styling for chat bubbles, menus, and dialogs."),
                t("Follow QGIS reads your active QGIS palette automatically."),
                t("Use Follow QGIS, Light, or Dark."),
            ),
            "response_style": (
                t("Response Style"),
                t("Adjusts how verbose AI answers should be."),
                t("Applied to new prompts and sessions."),
                t("Pick Normal for detailed explanations or Concise (Caveman) for short, direct answers."),
            ),
            "notify_on_complete": (
                t("Completion Notifications"),
                t("Sends a native OS notification when the AI finishes a response, encounters an error, or waits for permission."),
                t("Enabled by default; non-blocking so it will not steal focus from QGIS. Uses a 4-second header badge when OS notifications are unavailable."),
                t("Uncheck if you prefer silent updates inside the AIGIS panel only."),
            ),
            "welcome_animation": (
                t("Welcome Background Animation"),
                t("Controls the subtle topographic contour motion on the Welcome screen."),
                t("Runs only on the Welcome screen at low frame rate and pauses automatically while chatting or minimized."),
                t("Pick Subtle for full contours, Reduced for slower motion, or Off for a static Welcome screen."),
            ),
            "cli_preset": (
                t("CLI Preset"),
                t("Selects a ready-to-run Local Agent CLI without filling commands manually."),
                t("Antigravity uses `agy`; Claude Code and Codex require Node.js (`npx`); GitHub Copilot requires `copilot`."),
                t("Choose Antigravity, Claude Code, Codex, GitHub Copilot, or Custom."),
            ),
            "cli_command": (
                t("Command"),
                t("Optional custom executable path if you want to override auto-detection."),
                t("Leave blank for built-in presets; fill only for Custom or non-standard install paths."),
                t("Leave blank for presets, or enter e.g. `my-acp-cli` for Custom."),
            ),
            "cli_args": (
                t("Arguments"),
                t("Command-line arguments passed when launching the CLI in ACP mode."),
                t("Updated automatically when you pick a preset."),
                t("Examples: `acp` (Antigravity), `-y @agentclientprotocol/claude-agent-acp`, `--acp` (Copilot)."),
            ),
            "provider": (
                t("Provider"),
                t("Selects which API protocol AIGIS uses in Direct API-Key / Local AI mode."),
                t("Cloud providers require an API key; `openai_compatible` works with Ollama, LM Studio, or OpenRouter."),
                t("Pick `gemini`, `openai`, `anthropic`, or `openai_compatible`."),
            ),
            "base_url": (
                t("Base URL"),
                t("Optional custom endpoint URL for local servers or API proxies."),
                t("Required for local AI servers like Ollama or LM Studio; leave blank for official cloud endpoints."),
                t("Ollama: `http://localhost:11434/v1` • LM Studio: `http://localhost:1234/v1`"),
            ),
            "model": (
                t("Model"),
                t("Chooses the default model used for API-Key / Local AI conversations."),
                t("Click Refresh models after entering your API key or Ollama Base URL to populate the chat dropdown too."),
                t("Examples: `gemini-2.5-flash`, `gpt-4o`, `claude-sonnet-4-5`, or `llama3.2`."),
            ),
            "api_key": (
                t("API Key"),
                t("Secret key used to authenticate with your chosen cloud provider."),
                t("Leave blank for offline Ollama/LM Studio. Typed keys are saved automatically when you click OK."),
                t("Paste your provider key, then click Save Key or OK."),
            ),
            "temperature": (
                t("Temperature"),
                t("Controls randomness vs. deterministic precision in model replies."),
                t("Supported by all API-Key providers (0.0 to 2.0)."),
                t("Keep `0.2` for reliable GIS tool calls and PyQGIS code."),
            ),
            "max_steps": (
                t("Max Steps"),
                t("Maximum tool-calling iterations allowed per user prompt in API-Key mode."),
                t("Prevents runaway loops on multi-step spatial workflows."),
                t("Default `25` works well for multi-step Processing and layout tasks."),
            ),
        }

    def _show_help_popup(self, key: str, anchor_btn: QPushButton) -> None:
        if self._active_popup is not None:
            self._active_popup.close()
            self._active_popup.deleteLater()
            self._active_popup = None

        specs = self._build_help_specs()
        title, fn_txt, req_txt, ex_txt = specs.get(
            key, (self._t("Help"), "", "", "")
        )
        t = self._t
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        code_bg = card_colors(dark)["assistant"].get("code_bg", card_colors(dark)["ui"]["surface"])
        body = (
            f"<b>{html.escape(t('Function:'))}</b> {_format_inline_code(fn_txt, code_bg)}<br><br>"
            f"<b>{html.escape(t('Requirement:'))}</b> {_format_inline_code(req_txt, code_bg)}<br><br>"
            f"<b>{html.escape(t('Example:'))}</b> {_format_inline_code(ex_txt, code_bg)}"
        )
        popup = _HintPopup(title, body, dark=dark, parent=self)
        global_pos = anchor_btn.mapToGlobal(QPoint(anchor_btn.width() - popup.sizeHint().width(), anchor_btn.height() + 4))
        popup.move(global_pos)
        popup.show()
        self._active_popup = popup

    def _refresh_help_topics(self) -> None:
        t = self._t
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        pal = card_colors(dark)
        u = pal["ui"]
        code_bg = pal["assistant"].get("code_bg", u["surface"])
        self.help_intro_lbl.setText(
            t("Click any topic below to expand quick instructions.")
        )
        for idx, (raw_title, raw_items) in enumerate(HELP_TOPICS):
            if idx >= len(self.help_topics):
                break
            btn, body = self.help_topics[idx]
            btn.setText(t(raw_title))
            checked = btn.isChecked()
            icon_name = "chevron_down" if checked else "chevron_right"
            btn.setIcon(svg_icon(icon_name, u["accent"] if checked else u["muted"], 13))
            lis = "".join(
                f"<li style='margin-bottom: 4px;'>{_format_inline_code(t(item), code_bg)}</li>"
                for item in raw_items
            )
            body.setText(
                f"<ul style='margin: 2px 0 4px 16px; padding-left: 8px; color: {u['text']};'>{lis}</ul>"
            )
            body.setStyleSheet(
                f"color: {u['text']}; background: transparent; border: none; font-size: 11.5px;"
            )
            body.setVisible(checked)

    def retranslate_ui(self) -> None:
        """Apply translations to all tabs, labels, tooltips, and the Help guide."""
        t = self._t
        self.setWindowTitle(t("AIGIS Settings"))
        self.tabs.setTabText(TAB_GENERAL, t("General"))
        self.tabs.setTabText(TAB_CLI, t("CLI"))
        self.tabs.setTabText(TAB_API_KEY, t("API-Key"))
        self.tabs.setTabText(TAB_SKILLS, t("Skills"))
        self.tabs.setTabText(TAB_USERS, t("Users"))
        self.tabs.setTabText(TAB_HELP, t("Help"))
        self.tabs.setTabText(TAB_ABOUT, t("About"))
        self._refresh_rail_labels()
        self._retranslate_about()

        self.general_intro_lbl.setText(
            t("Choose how AIGIS connects to an AI model, plus your preferred language and theme.")
        )
        self.radio_acp.setText(
            t("Local Agent CLI (Antigravity, Claude Code, Codex, Copilot; no API key needed)")
        )
        self.radio_byok.setText(
            t("Direct API Key / Local AI (Gemini, OpenAI, Claude, or offline Ollama)")
        )
        self.lang_lbl.setText(t("UI Language:"))
        self.lang_combo.setItemText(0, t("Auto (Follow QGIS)"))
        self.theme_lbl.setText(t("Theme:"))
        self.theme_combo.setItemText(0, t("Follow QGIS"))
        self.theme_combo.setItemText(1, t("Light"))
        self.theme_combo.setItemText(2, t("Dark"))
        self.style_lbl.setText(t("Response Style:"))
        self.style_combo.setItemText(0, t("Normal"))
        self.style_combo.setItemText(1, t("Concise (Caveman)"))
        self.anim_lbl.setText(t("Welcome Background Animation:"))
        self.anim_combo.setItemText(0, t("Subtle"))
        self.anim_combo.setItemText(1, t("Reduced"))
        self.anim_combo.setItemText(2, t("Off"))
        self.notify_complete_check.setText(
            t("Show OS notification when AI finishes or needs approval")
        )

        self.cli_intro_lbl.setText(
            t("Use an AI CLI already signed in on your PC. Select a preset and leave Command blank for auto-detection.")
        )
        self.cli_preset_lbl.setText(t("CLI Preset:"))
        self.cli_cmd_lbl.setText(t("Command:"))
        self.acp_cmd_edit.setPlaceholderText(
            t("Leave blank for auto-detected preset command")
        )
        self.cli_browse_btn.setText(t("Browse…"))
        self.cli_args_lbl.setText(t("Arguments:"))
        self.cli_status_lbl.setText(t("Detection Status:"))
        self._refresh_cli_status()

        self.api_intro_lbl.setText(
            t("Use your own API key (Gemini, OpenAI, Anthropic) or connect offline via Ollama (http://localhost:11434/v1).")
        )
        self.provider_lbl.setText(t("Provider:"))
        self.base_url_lbl.setText(t("Base URL:"))
        self.base_url_edit.setPlaceholderText(
            t("Optional (e.g., http://localhost:11434/v1 for Ollama)")
        )
        self.model_lbl.setText(t("Model:"))
        self.refresh_models_btn.setText(t("Refresh models"))
        self.api_key_lbl.setText(t("API Key:"))
        self.api_key_edit.setPlaceholderText(
            t("Stored securely on your PC (leave blank for Ollama)")
        )
        self.save_key_btn.setText(t("Save Key"))
        self.temp_lbl.setText(t("Temperature:"))
        self.max_steps_lbl.setText(t("Max Steps:"))

        self.skills_intro_lbl.setText(
            t("Detected SKILL.md agent skills from built-in GIS workflows, user home directories, active project, and custom folders.")
        )
        self.skills_search_edit.setPlaceholderText(t("Search detected skills..."))
        self.custom_dirs_lbl.setText(t("Custom Skill Folders"))
        self.add_skill_dir_btn.setText(t("Add skill folder"))
        self.remove_skill_dir_btn.setText(t("Remove"))
        if hasattr(self, "_detected_skills"):
            self._render_skills_rows()

        self.users_intro_lbl.setText(
            t("Keep personal preferences and learned workflow notes in separate memory.md profiles outside chat history.")
        )
        self.active_user_lbl.setText(t("Profile:"))
        if self.user_combo.count() > 0 and self.user_combo.itemData(0) == "":
            self.user_combo.setItemText(0, t("(No active profile)"))
        self.add_user_btn.setText(t("Add User"))
        self.delete_user_btn.setText(t("Delete User"))
        self.auto_learn_check.setText(
            t("Automatically learn lasting GIS preferences from conversations")
        )
        self.memory_lbl.setText(t("Personal memory.md:"))
        self.memory_editor.setPlaceholderText(
            t("Add a user profile to view or edit personal memory notes...")
        )
        self.save_memory_btn.setText(t("Save Memory"))
        self._update_memory_path_hint()

        for btn in self.help_buttons:
            btn.setToolTip(t("Show help for this option"))

        ok_btn = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText(t("OK"))
        cancel_btn = self.button_box.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn is not None:
            cancel_btn.setText(t("Cancel"))

        self._refresh_help_topics()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            QTimer.singleShot(0, self.apply_theme)

    def apply_theme(self, *_args) -> None:
        """Apply consistent Light/Dark styling across tabs, inputs, and ? buttons."""
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        self._dark = dark
        pal = dialog_palette(dark)
        self.setPalette(pal)
        qss = dialog_stylesheet(dark, "AigisSettingsDialog") + self._settings_extra_qss(dark)
        # Reset stylesheet first when unchanged so Qt forces full child repolish on reopen.
        if self.styleSheet() == qss:
            self.setStyleSheet("")
        self.setStyleSheet(qss)
        st = self.style()
        if st is not None:
            st.unpolish(self)
            st.polish(self)
            for child in self.findChildren(QWidget):
                if child.parentWidget() is None:
                    continue
                child.setPalette(pal)
                st.unpolish(child)
                st.polish(child)
        self.update()
        self._refresh_rail_icons()
        if hasattr(self, "anim_icon_lbl"):
            u = card_colors(dark)["ui"]
            self.anim_icon_lbl.setPixmap(svg_pixmap("bg_motion", u["muted"], 15))
        if hasattr(self, "_detected_skills"):
            self._render_skills_rows()
        if hasattr(self, "cli_status_value"):
            self._refresh_cli_status()
        if hasattr(self, "help_topics"):
            self._refresh_help_topics()

    def _on_language_changed(self) -> None:
        self._sync_live_translator()
        self.retranslate_ui()

    def _load_into_ui(self) -> None:
        c = self._config
        if c.backend == "byok":
            self.radio_byok.setChecked(True)
        else:
            self.radio_acp.setChecked(True)

        self.lang_combo.blockSignals(True)
        idx_lang = self.lang_combo.findData(c.ui_language)
        if idx_lang >= 0:
            self.lang_combo.setCurrentIndex(idx_lang)
        self.lang_combo.blockSignals(False)

        self.theme_combo.blockSignals(True)
        idx_theme = self.theme_combo.findData(c.ui_theme)
        if idx_theme >= 0:
            self.theme_combo.setCurrentIndex(idx_theme)
        self.theme_combo.blockSignals(False)

        idx_style = self.style_combo.findData(c.response_style)
        if idx_style >= 0:
            self.style_combo.setCurrentIndex(idx_style)

        idx_anim = self.anim_combo.findData(c.welcome_animation)
        if idx_anim >= 0:
            self.anim_combo.setCurrentIndex(idx_anim)

        self.notify_complete_check.setChecked(notifications_enabled())

        self._always_on_set = {s.strip().lower() for s in (c.always_on_skills or ()) if s.strip()}
        self._custom_skill_dirs = list(c.custom_skill_dirs or ())
        self._refresh_custom_dirs_list()
        self._rescan_skills()

        norm_preset = normalize_acp_preset(c.acp_preset)
        self.acp_preset_combo.blockSignals(True)
        self.acp_preset_combo.setCurrentText(norm_preset)
        self.acp_preset_combo.blockSignals(False)
        self.acp_cmd_edit.blockSignals(True)
        self.acp_cmd_edit.setText(c.acp_command)
        self.acp_cmd_edit.blockSignals(False)
        self.acp_args_edit.setText(c.acp_args)

        self.provider_combo.blockSignals(True)
        self.provider_combo.setCurrentText(c.byok_provider)
        self._last_provider = c.byok_provider
        self.provider_combo.blockSignals(False)

        self.base_url_edit.setText(c.byok_base_url)

        cached_models, _ = load_cached_models(
            model_cache_key(
                AigisConfig(
                    backend="byok",
                    byok_provider=c.byok_provider,
                    byok_base_url=c.byok_base_url,
                )
            )
        )
        self.model_combo.clear()
        for m in cached_models:
            self.model_combo.addItem(m["id"])
        self.model_combo.setCurrentText(c.byok_model)
        self.temp_spin.setValue(c.temperature)
        self.max_steps_spin.setValue(c.max_steps)

        existing_key = get_api_key(c.byok_provider)
        if existing_key:
            self.api_key_edit.setText(existing_key)

        self.auto_learn_check.setChecked(self._memory_store.auto_learn_enabled())
        active_u = self._memory_store.active_user()
        self._reload_users_ui(select_slug=active_u["slug"] if active_u else "")

    def _reload_users_ui(self, select_slug: str = "") -> None:
        users = self._memory_store.list_users()
        self.user_combo.blockSignals(True)
        self.user_combo.clear()
        self.user_combo.addItem(self._t("(No active profile)"), "")
        for u in users:
            self.user_combo.addItem(u["name"], u["slug"])
        idx = self.user_combo.findData(select_slug or "")
        self.user_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.user_combo.blockSignals(False)
        self._load_selected_user_memory()

    def _load_selected_user_memory(self) -> None:
        slug = str(self.user_combo.currentData() or "").strip()
        self._selected_user_slug = slug
        has_user = bool(slug)
        self.delete_user_btn.setEnabled(has_user)
        self.memory_editor.setEnabled(has_user)
        self.save_memory_btn.setEnabled(has_user)
        if has_user:
            self.memory_editor.setPlainText(self._memory_store.read_memory(slug))
        else:
            self.memory_editor.setPlainText("")
        self._update_memory_path_hint()

    def _update_memory_path_hint(self) -> None:
        slug = str(self.user_combo.currentData() or "").strip()
        if slug:
            p = sanitize_path(self._memory_store.memory_path(slug) or "")
            self.memory_path_lbl.setText(self._t("File: {0}").format(p))
        else:
            base = sanitize_path(self._memory_store.base_dir)
            self.memory_path_lbl.setText(
                self._t("Storage folder: {0}").format(base)
            )

    def _on_user_selected(self, _index: int) -> None:
        prev_slug = self._selected_user_slug
        if prev_slug:
            self._memory_store.write_memory(self.memory_editor.toPlainText(), prev_slug)
        self._load_selected_user_memory()

    def _on_add_user(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            self._t("Add User"),
            self._t("User profile name:"),
        )
        if not ok:
            return
        clean = str(name or "").strip()
        if not clean:
            return
        created = self._memory_store.add_user(clean)
        self._memory_store.set_active_user(created["slug"])
        self._reload_users_ui(select_slug=created["slug"])

    def _on_delete_user(self) -> None:
        slug = str(self.user_combo.currentData() or "").strip()
        if not slug:
            return
        label = self.user_combo.currentText()
        res = QMessageBox.question(
            self,
            self._t("Delete User"),
            self._t("Delete profile '{0}' and its memory.md file?").format(label),
        )
        if res != QMessageBox.StandardButton.Yes:
            return
        self._memory_store.delete_user(slug)
        self._selected_user_slug = ""
        remaining = self._memory_store.list_users()
        next_slug = remaining[0]["slug"] if remaining else ""
        if next_slug:
            self._memory_store.set_active_user(next_slug)
        self._reload_users_ui(select_slug=next_slug)

    def _on_save_memory(self) -> None:
        slug = str(self.user_combo.currentData() or "").strip()
        if not slug:
            return
        self._memory_store.write_memory(self.memory_editor.toPlainText(), slug)

    def _on_preset_changed(self, preset_name: str) -> None:
        if preset_name in ACP_PRESETS and preset_name != "Custom":
            _cmd, args = ACP_PRESETS[preset_name]
            self.acp_cmd_edit.setText("")
            self.acp_args_edit.setText(" ".join(args))
        self._refresh_cli_status()

    def _on_browse_cli_command(self) -> None:
        current = self.acp_cmd_edit.text().strip()
        start_dir = ""
        if current and os.path.exists(current):
            start_dir = os.path.dirname(current) if os.path.isfile(current) else current
        if os.name == "nt":
            file_filter = self._t("Executables (*.exe *.cmd *.bat);;All Files (*)")
        else:
            file_filter = self._t("All Files (*)")
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._t("Select CLI Executable"),
            start_dir,
            file_filter,
        )
        if path:
            self.acp_cmd_edit.setText(path)
            self._refresh_cli_status()

    def _refresh_cli_status(self, *_args) -> None:
        if not hasattr(self, "cli_status_value"):
            return
        preset = self.acp_preset_combo.currentText()
        custom_cmd = self.acp_cmd_edit.text().strip()
        status = resolve_cli_status(preset, custom_cmd)
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        u = card_colors(dark)["ui"]
        if status.get("found"):
            found_path = sanitize_path(status.get("path") or status.get("command") or "")
            self.cli_status_value.setText(
                self._t("● Found: {0}").format(found_path)
            )
            self.cli_status_value.setStyleSheet(
                f"color: {u['ok']}; font-size: 11px; font-weight: 600; "
                "background: transparent; border: none;"
            )
        else:
            target = status.get("command") or preset
            self.cli_status_value.setText(
                self._t(
                    "✖ Not found ({0}). Install it, click Browse, or switch to another CLI / Direct API Key."
                ).format(target)
            )
            self.cli_status_value.setStyleSheet(
                f"color: {u['danger']}; font-size: 11px; font-weight: 600; "
                "background: transparent; border: none;"
            )

    def _on_provider_changed(self, provider: str) -> None:
        prev = self._last_provider
        if prev and prev != provider:
            prev_typed = self.api_key_edit.text().strip()
            if prev_typed:
                self._typed_keys[prev] = prev_typed
        self._last_provider = provider

        key = self._typed_keys.get(provider) or get_api_key(provider)
        self.api_key_edit.setText(key)

        cached_models, cached_cur = load_cached_models(
            model_cache_key(
                AigisConfig(
                    backend="byok",
                    byok_provider=provider,
                    byok_base_url=self.base_url_edit.text().strip(),
                )
            )
        )
        self.model_combo.clear()
        for m in cached_models:
            self.model_combo.addItem(m["id"])
        if cached_cur:
            self.model_combo.setCurrentText(cached_cur)

    def _on_save_api_key(self) -> None:
        provider = self.provider_combo.currentText()
        key = self.api_key_edit.text().strip()
        self._typed_keys[provider] = key
        if not set_api_key(provider, key):
            QMessageBox.warning(
                self,
                self._t("Auth Manager"),
                self._t("Could not store API key on this computer."),
            )
        else:
            QMessageBox.information(
                self,
                self._t("Auth Manager"),
                self._t("API key saved securely for {0}.").format(provider),
            )

    def _on_refresh_models(self) -> None:
        provider = self.provider_combo.currentText()
        base_url = self.base_url_edit.text().strip()
        key = self.api_key_edit.text().strip() or get_api_key(provider)
        try:
            adapter = create_adapter(provider, api_key=key, base_url=base_url)
            models = adapter.list_models()
        except Exception as exc:
            QMessageBox.warning(
                self,
                self._t("Refresh Models"),
                self._t("Failed to fetch models: {0}").format(exc),
            )
            return

        current = self.model_combo.currentText().strip()
        self.model_combo.clear()
        clean_ids: list[str] = []
        seen: set[str] = set()
        for m in models or []:
            mid = str(m or "").strip()
            if mid and mid not in seen:
                seen.add(mid)
                clean_ids.append(mid)
                self.model_combo.addItem(mid)

        if current:
            self.model_combo.setCurrentText(current)
            active = current
        elif clean_ids:
            self.model_combo.setCurrentIndex(0)
            active = clean_ids[0]
        else:
            active = ""

        if clean_ids:
            model_dicts = [{"id": mid, "name": mid} for mid in clean_ids]
            ck = model_cache_key(
                AigisConfig(
                    backend="byok",
                    byok_provider=provider,
                    byok_base_url=base_url,
                )
            )
            save_cached_models(model_dicts, active, ck)

    def _on_accept(self) -> None:
        provider = self.provider_combo.currentText()
        base_url = self.base_url_edit.text().strip()
        typed_key = self.api_key_edit.text().strip()
        if typed_key:
            self._typed_keys[provider] = typed_key
        for prov, kval in self._typed_keys.items():
            if kval:
                set_api_key(prov, kval)

        chosen_model = self.model_combo.currentText().strip()
        if self.model_combo.count() > 0:
            combo_models = []
            seen: set[str] = set()
            for i in range(self.model_combo.count()):
                mid = self.model_combo.itemText(i).strip()
                if mid and mid not in seen:
                    seen.add(mid)
                    combo_models.append({"id": mid, "name": mid})
            if chosen_model and chosen_model not in seen:
                combo_models.insert(0, {"id": chosen_model, "name": chosen_model})
            if combo_models:
                ck = model_cache_key(
                    AigisConfig(
                        backend="byok",
                        byok_provider=provider,
                        byok_base_url=base_url,
                    )
                )
                save_cached_models(combo_models, chosen_model or combo_models[0]["id"], ck)

        cfg = AigisConfig(
            backend="byok" if self.radio_byok.isChecked() else "acp",
            acp_preset=self.acp_preset_combo.currentText(),
            acp_command=self.acp_cmd_edit.text().strip(),
            acp_args=self.acp_args_edit.text().strip(),
            byok_provider=provider,
            byok_base_url=base_url,
            byok_model=chosen_model,
            temperature=float(self.temp_spin.value()),
            max_steps=int(self.max_steps_spin.value()),
            confirm_destructive=self._config.confirm_destructive,
            permission_mode=self._config.permission_mode,
            ui_language=str(self.lang_combo.currentData() or "en"),
            ui_theme=str(self.theme_combo.currentData() or "auto"),
            response_style=str(self.style_combo.currentData() or "normal"),
            welcome_animation=str(self.anim_combo.currentData() or "subtle"),
            custom_skill_dirs=self._current_custom_skill_dirs(),
            always_on_skills=sorted(self._always_on_set),
        )
        save_config(cfg)
        set_notifications_enabled(self.notify_complete_check.isChecked())
        self._memory_store.set_auto_learn_enabled(self.auto_learn_check.isChecked())
        selected_slug = str(self.user_combo.currentData() or "").strip()
        self._memory_store.set_active_user(selected_slug)
        if selected_slug:
            self._memory_store.write_memory(
                self.memory_editor.toPlainText(), selected_slug
            )
        self.accept()
