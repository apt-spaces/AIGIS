"""Settings dialog with 4 tabs (General, CLI, API-Key, Help), ? hint popovers, and live i18n."""

from typing import Optional

from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..i18n.translator import SUPPORTED_LANGUAGES, JsonTranslator, resolve_language
from ..llm.factory import create_adapter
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
from .theme import card_colors, is_dark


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
    """4-tab configuration dialog for AIGIS: General, CLI, API-Key, Help."""

    def __init__(
        self,
        mcp_url: str = "",
        conn_file_path: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("AigisSettingsDialog")
        self.resize(580, 480)
        self._mcp_url = mcp_url
        self._conn_file_path = conn_file_path
        self._config = load_config()
        self._last_provider = self._config.byok_provider
        self._typed_keys: dict[str, str] = {}
        self._active_popup: Optional[_HintPopup] = None
        self._live_translator: Optional[JsonTranslator] = None

        self.help_buttons: list[QPushButton] = []
        self._help_Specs: dict[str, tuple[str, str, str, str]] = {}

        root = QVBoxLayout(self)
        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs, 1)

        self._build_general_tab()
        self._build_cli_tab()
        self._build_api_key_tab()
        self._build_help_tab()

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        self.button_box.accepted.connect(self._on_accept)
        self.button_box.rejected.connect(self.reject)
        root.addWidget(self.button_box)

        self._load_into_ui()
        self._sync_live_translator()
        self.retranslate_ui()
        self.apply_theme()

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

        layout.addLayout(form)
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
        self.acp_cmd_edit = QLineEdit(tab)
        form.addRow(
            self.cli_cmd_lbl,
            self._wrap_with_help(self.acp_cmd_edit, "cli_command", tab),
        )

        self.cli_args_lbl = QLabel("", tab)
        self.acp_args_edit = QLineEdit(tab)
        form.addRow(
            self.cli_args_lbl,
            self._wrap_with_help(self.acp_args_edit, "cli_args", tab),
        )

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

    def _build_help_tab(self) -> None:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 8, 8, 8)
        self.help_browser = QTextBrowser(tab)
        self.help_browser.setObjectName("AigisHelpBrowser")
        self.help_browser.setOpenExternalLinks(True)
        layout.addWidget(self.help_browser, 1)
        self.tabs.addTab(tab, "Help")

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
                t("None — works immediately across 13 built-in languages."),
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
        body = (
            f"<b>{t('Function:')}</b> {fn_txt}<br><br>"
            f"<b>{t('Requirement:')}</b> {req_txt}<br><br>"
            f"<b>{t('Example:')}</b> {ex_txt}"
        )
        popup = _HintPopup(title, body, dark=is_dark(self), parent=self)
        global_pos = anchor_btn.mapToGlobal(QPoint(anchor_btn.width() - popup.sizeHint().width(), anchor_btn.height() + 4))
        popup.move(global_pos)
        popup.show()
        self._active_popup = popup

    def _build_help_html(self) -> str:
        t = self._t
        u = card_colors(is_dark(self))["ui"]
        code_bg = card_colors(is_dark(self))["assistant"].get("code_bg", u["surface"])
        return f"""
        <html><head><style>
        body {{ font-family: sans-serif; font-size: 12px; color: {u['text']}; line-height: 1.5; }}
        h3 {{ color: {u['accent']}; margin-top: 12px; margin-bottom: 4px; font-size: 13px; }}
        code {{ background: {code_bg}; padding: 1px 5px; border-radius: 4px; font-family: Consolas, monospace; font-size: 11px; }}
        ul, ol {{ margin-top: 4px; margin-bottom: 8px; padding-left: 20px; }}
        li {{ margin-bottom: 4px; }}
        </style></head><body>
        <h3>1. {t("Choose how AIGIS connects")}</h3>
        <ul>
          <li><b>{t("CLI")}:</b> {t("Uses an AI CLI already signed in on your computer (Antigravity, Claude Code, Codex, or GitHub Copilot). No API key needed.")}</li>
          <li><b>{t("API-Key")}:</b> {t("Connects directly with your Gemini, OpenAI, or Anthropic API key, or runs 100% offline with Ollama / LM Studio.")}</li>
        </ul>
        <h3>2. {t("Prepare and verify a Local Agent CLI")}</h3>
        <ol>
          <li>{t("Open your system terminal and check that the CLI is installed and signed in:")}</li>
          <li><code>agy --version</code> &amp; <code>agy usage</code> ({t("Antigravity")})</li>
          <li><code>node -v</code> &amp; <code>npx -v</code> ({t("Required for Claude Code and Codex")})</li>
          <li><code>claude --version</code> / <code>codex --version</code> / <code>copilot --version</code></li>
          <li>{t("Select the matching preset in the CLI tab and click OK. Leave Command blank so AIGIS auto-detects it.")}</li>
        </ol>
        <h3>3. {t("Set up an API Key (Gemini, OpenAI, Anthropic)")}</h3>
        <ol>
          <li>{t("In General, select Direct API Key / Local AI.")}</li>
          <li>{t("Open the API-Key tab, pick a Provider, and paste your API key.")}</li>
          <li>{t("Click Refresh models to load available models into both Settings and the main chat dropdown.")}</li>
          <li>{t("Click OK — any typed API key is saved automatically.")}</li>
        </ol>
        <h3>4. {t("Run 100% offline with Ollama")}</h3>
        <ol>
          <li>{t("Start Ollama on your computer and pull a tool-capable model (for example `ollama pull qwen2.5` or `llama3.2`).")}</li>
          <li>{t("In API-Key, set Provider to `openai_compatible` and Base URL to `http://localhost:11434/v1`.")}</li>
          <li>{t("Leave API Key blank, click Refresh models, choose your local model, and click OK.")}</li>
        </ol>
        <h3>5. {t("Chat tips: attachments, permissions, and Undo")}</h3>
        <ul>
          <li>{t("Paste screenshots directly with Ctrl+V, or click the paperclip icon to stage geospatial files and images before sending.")}</li>
          <li>{t("Use the permission pill beside the model picker (Request Review, Default, Auto, Turbo) to control tool approvals per conversation.")}</li>
          <li>{t("Click Undo in the top bar at any time to roll back reversible layer changes from the latest task.")}</li>
        </ul>
        </body></html>
        """

    def retranslate_ui(self) -> None:
        """Apply translations to all tabs, labels, tooltips, and the Help guide."""
        t = self._t
        self.setWindowTitle(t("AIGIS Settings"))
        self.tabs.setTabText(0, t("General"))
        self.tabs.setTabText(1, t("CLI"))
        self.tabs.setTabText(2, t("API-Key"))
        self.tabs.setTabText(3, t("Help"))

        self.general_intro_lbl.setText(
            t("Choose how AIGIS connects to an AI model, plus your preferred language and theme.")
        )
        self.radio_acp.setText(
            t("Local Agent CLI (Antigravity, Claude Code, Codex, Copilot — no API key needed)")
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

        self.cli_intro_lbl.setText(
            t("Use an AI CLI already signed in on your PC. Select a preset and leave Command blank for auto-detection.")
        )
        self.cli_preset_lbl.setText(t("CLI Preset:"))
        self.cli_cmd_lbl.setText(t("Command:"))
        self.acp_cmd_edit.setPlaceholderText(
            t("Leave blank for auto-detected preset command")
        )
        self.cli_args_lbl.setText(t("Arguments:"))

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

        for btn in self.help_buttons:
            btn.setToolTip(t("Show help for this option"))

        self.help_browser.setHtml(self._build_help_html())

    def apply_theme(self) -> None:
        """Apply consistent Light/Dark styling across tabs, inputs, and ? buttons."""
        theme_override = str(self.theme_combo.currentData() or "auto")
        dark = is_dark(self, theme_override=theme_override)
        u = card_colors(dark)["ui"]
        self.setStyleSheet(
            f"""
            QDialog#AigisSettingsDialog {{
                background-color: {u['surface']};
                color: {u['text']};
            }}
            QTabWidget::pane {{
                background-color: {u['panel']};
                border: 1px solid {u['border']};
                border-radius: 8px;
                padding: 8px;
            }}
            QTabBar::tab {{
                background-color: {u['surface']};
                color: {u['muted']};
                border: 1px solid {u['border']};
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                padding: 7px 18px;
                min-width: 64px;
                margin-right: 4px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QTabBar::tab:selected {{
                background-color: {u['panel']};
                color: {u['accent']};
                border-top: 2px solid {u['accent']};
            }}
            QLabel, QRadioButton {{
                color: {u['text']};
                background: transparent;
            }}
            QLabel#AigisSettingsSubtitle {{
                color: {u['muted']};
                font-size: 11px;
                margin-bottom: 4px;
            }}
            QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QTextBrowser#AigisHelpBrowser {{
                background-color: {u['surface']};
                color: {u['text']};
                border: 1px solid {u['border']};
                border-radius: 6px;
                padding: 4px 8px;
            }}
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
                border-color: {u['accent']};
            }}
            QPushButton {{
                background-color: {u['surface']};
                color: {u['text']};
                border: 1px solid {u['border']};
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {u['ghost_hover']};
                border-color: {u['accent']};
            }}
            QPushButton#AigisHelpBtn {{
                background-color: {u['surface']};
                color: {u['muted']};
                border: 1px solid {u['border']};
                border-radius: 10px;
                padding: 0px;
                font-size: 11px;
                font-weight: 700;
                min-width: 20px;
                max-width: 20px;
                min-height: 20px;
                max-height: 20px;
            }}
            QPushButton#AigisHelpBtn:hover {{
                background-color: {u['accent_soft']};
                color: {u['accent']};
                border-color: {u['accent']};
            }}
            """
        )
        if hasattr(self, "help_browser"):
            self.help_browser.setHtml(self._build_help_html())

    def _on_language_changed(self) -> None:
        self._sync_live_translator()
        self.retranslate_ui()

    def _load_into_ui(self) -> None:
        c = self._config
        if c.backend == "byok":
            self.radio_byok.setChecked(True)
        else:
            self.radio_acp.setChecked(True)

        idx_lang = self.lang_combo.findData(c.ui_language)
        if idx_lang >= 0:
            self.lang_combo.setCurrentIndex(idx_lang)

        idx_theme = self.theme_combo.findData(c.ui_theme)
        if idx_theme >= 0:
            self.theme_combo.setCurrentIndex(idx_theme)

        idx_style = self.style_combo.findData(c.response_style)
        if idx_style >= 0:
            self.style_combo.setCurrentIndex(idx_style)

        norm_preset = normalize_acp_preset(c.acp_preset)
        self.acp_preset_combo.setCurrentText(norm_preset)
        self.acp_cmd_edit.setText(c.acp_command)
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

    def _on_preset_changed(self, preset_name: str) -> None:
        if preset_name in ACP_PRESETS and preset_name != "Custom":
            _cmd, args = ACP_PRESETS[preset_name]
            self.acp_cmd_edit.setText("")
            self.acp_args_edit.setText(" ".join(args))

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
        )
        save_config(cfg)
        self.accept()
