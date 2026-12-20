"""Modern dockable chat panel widget for AIGIS."""

import json
import logging
import math
import os
import re
import secrets
import tempfile
import time
import uuid
from typing import Callable, Optional

from qgis.PyQt.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPoint, QSize, QTimer, QUrl, Qt, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QImage, QPixmap, QTextCursor
from qgis.PyQt.QtWidgets import (
    QAction,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qgis.core import QgsProject
from qgis.gui import QgsDockWidget

from ..bridge.acp_client import READ_ONLY_AIGIS_TOOLS
from ..storage.context_limits import (
    context_usage_level,
    format_token_count,
    get_context_limit,
    resolve_service_name,
)
from ..storage.settings import (
    load_cached_models,
    load_config,
    load_effort_level,
    model_cache_key,
    save_cached_models,
    save_effort_level,
    set_permission_mode,
)
from ..tools.core_mutate import copy_and_load_file
from ..utils.sanitize import to_plain_text
from .bug_report import build_issue_url, collect_debug_info
from .icons import brand_pixmap, svg_icon
from .image_card import ImagePreviewCard
from .image_preview_dialog import ClickableLabel, ImagePreviewDialog
from .message_card import MessageCard
from .notification_toast import show_notification_toast
from .permission_card import PermissionCard
from .step_card import StepCard, TurnStepsGroup
from .theme import card_colors, dock_stylesheet, is_dark, menu_stylesheet

SUPPORTED_GEO_EXTENSIONS = frozenset(
    {".shp", ".gpkg", ".geojson", ".json", ".tif", ".tiff", ".csv", ".kml"}
)
SUPPORTED_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
)
SUPPORTED_DROP_EXTENSIONS = SUPPORTED_GEO_EXTENSIONS | SUPPORTED_IMAGE_EXTENSIONS

_EFFORT_RE = re.compile(
    r"^(.+?)\s*\((Low|Medium|High|Extra High|XHigh|Extra|Max|Minimal|None|Off)\)\s*$",
    re.IGNORECASE,
)

_EFFORT_ALIAS_GROUPS = (
    frozenset({"low"}),
    frozenset({"medium"}),
    frozenset({"high"}),
    frozenset({"xhigh", "extra_high", "extra-high", "extra high", "extra"}),
    frozenset({"max"}),
    frozenset({"minimal"}),
    frozenset({"none", "off"}),
)


def _effort_aliases(effort: str) -> set[str]:
    norm = (effort or "").strip().lower().replace("_", " ").replace("-", " ")
    norm = " ".join(norm.split())
    if not norm:
        return set()
    keys = {norm, norm.replace(" ", "_"), norm.replace(" ", "-")}
    for group in _EFFORT_ALIAS_GROUPS:
        if keys & group:
            return set(group) | keys
    return keys


def _match_effort_option_id(effort: str, options: list[dict]) -> str:
    target = _effort_aliases(effort)
    if not target or not options:
        return ""
    for opt in options:
        oid = str(opt.get("id") or "").strip()
        if oid and oid.lower() == (effort or "").strip().lower():
            return oid
    for opt in options:
        oid = str(opt.get("id") or "").strip()
        oname = str(opt.get("name") or "").strip()
        if oid and ((_effort_aliases(oid) | _effort_aliases(oname)) & target):
            return oid
    return ""
_CANCEL_NOTICE_RE = re.compile(
    r"^\s*(?:Info:\s*)?Operation cancelled(?: by user)?(?:[.!:]\s*)?",
    re.IGNORECASE,
)


_MENTION_TRIGGER_RE = re.compile(r"@([^\s@]*)$")
_MENTION_TOKEN_RE = re.compile(r'@"([^"]+)"|@([^\s@]+)')


def build_mention_candidates(
    layers,
    active_layer_id: Optional[str] = None,
    query: str = "",
) -> list[dict]:
    """Return sorted layer mention entries matching *query*, active layer first."""
    q = (query or "").strip().lower()
    active_id = str(active_layer_id or "").strip()
    out: list[dict] = []
    for item in layers or ():
        if isinstance(item, dict):
            lid = str(item.get("id") or "")
            name = str(item.get("name") or "")
            selected = int(item.get("selected") or 0)
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            lid = str(item[0] or "")
            name = str(item[1] or "")
            selected = int(item[2]) if len(item) >= 3 else 0
        else:
            lid = str(item.id() if hasattr(item, "id") else "")
            name = str(item.name() if hasattr(item, "name") else "")
            try:
                selected = int(item.selectedFeatureCount()) if hasattr(item, "selectedFeatureCount") else 0
            except Exception:
                selected = 0
        if not name:
            continue
        if q and q not in name.lower():
            continue
        out.append(
            {
                "id": lid,
                "name": name,
                "active": bool(active_id and lid == active_id),
                "selected": max(0, selected),
            }
        )
    out.sort(key=lambda e: (not e["active"], e["name"].lower()))
    return out


def split_system_cancel_chunk(chunk: str) -> tuple[Optional[str], str]:
    """Separate a leading cancellation notice from any glued assistant text."""
    if not chunk:
        return None, ""
    m = _CANCEL_NOTICE_RE.match(chunk)
    if not m:
        return None, chunk
    notice = m.group(0).strip().rstrip(".:")
    remainder = chunk[m.end() :]
    return notice, remainder


def group_models_by_effort(models: list[dict]) -> list[tuple[str, list[dict]]]:
    """Group flat model entries like 'Gemini 4 Neon (High)' into family -> effort items."""
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for item in models or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        mname = str(item.get("name") or mid).strip()
        if not mid:
            continue
        m = _EFFORT_RE.match(mname)
        if m:
            family = m.group(1).strip()
            effort = m.group(2).strip()
            if effort.lower() == "xhigh":
                effort = "Extra High"
        else:
            family = mname
            effort = ""
        if family not in groups:
            groups[family] = []
            order.append(family)
        groups[family].append({"id": mid, "name": mname, "effort": effort})
    return [(fam, groups[fam]) for fam in order]


def _save_clipboard_image(image: QImage) -> str:
    """Persist a pasted clipboard QImage into a session temp directory and return path."""
    staged_dir = os.path.join(tempfile.gettempdir(), "aigis_staged")
    os.makedirs(staged_dir, exist_ok=True)
    out_path = os.path.join(staged_dir, f"clipboard_{uuid.uuid4().hex[:8]}.png")
    image.save(out_path, "PNG")
    return out_path


def _encode_image_for_ai(path: str, max_side: int = 1600) -> Optional[dict]:
    """Load an image file, resize if huge, and return base64 PNG metadata."""
    img = QImage(path)
    if img.isNull():
        return None
    if max(img.width(), img.height()) > max_side:
        img = img.scaled(
            max_side,
            max_side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    buf = QByteArray()
    qbuf = QBuffer(buf)
    qbuf.open(QIODevice.OpenModeFlag.WriteOnly)
    ok = img.save(qbuf, "PNG")
    qbuf.close()
    if not ok:
        return None
    b64_str = bytes(buf.toBase64()).decode("ascii")
    return {"data": b64_str, "mimeType": "image/png", "path": path}


class ComposerInput(QPlainTextEdit):
    """Multi-line composer input supporting Ctrl+V clipboard images and file drops."""

    imagePasted = pyqtSignal(str)
    filesPasted = pyqtSignal(list)

    def canInsertFromMimeData(self, source) -> bool:
        if source is not None and (source.hasImage() or source.hasUrls()):
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        if source is None:
            return
        if source.hasImage():
            raw_img = source.imageData()
            qimg = None
            if isinstance(raw_img, QImage):
                qimg = raw_img
            elif isinstance(raw_img, QPixmap):
                qimg = raw_img.toImage()
            if qimg is not None and not qimg.isNull():
                path = _save_clipboard_image(qimg)
                self.imagePasted.emit(path)
                return

        if source.hasUrls():
            paths: list[str] = []
            for url in source.urls():
                if url.isLocalFile():
                    p = url.toLocalFile()
                    ext = os.path.splitext(p)[1].lower()
                    if ext in SUPPORTED_DROP_EXTENSIONS and os.path.isfile(p):
                        paths.append(p)
            if paths:
                self.filesPasted.emit(paths)
                return

        super().insertFromMimeData(source)


class AigisDock(QgsDockWidget):
    """Dockable panel housing the modern AIGIS chat feed, collapsible step groups, and composer."""

    settingsRequested = pyqtSignal()
    settingsTabRequested = pyqtSignal(int)
    historyRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisDock")
        self.setWindowTitle(self.tr("AIGIS"))
        self.setAcceptDrops(True)
        self.setMinimumWidth(280)

        self._backend = None
        self._executor = None
        self._mcp = None
        self._journal = None
        self._registry = None
        self._processing = None
        self._history = None
        self._history_session_id: Optional[str] = None
        self._cwd_provider: Callable[[], str] = os.getcwd
        self._connected_info = ""
        self._token_usage = (0, 0)
        self._context_tokens = 0
        self._context_estimated = load_config().backend != "byok"
        self._turn_count = 0
        self._tool_count = 0
        self._activity_base = ""
        self._activity_started_at = 0.0
        self._auto_started = False
        self._user_scrolled_up = False
        self._has_unread_below = False
        self._last_scroll_max = 0
        self._quoted_text = ""
        self._models_list: list[dict] = []
        self._current_model_id = ""
        self._effort_options: list[dict] = []
        self._current_effort_id = ""
        self._permission_mode = load_config().permission_mode
        self._staged_attachments: list[dict] = []
        self._current_assistant_card: Optional[MessageCard] = None
        self._current_steps_group: Optional[TurnStepsGroup] = None
        self._welcome_widget: Optional[QFrame] = None
        self._welcome_title: Optional[QLabel] = None
        self._welcome_sub: Optional[QLabel] = None
        self._welcome_greeting_idx = 0
        self._welcome_chips: list[tuple[QPushButton, int]] = []
        self._last_error_text = ""
        self._active_layer_provider: Callable[[], object] = lambda: None
        self._borrower = None
        self._context_provider: Optional[Callable[[], str]] = None
        self._steps_by_id: dict[str, StepCard] = {}
        self._acp_steps: dict[str, StepCard] = {}
        self._acp_titles_by_id: dict[str, str] = {}
        self._ignored_acp_call_ids: set[str] = set()

        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(350)
        self._activity_timer.timeout.connect(self._tick_activity)

        container = QWidget(self)
        container.setObjectName("AigisDockContainer")
        self._container = container
        root = QVBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Single-row modern header
        self.header_frame = QFrame(container)
        self.header_frame.setObjectName("AigisHeader")
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(10, 6, 8, 6)
        header_layout.setSpacing(4)

        self.brand_icon = QLabel(self.header_frame)
        self.brand_icon.setFixedSize(18, 18)
        header_layout.addWidget(self.brand_icon)

        self.brand_label = QLabel("AIGIS", self.header_frame)
        self.brand_label.setObjectName("AigisBrandLabel")
        header_layout.addWidget(self.brand_label)

        self.status_label = QLabel(self.tr("● Ready"), self.header_frame)
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        header_layout.addWidget(self.status_label, 1)

        self.undo_button = QPushButton("", self.header_frame)
        self.undo_button.setProperty("ghost", True)
        self.undo_button.setIconSize(QSize(15, 15))
        self.undo_button.setEnabled(False)
        self.undo_button.setToolTip(self.tr("Undo all actions in the latest task"))
        self.undo_button.clicked.connect(self._on_undo_clicked)
        header_layout.addWidget(self.undo_button)

        self.new_chat_button = QPushButton("", self.header_frame)
        self.new_chat_button.setProperty("ghost", True)
        self.new_chat_button.setIconSize(QSize(15, 15))
        self.new_chat_button.setToolTip(self.tr("New Chat"))
        self.new_chat_button.clicked.connect(self._on_new_chat)
        header_layout.addWidget(self.new_chat_button)

        self.history_button = QPushButton("", self.header_frame)
        self.history_button.setProperty("ghost", True)
        self.history_button.setIconSize(QSize(15, 15))
        self.history_button.setToolTip(self.tr("History"))
        self.history_button.clicked.connect(self.historyRequested.emit)
        header_layout.addWidget(self.history_button)

        self.reconnect_button = QPushButton("", self.header_frame)
        self.reconnect_button.setProperty("ghost", True)
        self.reconnect_button.setIconSize(QSize(15, 15))
        self.reconnect_button.setToolTip(self.tr("Reconnect"))
        self.reconnect_button.clicked.connect(self._on_reconnect)
        header_layout.addWidget(self.reconnect_button)

        self.bug_button = QPushButton("", self.header_frame)
        self.bug_button.setProperty("ghost", True)
        self.bug_button.setIconSize(QSize(15, 15))
        self.bug_button.setToolTip(self.tr("Report a bug"))
        self.bug_button.clicked.connect(self._on_bug_clicked)
        header_layout.addWidget(self.bug_button)

        self.settings_button = QPushButton("", self.header_frame)
        self.settings_button.setProperty("ghost", True)
        self.settings_button.setIconSize(QSize(15, 15))
        self.settings_button.setToolTip(self.tr("Settings"))
        self.settings_button.clicked.connect(self.settingsRequested.emit)
        header_layout.addWidget(self.settings_button)

        root.addWidget(self.header_frame)

        # Body wrapper
        body = QWidget(container)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(10, 8, 10, 10)
        body_layout.setSpacing(6)

        # Scrollable chat feed
        self.scroll_area = QScrollArea(body)
        self.scroll_area.setObjectName("AigisFeedScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.feed_container = QWidget(self.scroll_area)
        self.feed_container.setObjectName("AigisFeedContainer")
        self.feed_container.setMinimumWidth(0)
        self.feed_layout = QVBoxLayout(self.feed_container)
        self.feed_layout.setContentsMargins(2, 2, 4, 2)
        self.feed_layout.setSpacing(6)
        self.feed_layout.addStretch(1)

        self.scroll_area.setWidget(self.feed_container)
        vbar = self.scroll_area.verticalScrollBar()
        if vbar is not None:
            vbar.valueChanged.connect(self._on_scroll_changed)
            vbar.rangeChanged.connect(self._on_scroll_range_changed)
        body_layout.addWidget(self.scroll_area, 1)

        # Floating Jump-to-Latest overlay pill inside scroll_area
        self.jump_bottom_button = QPushButton(self.tr("Latest"), self.scroll_area)
        self.jump_bottom_button.setObjectName("AigisJumpBtn")
        self.jump_bottom_button.setIconSize(QSize(13, 13))
        self.jump_bottom_button.setProperty("unread", "false")
        self.jump_bottom_button.setToolTip(self.tr("Scroll to latest message"))
        self.jump_bottom_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump_bottom_button.setVisible(False)
        self.jump_bottom_button.clicked.connect(self._jump_to_latest)
        self.scroll_area.installEventFilter(self)

        # Compact floating status pill
        self.activity_bar = QFrame(body)
        self.activity_bar.setObjectName("AigisActivityBar")
        act_layout = QHBoxLayout(self.activity_bar)
        act_layout.setContentsMargins(0, 0, 0, 0)
        act_layout.setSpacing(0)
        self.activity_pill = QFrame(self.activity_bar)
        self.activity_pill.setObjectName("AigisActivityPill")
        pill_layout = QHBoxLayout(self.activity_pill)
        pill_layout.setContentsMargins(10, 3, 10, 3)
        pill_layout.setSpacing(6)
        self.activity_label = QLabel("", self.activity_pill)
        self.activity_label.setMinimumWidth(0)
        pill_layout.addWidget(self.activity_label)
        act_layout.addWidget(self.activity_pill)
        act_layout.addStretch(1)
        self.activity_bar.setVisible(False)
        body_layout.addWidget(self.activity_bar)

        # Unified rounded composer card
        self.composer_frame = QFrame(body)
        self.composer_frame.setObjectName("AigisComposer")
        self.composer_frame.setProperty("focused", "false")
        comp_layout = QVBoxLayout(self.composer_frame)
        comp_layout.setContentsMargins(10, 8, 8, 8)
        comp_layout.setSpacing(6)

        # Dismissible quote banner
        self.quote_frame = QFrame(self.composer_frame)
        self.quote_frame.setObjectName("AigisQuoteBanner")
        q_lay = QHBoxLayout(self.quote_frame)
        q_lay.setContentsMargins(8, 4, 4, 4)
        q_lay.setSpacing(6)
        self.quote_label = QLabel("", self.quote_frame)
        self.quote_label.setWordWrap(False)
        self.quote_label.setMinimumWidth(0)
        self.quote_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        q_lay.addWidget(self.quote_label, 1)
        self.quote_close_btn = QPushButton("", self.quote_frame)
        self.quote_close_btn.setProperty("ghost", True)
        self.quote_close_btn.setFixedSize(20, 20)
        self.quote_close_btn.setIconSize(QSize(12, 12))
        self.quote_close_btn.setToolTip(self.tr("Clear quote"))
        self.quote_close_btn.clicked.connect(self._clear_quote)
        q_lay.addWidget(self.quote_close_btn)
        self.quote_frame.setVisible(False)
        comp_layout.addWidget(self.quote_frame)

        # Staged attachments strip (images & geospatial files)
        self.attachment_strip = QWidget(self.composer_frame)
        self.attachment_strip.setObjectName("AigisAttachmentStrip")
        self.attachment_layout = QHBoxLayout(self.attachment_strip)
        self.attachment_layout.setContentsMargins(0, 0, 0, 2)
        self.attachment_layout.setSpacing(6)
        self.attachment_layout.addStretch(1)
        self.attachment_strip.setVisible(False)
        comp_layout.addWidget(self.attachment_strip)

        self.input = ComposerInput(self.composer_frame)
        self.input.setObjectName("AigisInput")
        self.input.setPlaceholderText(
            self.tr("Ask AIGIS anything about your map...")
        )
        self.input.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.input.setFixedHeight(34)
        self.input.textChanged.connect(self._on_input_changed)
        self.input.imagePasted.connect(self.stage_attachment)
        self.input.filesPasted.connect(self._on_files_pasted)
        self.input.installEventFilter(self)
        comp_layout.addWidget(self.input)

        comp_footer = QHBoxLayout()
        comp_footer.setSpacing(5)

        self.attach_button = QPushButton("", self.composer_frame)
        self.attach_button.setProperty("ghost", True)
        self.attach_button.setFixedSize(28, 28)
        self.attach_button.setIconSize(QSize(15, 15))
        self.attach_button.setToolTip(
            self.tr("Attach image or geospatial file")
        )
        self.attach_button.clicked.connect(self._on_attach_clicked)
        comp_footer.addWidget(self.attach_button)

        self.model_button = QPushButton(self.tr("Default model ▾"), self.composer_frame)
        self.model_button.setObjectName("AigisModelBtn")
        self.model_button.setMaximumWidth(200)
        self.model_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.model_button.setToolTip(self.tr("Select AI model & effort"))
        self.model_button.clicked.connect(self._on_model_button_clicked)
        comp_footer.addWidget(self.model_button)

        self.permission_button = QPushButton(self.composer_frame)
        self.permission_button.setObjectName("AigisPermBtn")
        self.permission_button.setIconSize(QSize(13, 13))
        self.permission_button.setMaximumWidth(110)
        self.permission_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.permission_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.permission_button.clicked.connect(self._on_permission_button_clicked)
        comp_footer.addWidget(self.permission_button)

        comp_footer.addStretch(1)

        # Hidden combo retained for compatibility with scripts/tests
        self.model_combo = QComboBox(self.composer_frame)
        self.model_combo.setVisible(False)
        self.model_combo.addItem(self.tr("Default model"), "")
        self.model_combo.activated.connect(self._on_model_selected)

        self.stop_button = QPushButton("", self.composer_frame)
        self.stop_button.setObjectName("AigisStopBtn")
        self.stop_button.setFixedSize(32, 32)
        self.stop_button.setIconSize(QSize(14, 14))
        self.stop_button.setToolTip(self.tr("Stop current AI response (Esc)"))
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setEnabled(False)
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self._on_stop_clicked)
        comp_footer.addWidget(self.stop_button)

        self.send_button = QPushButton("", self.composer_frame)
        self.send_button.setObjectName("AigisSendBtn")
        self.send_button.setFixedSize(32, 32)
        self.send_button.setIconSize(QSize(16, 16))
        self.send_button.setProperty("hasText", "false")
        self.send_button.setToolTip(self.tr("Send message (Enter)"))
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setEnabled(True)
        self.send_button.clicked.connect(self._on_send_clicked)
        comp_footer.addWidget(self.send_button)

        comp_layout.addLayout(comp_footer)
        body_layout.addWidget(self.composer_frame)

        # Compact bottom context window indicator + Compact action
        self.context_bar = QWidget(body)
        self.context_bar.setObjectName("AigisContextBar")
        ctx_layout = QHBoxLayout(self.context_bar)
        ctx_layout.setContentsMargins(4, 0, 4, 0)
        ctx_layout.setSpacing(6)
        self.usage_label = QLabel("", self.context_bar)
        self.usage_label.setObjectName("AigisUsageLabel")
        ctx_layout.addWidget(self.usage_label)
        ctx_layout.addStretch(1)
        self.compact_button = QPushButton(self.tr("Compact"), self.context_bar)
        self.compact_button.setObjectName("AigisCompactBtn")
        self.compact_button.setProperty("ghost", True)
        self.compact_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compact_button.setToolTip(
            self.tr("Summarize older turns to free up context space")
        )
        self.compact_button.setEnabled(False)
        self.compact_button.clicked.connect(self._on_compact_clicked)
        ctx_layout.addWidget(self.compact_button)
        body_layout.addWidget(self.context_bar)

        root.addWidget(body, 1)

        self.mention_popup = QListWidget(container)
        self.mention_popup.setObjectName("AigisMentionPopup")
        self.mention_popup.setVisible(False)
        self.mention_popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mention_popup.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.mention_popup.itemClicked.connect(self._on_mention_item_clicked)

        self._main_placeholder = QWidget(self)
        self._main_placeholder.setObjectName("AigisMainPlaceholder")
        ph_lay = QVBoxLayout(self._main_placeholder)
        ph_lay.setContentsMargins(16, 24, 16, 24)
        ph_lay.setSpacing(10)
        ph_lay.addStretch(1)
        self._placeholder_label = QLabel(
            self.tr("AIGIS chat is open in a Print Layout window."),
            self._main_placeholder,
        )
        self._placeholder_label.setWordWrap(True)
        self._placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ph_lay.addWidget(self._placeholder_label)
        self._placeholder_btn = QPushButton(
            self.tr("Bring chat back here"),
            self._main_placeholder,
        )
        self._placeholder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._placeholder_btn.clicked.connect(self.reclaim_container)
        ph_lay.addWidget(self._placeholder_btn, 0, Qt.AlignmentFlag.AlignCenter)
        ph_lay.addStretch(1)
        self._main_placeholder.setVisible(False)

        self.setWidget(container)
        self._load_initial_cached_models()
        self._add_welcome_message()
        self._sync_permission_button()
        self.apply_theme()

    def set_active_layer_provider(self, provider: Callable[[], object]) -> None:
        """Register callback returning the active QGIS map layer (or None)."""
        self._active_layer_provider = provider or (lambda: None)

    def current_layout_context(self) -> str:
        """Return active Print Layout / Atlas context when docked in a designer."""
        if self._context_provider is None:
            return ""
        try:
            return str(self._context_provider() or "").strip()
        except Exception:
            return ""

    def borrow_container_to(
        self, host, context_provider: Optional[Callable[[], str]] = None
    ) -> None:
        """Move the live chat container into a Print Layout Designer dock host."""
        if self._borrower is host:
            self._context_provider = context_provider
            return
        if self._borrower is not None and self._borrower is not host:
            self._borrower.show_placeholder()
        self.setWidget(self._main_placeholder)
        self._main_placeholder.show()
        self._apply_placeholder_theme()
        host.setWidget(self._container)
        self._container.show()
        self._borrower = host
        self._context_provider = context_provider

    def reclaim_container(self) -> None:
        """Restore the live chat container back into the main QGIS dock."""
        borrower = self._borrower
        self._borrower = None
        self._context_provider = None
        self._main_placeholder.hide()
        self.setWidget(self._container)
        self._container.show()
        if borrower is not None:
            borrower.show_placeholder()
        self.apply_theme()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._auto_started:
            self._auto_started = True
            QTimer.singleShot(150, self._ensure_backend_started)
        self._reposition_jump_button()
        self._sync_input_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_jump_button()
        self._sync_input_height()
        if self.mention_popup.isVisible():
            self._position_mention_popup()

    def _sync_send_button_state(self) -> None:
        has_payload = bool(self.input.toPlainText().strip()) or bool(
            self._staged_attachments
        )
        has_text = "true" if has_payload else "false"
        if self.send_button.property("hasText") != has_text:
            self.send_button.setProperty("hasText", has_text)
            st = self.send_button.style()
            if st is not None:
                st.unpolish(self.send_button)
                st.polish(self.send_button)

    def _on_input_changed(self) -> None:
        self._sync_input_height()
        self._sync_send_button_state()
        self._update_mention_popup()

    def _sync_input_height(self) -> None:
        doc = self.input.document()
        layout = doc.documentLayout()
        vp_w = self.input.viewport().width() if self.input.viewport() is not None else 0
        avail_w = max(80, (vp_w or self.input.width() or 220) - int(doc.documentMargin() * 2) - 8)
        fm = self.input.fontMetrics()

        visual_lines = 0
        block = doc.begin()
        while block.isValid():
            if layout is not None and vp_w > 20:
                layout.ensureBlockLayout(block)
            blk_layout = block.layout()
            blk_lines = blk_layout.lineCount() if blk_layout is not None else 1
            if blk_lines <= 1 and block.text():
                text_w = fm.horizontalAdvance(block.text())
                if text_w > avail_w:
                    blk_lines = max(blk_lines, int(math.ceil(text_w / float(avail_w))))
            visual_lines += max(1, blk_lines)
            block = block.next()

        if not self.input.toPlainText() and self.input.placeholderText():
            ph_w = fm.horizontalAdvance(self.input.placeholderText())
            if ph_w > avail_w:
                ph_lines = min(2, max(1, int(math.ceil(ph_w / float(avail_w)))))
                visual_lines = max(visual_lines, ph_lines)

        visual_lines = max(1, visual_lines)
        if visual_lines <= 1:
            target = 34
        else:
            line_h = max(16, fm.lineSpacing())
            pad = int(doc.documentMargin() * 2) + 8
            target = max(34, min(130, visual_lines * line_h + pad))
        if self.input.height() != target:
            self.input.setFixedHeight(target)

    def _load_initial_cached_models(self) -> None:
        models, cur = load_cached_models(model_cache_key())
        if models:
            self._on_models_updated(models, cur, persist=False)
        else:
            self._on_models_updated([], "", persist=False)

    def retranslate_ui(self) -> None:
        """Refresh translated UI strings in the dock after language change."""
        self.setWindowTitle(self.tr("AIGIS"))
        self.undo_button.setToolTip(self.tr("Undo all actions in the latest task"))
        self.new_chat_button.setToolTip(self.tr("New Chat"))
        self.history_button.setToolTip(self.tr("History"))
        self.reconnect_button.setToolTip(self.tr("Reconnect"))
        self.bug_button.setToolTip(self.tr("Report a bug"))
        self.settings_button.setToolTip(self.tr("Settings"))
        self._placeholder_label.setText(
            self.tr("AIGIS chat is open in a Print Layout window.")
        )
        self._placeholder_btn.setText(self.tr("Bring chat back here"))
        self.quote_close_btn.setToolTip(self.tr("Clear quote"))
        self.input.setPlaceholderText(self.tr("Ask AIGIS anything about your map..."))
        self._sync_input_height()
        self.attach_button.setToolTip(self.tr("Attach image or geospatial file"))
        self.model_button.setToolTip(self.tr("Select AI model & effort"))
        self.stop_button.setToolTip(self.tr("Stop current AI response (Esc)"))
        self.send_button.setToolTip(self.tr("Send message (Enter)"))
        self.jump_bottom_button.setToolTip(self.tr("Scroll to latest message"))
        if not self._models_list:
            self.model_button.setText(self.tr("Default model ▾"))
        self.compact_button.setText(self.tr("Compact"))
        self.compact_button.setToolTip(
            self.tr("Summarize older turns to free up context space")
        )
        self._sync_permission_button()
        self._update_jump_button()
        if self._welcome_widget is not None:
            greetings, subtitle, chips = self._welcome_texts()
            if self._welcome_title is not None:
                self._welcome_title.setText(
                    greetings[self._welcome_greeting_idx % len(greetings)]
                )
            if self._welcome_sub is not None:
                self._welcome_sub.setText(subtitle)
            for btn, idx in self._welcome_chips:
                if 0 <= idx < len(chips):
                    btn.setText(f"→  {chips[idx][0]}")
        for i in range(self.feed_layout.count()):
            item = self.feed_layout.itemAt(i)
            child = item.widget() if item is not None else None
            if child is not None and hasattr(child, "retranslate_ui"):
                child.retranslate_ui()
        if self._backend is not None:
            self._on_status_changed(self._backend.status)
        else:
            self._refresh_ready_label()

    def apply_theme(self) -> None:
        """Apply light/dark stylesheet to the dock and restyle all feed cards."""
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        self._container.setStyleSheet(dock_stylesheet(dark))
        self.brand_icon.setPixmap(brand_pixmap(18))
        self.undo_button.setIcon(svg_icon("undo", u["muted"], size=15))
        self.new_chat_button.setIcon(svg_icon("plus", u["muted"], size=15))
        self.history_button.setIcon(svg_icon("history", u["muted"], size=15))
        self.reconnect_button.setIcon(svg_icon("refresh", u["muted"], size=15))
        self.bug_button.setIcon(svg_icon("bug", u["muted"], size=15))
        self.settings_button.setIcon(svg_icon("settings", u["muted"], size=15))
        self._apply_placeholder_theme()
        self.attach_button.setIcon(svg_icon("attach", u["muted"], size=15))
        self.quote_close_btn.setIcon(svg_icon("close", u["muted"], size=12))
        self.send_button.setIcon(svg_icon("send", "#FFFFFF", size=16))
        self.stop_button.setIcon(svg_icon("stop", "#FFFFFF", size=14))
        self.status_label.setStyleSheet(
            f"color: {u['muted']}; font-size: 11px; border: none;"
        )
        self.compact_button.setStyleSheet(
            f"QPushButton#AigisCompactBtn {{ color: {u['muted']}; font-size: 10.5px; "
            f"border: 1px solid {u['border']}; border-radius: 6px; padding: 1px 7px; background: transparent; }} "
            f"QPushButton#AigisCompactBtn:hover {{ background-color: {u['ghost_hover']}; color: {u['text']}; }} "
            f"QPushButton#AigisCompactBtn:disabled {{ color: {u['muted']}; opacity: 0.45; }}"
        )
        self._refresh_usage_label()
        self.activity_label.setStyleSheet(
            f"color: {u['accent']}; font-size: 11px; font-weight: 600; border: none; background: transparent;"
        )
        self.quote_label.setStyleSheet(
            f"color: {u['muted']}; font-size: 11px; border: none; background: transparent;"
        )
        self._sync_permission_button()
        self._rebuild_attachment_strip()

        if self._welcome_widget is not None:
            for lbl in self._welcome_widget.findChildren(QLabel):
                if lbl.objectName() == "AigisWelcomeIcon":
                    lbl.setPixmap(brand_pixmap(48))
                elif lbl.objectName() == "AigisWelcomeTitle":
                    lbl.setStyleSheet(
                        f"color: {u['text']}; font-size: 16px; font-weight: 700; border: none;"
                    )
                else:
                    lbl.setStyleSheet(
                        f"color: {u['muted']}; font-size: 11.5px; border: none;"
                    )
        self._update_jump_button()

        for i in range(self.feed_layout.count()):
            item = self.feed_layout.itemAt(i)
            child = item.widget() if item is not None else None
            if child is not None and hasattr(child, "restyle"):
                child.restyle()

    def _permission_mode_meta(self, mode: str) -> tuple[str, str, str]:
        m = (mode or "default").strip().lower()
        if m == "review":
            return (
                self.tr("Review"),
                self.tr("Request Review — ask approval before every write/exec action"),
                "shield",
            )
        if m == "auto":
            return (
                self.tr("Auto"),
                self.tr("Auto — run standard operations automatically, protect irreversible code"),
                "shield",
            )
        if m == "turbo":
            return (
                self.tr("Turbo"),
                self.tr("Turbo — run all tools without confirmation prompts (Undo still active)"),
                "bolt",
            )
        return (
            self.tr("Default"),
            self.tr("Default — auto-run reads, ask before destructive or code actions"),
            "shield",
        )

    def _sync_permission_button(self) -> None:
        self._permission_mode = load_config().permission_mode
        label, tip, icon_name = self._permission_mode_meta(self._permission_mode)
        u = card_colors(is_dark(self))["ui"]
        icon_color = u["warn"] if self._permission_mode == "turbo" else u["muted"]
        self.permission_button.setIcon(svg_icon(icon_name, icon_color, size=13))
        self.permission_button.setText(f"{label} ▾")
        self.permission_button.setToolTip(tip)

    def set_permission_mode(self, mode: str) -> None:
        """Persist quick permission mode and update the composer permission pill."""
        self._permission_mode = set_permission_mode(mode)
        self._sync_permission_button()

    def _on_permission_button_clicked(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(menu_stylesheet(is_dark(self)))
        modes = [
            (
                "review",
                self.tr("Request Review"),
                self.tr("Ask approval before every tool & command"),
            ),
            (
                "default",
                self.tr("Default"),
                self.tr("Ask before destructive operations & scripts"),
            ),
            (
                "auto",
                self.tr("Auto"),
                self.tr("Automatically allow standard layer edits"),
            ),
            (
                "turbo",
                self.tr("Turbo"),
                self.tr("Run all tools without confirmation prompts"),
            ),
        ]
        for mode_id, title, desc in modes:
            act = QAction(f"{title} — {desc}", menu)
            act.setCheckable(True)
            act.setChecked(self._permission_mode == mode_id)
            act.triggered.connect(
                lambda _=False, m=mode_id: self.set_permission_mode(m)
            )
            menu.addAction(act)

        pos = self.permission_button.mapToGlobal(
            QPoint(0, -menu.sizeHint().height())
        )
        menu.exec(pos)

    def attach_backend(
        self,
        backend,
        executor,
        mcp_server,
        journal=None,
        registry=None,
        processing_controller=None,
        history_store=None,
        cwd_provider: Optional[Callable[[], str]] = None,
    ) -> None:
        """Connect agent backend, ToolExecutor, TaskJournal, and HistoryStore to the UI."""
        self._executor = executor
        self._mcp = mcp_server
        self._journal = journal
        self._registry = registry
        self._processing = processing_controller
        self._history = history_store
        if cwd_provider is not None:
            self._cwd_provider = cwd_provider

        executor.toolCallStarted.connect(self._on_executor_tool_started)
        executor.toolCallFinished.connect(self._on_executor_tool_finished)
        executor.confirmationRequested.connect(self._on_executor_confirmation)

        if journal is not None:
            journal.taskUpdated.connect(self._on_journal_updated)
            self._sync_undo_button(journal.pending_undo_count())

        self.set_backend(backend)

    def set_backend(self, backend) -> None:
        """Disconnect any previous backend and attach a new ACP or BYOK backend."""
        if self._backend is not None:
            for sig, slot in (
                (self._backend.statusChanged, self._on_status_changed),
                (self._backend.connectedInfo, self._on_connected_info),
                (self._backend.messageChunk, self._on_message_chunk),
                (self._backend.toolCallEvent, self._on_acp_tool_event),
                (self._backend.permissionRequested, self._on_permission_requested),
                (self._backend.promptFinished, self._on_prompt_finished),
                (self._backend.errorOccurred, self._on_error),
            ):
                try:
                    sig.disconnect(slot)
                except Exception as exc:
                    logging.getLogger(__name__).debug("Signal disconnect failed: %s", exc)
            for attr, slot in (
                ("usageUpdated", self._on_usage_updated),
                ("contextUsageUpdated", self._on_context_usage_updated),
                ("contextCompacted", self._on_context_compacted),
                ("modelsUpdated", self._on_models_updated),
                ("effortUpdated", self._on_effort_updated),
            ):
                if hasattr(self._backend, attr):
                    try:
                        getattr(self._backend, attr).disconnect(slot)
                    except Exception as exc:
                        logging.getLogger(__name__).debug("Disconnect failed for %s: %s", attr, exc)

        self._backend = backend
        self._connected_info = ""
        self._token_usage = (0, 0)
        self._context_tokens = 0
        self._context_estimated = load_config().backend != "byok"
        self._effort_options = []
        self._current_effort_id = load_effort_level(model_cache_key())
        self._load_initial_cached_models()
        self._refresh_usage_label()
        self._sync_permission_button()
        if backend is None:
            return

        backend.statusChanged.connect(self._on_status_changed)
        backend.connectedInfo.connect(self._on_connected_info)
        backend.messageChunk.connect(self._on_message_chunk)
        backend.toolCallEvent.connect(self._on_acp_tool_event)
        backend.permissionRequested.connect(self._on_permission_requested)
        backend.promptFinished.connect(self._on_prompt_finished)
        backend.errorOccurred.connect(self._on_error)
        if hasattr(backend, "usageUpdated"):
            backend.usageUpdated.connect(self._on_usage_updated)
        if hasattr(backend, "contextUsageUpdated"):
            backend.contextUsageUpdated.connect(self._on_context_usage_updated)
        if hasattr(backend, "contextCompacted"):
            backend.contextCompacted.connect(self._on_context_compacted)
        if hasattr(backend, "modelsUpdated"):
            backend.modelsUpdated.connect(self._on_models_updated)
        if hasattr(backend, "effortUpdated"):
            backend.effortUpdated.connect(self._on_effort_updated)
        if hasattr(backend, "available_efforts") and backend.available_efforts:
            self._on_effort_updated(
                list(backend.available_efforts),
                str(getattr(backend, "current_effort", "") or self._current_effort_id),
            )

    def _on_models_updated(
        self, models: list, current_id: str, persist: bool = True
    ) -> None:
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        clean_models: list[dict] = []
        seen: list[str] = []
        for item in models or []:
            if isinstance(item, dict):
                mid = str(item.get("id") or "").strip()
                mname = str(item.get("name") or mid)
                if mid and mid not in seen:
                    self.model_combo.addItem(mname, mid)
                    clean_models.append({"id": mid, "name": mname})
                    seen.append(mid)

        target_id = (current_id or "").strip()
        if target_id and target_id not in seen:
            target_low = target_id.lower()
            prefix_candidates = [
                mid
                for mid in seen
                if mid.lower().startswith(f"{target_low}-")
                or mid.lower().startswith(f"{target_low}/")
                or mid.lower().startswith(f"{target_low} ")
            ]
            if not prefix_candidates:
                prefix_candidates = [mid for mid in seen if mid.startswith(target_id)]
            prefix_match = None
            eff_aliases = _effort_aliases(self._current_effort_id)
            if prefix_candidates and eff_aliases:
                for cand in prefix_candidates:
                    cand_name = next(
                        (m["name"] for m in clean_models if m["id"] == cand), cand
                    )
                    m_eff = _EFFORT_RE.match(cand_name)
                    if m_eff and (_effort_aliases(m_eff.group(2)) & eff_aliases):
                        prefix_match = cand
                        break
                    cand_low = cand.lower()
                    if any(
                        cand_low.endswith(f"-{a}") or cand_low.endswith(f"/{a}")
                        for a in eff_aliases
                    ):
                        prefix_match = cand
                        break
            if prefix_match is None and prefix_candidates:
                prefix_match = prefix_candidates[0]
            if prefix_match is not None:
                target_id = prefix_match
            else:
                self.model_combo.addItem(target_id, target_id)
                clean_models.append({"id": target_id, "name": target_id})

        self._models_list = clean_models
        self._current_model_id = target_id

        if self.model_combo.count() == 0:
            self.model_combo.addItem(self.tr("Default model"), "")
            self.model_combo.setEnabled(False)
            self.model_button.setEnabled(len(self._effort_options) > 1)
        else:
            idx = self.model_combo.findData(target_id)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
            has_choices = self.model_combo.count() > 1 or len(self._effort_options) > 1
            self.model_combo.setEnabled(self.model_combo.count() > 1)
            self.model_button.setEnabled(has_choices)
            if persist:
                save_cached_models(clean_models, target_id, model_cache_key())
        self.model_combo.blockSignals(False)
        self._update_model_button_label()
        self._refresh_usage_label()

    def _effort_display_name(self, effort_id: str) -> str:
        eid = (effort_id or "").strip()
        if not eid:
            return ""
        low = eid.lower()
        if low in ("xhigh", "extra_high", "extra-high", "extra high", "extra"):
            return "Extra High"
        for opt in self._effort_options:
            if str(opt.get("id") or "").strip().lower() == low:
                name = str(opt.get("name") or eid).strip()
                if name.lower() == "extra":
                    return "Extra High"
                return name
        return eid.replace("_", " ").title()

    def _find_variant_for_effort(self, effort_id: str) -> Optional[str]:
        """Return the model variant ID in the active model family matching *effort_id*."""
        target_aliases = _effort_aliases(effort_id)
        if not target_aliases or not self._models_list or not self._current_model_id:
            return None
        cur_name = next(
            (m["name"] for m in self._models_list if m["id"] == self._current_model_id),
            "",
        )
        m_cur = _EFFORT_RE.match(cur_name)
        if not m_cur:
            return None
        cur_family = m_cur.group(1).strip().lower()
        for item in self._models_list:
            m_cand = _EFFORT_RE.match(item.get("name") or "")
            if not m_cand:
                continue
            if m_cand.group(1).strip().lower() != cur_family:
                continue
            if _effort_aliases(m_cand.group(2)) & target_aliases:
                return item["id"]
        return None

    def _update_model_button_label(self) -> None:
        if not self._models_list:
            base = self.tr("Default model")
        else:
            base = (self.model_combo.currentText() or self._current_model_id or self.tr("Default model")).strip()
        if self._current_effort_id:
            eff_name = self._effort_display_name(self._current_effort_id)
            m_eff = _EFFORT_RE.match(base)
            if m_eff and eff_name:
                self.model_button.setText(f"{m_eff.group(1).strip()} ({eff_name}) ▾")
                return
            if eff_name and self._effort_options:
                self.model_button.setText(f"{base} ({eff_name}) ▾")
                return
        self.model_button.setText(f"{base} ▾")

    def _on_effort_updated(self, options: list, current_effort_id: str) -> None:
        clean_opts: list[dict] = []
        seen: set[str] = set()
        for opt in options or []:
            if isinstance(opt, dict):
                oid = str(opt.get("id") or "").strip()
                oname = str(opt.get("name") or oid).strip()
                if oid and oid.lower() not in seen:
                    seen.add(oid.lower())
                    clean_opts.append({"id": oid, "name": oname})
        self._effort_options = clean_opts
        if current_effort_id:
            self._current_effort_id = str(current_effort_id).strip()
        elif not clean_opts:
            self._current_effort_id = ""
        elif not self._current_effort_id and clean_opts:
            saved = load_effort_level(model_cache_key())
            matched_saved = _match_effort_option_id(saved, clean_opts)
            if matched_saved:
                self._current_effort_id = matched_saved
        variant_id = self._find_variant_for_effort(self._current_effort_id)
        if variant_id and variant_id != self._current_model_id:
            self._current_model_id = variant_id
            idx = self.model_combo.findData(variant_id)
            if idx >= 0:
                self.model_combo.blockSignals(True)
                self.model_combo.setCurrentIndex(idx)
                self.model_combo.blockSignals(False)
        has_choices = self.model_combo.count() > 1 or len(self._effort_options) > 1
        self.model_button.setEnabled(has_choices)
        self._update_model_button_label()

    def _select_effort_id(self, effort_id: str) -> None:
        raw_eid = (effort_id or "").strip()
        if not raw_eid:
            return
        eid = _match_effort_option_id(raw_eid, self._effort_options) or raw_eid
        self._current_effort_id = eid
        save_effort_level(eid, model_cache_key())
        variant_id = self._find_variant_for_effort(eid)
        if variant_id and variant_id != self._current_model_id:
            self._current_model_id = variant_id
            idx = self.model_combo.findData(variant_id)
            if idx >= 0:
                self.model_combo.blockSignals(True)
                self.model_combo.setCurrentIndex(idx)
                self.model_combo.blockSignals(False)
            if self._models_list:
                save_cached_models(self._models_list, variant_id, model_cache_key())
        self._update_model_button_label()
        if self._backend is not None:
            self._ensure_backend_started()
            if hasattr(self._backend, "set_effort"):
                self._backend.set_effort(eid)

    def _on_model_button_clicked(self) -> None:
        if not self._models_list and not self._effort_options:
            self._ensure_backend_started()
            return
        menu = QMenu(self)
        menu_qss = menu_stylesheet(is_dark(self))
        menu.setStyleSheet(menu_qss)
        grouped = group_models_by_effort(self._models_list)
        for family, entries in grouped:
            if len(entries) == 1 and not entries[0]["effort"]:
                entry = entries[0]
                act = QAction(entry["name"], menu)
                act.setCheckable(True)
                act.setChecked(entry["id"] == self._current_model_id)
                act.triggered.connect(
                    lambda _=False, mid=entry["id"]: self._select_model_id(mid)
                )
                menu.addAction(act)
            else:
                sub = menu.addMenu(family)
                sub.setStyleSheet(menu_qss)
                for entry in entries:
                    lbl = entry["effort"] or entry["name"]
                    act = QAction(lbl, sub)
                    act.setCheckable(True)
                    act.setChecked(entry["id"] == self._current_model_id)
                    act.triggered.connect(
                        lambda _=False, mid=entry["id"], eff=entry["effort"]: self._select_model_variant(mid, eff)
                    )
                    sub.addAction(act)

        if self._effort_options:
            if menu.actions():
                menu.addSeparator()
            eff_sub = menu.addMenu(self.tr("Effort / Reasoning"))
            eff_sub.setStyleSheet(menu_qss)
            for opt in self._effort_options:
                oid = opt["id"]
                oname = opt["name"]
                act = QAction(oname, eff_sub)
                act.setCheckable(True)
                act.setChecked(
                    bool(_effort_aliases(oid) & _effort_aliases(self._current_effort_id))
                )
                act.triggered.connect(
                    lambda _=False, e=oid: self._select_effort_id(e)
                )
                eff_sub.addAction(act)

        pos = self.model_button.mapToGlobal(QPoint(0, -menu.sizeHint().height()))
        menu.exec(pos)

    def _select_model_variant(self, model_id: str, effort: str = "") -> None:
        if not model_id:
            return
        eff = (effort or "").strip()
        matched_eff = ""
        if eff:
            matched_eff = (
                _match_effort_option_id(eff, self._effort_options)
                or eff.lower().replace(" ", "_")
            )
            self._current_effort_id = matched_eff
            save_effort_level(matched_eff, model_cache_key())
        self._current_model_id = model_id
        idx = self.model_combo.findData(model_id)
        if idx >= 0:
            self.model_combo.blockSignals(True)
            self.model_combo.setCurrentIndex(idx)
            self.model_combo.blockSignals(False)
        self._update_model_button_label()
        if self._models_list:
            save_cached_models(self._models_list, model_id, model_cache_key())
        self._refresh_usage_label()
        if self._backend is not None:
            self._ensure_backend_started()
            if hasattr(self._backend, "set_model_and_effort"):
                self._backend.set_model_and_effort(model_id, matched_eff)
            else:
                if hasattr(self._backend, "set_model"):
                    self._backend.set_model(model_id)
                if matched_eff and hasattr(self._backend, "set_effort"):
                    self._backend.set_effort(matched_eff)
        self._refresh_usage_label()

    def _select_model_id(self, model_id: str) -> None:
        if not model_id:
            return
        self._current_model_id = model_id
        idx = self.model_combo.findData(model_id)
        if idx >= 0:
            self.model_combo.blockSignals(True)
            self.model_combo.setCurrentIndex(idx)
            self.model_combo.blockSignals(False)
        self._update_model_button_label()
        if self._models_list:
            save_cached_models(self._models_list, model_id, model_cache_key())
        self._refresh_usage_label()
        if self._backend is not None:
            self._ensure_backend_started()
            if hasattr(self._backend, "set_model"):
                self._backend.set_model(model_id)
        self._refresh_usage_label()

    def _on_model_selected(self, index: int) -> None:
        model_id = str(self.model_combo.itemData(index) or "").strip()
        self._select_model_id(model_id)

    def _apply_placeholder_theme(self) -> None:
        u = card_colors(is_dark(self))["ui"]
        self._main_placeholder.setStyleSheet(
            f"QWidget#AigisMainPlaceholder {{ background-color: {u['surface']}; color: {u['text']}; }}"
            f"QLabel {{ color: {u['muted']}; font-size: 11.5px; border: none; background: transparent; }}"
            f"QPushButton {{ background-color: {u['accent']}; color: #FFFFFF; border: none; "
            f"border-radius: 8px; padding: 6px 14px; font-size: 11.5px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {u['accent_hover']}; }}"
        )

    def _loaded_layers_snapshot(self) -> tuple[list, Optional[str]]:
        try:
            layers = list(QgsProject.instance().mapLayers().values())
        except Exception:
            layers = []
        active_id = None
        try:
            active_layer = self._active_layer_provider()
            if active_layer is not None and hasattr(active_layer, "id"):
                active_id = str(active_layer.id() or "")
        except Exception:
            active_id = None
        return layers, active_id

    def _update_mention_popup(self) -> None:
        cursor = self.input.textCursor()
        pos = cursor.position()
        before = self.input.toPlainText()[:pos]
        match = _MENTION_TRIGGER_RE.search(before)
        if not match:
            self.mention_popup.setVisible(False)
            return

        layers, active_id = self._loaded_layers_snapshot()
        candidates = build_mention_candidates(layers, active_id, match.group(1))
        if not candidates:
            self.mention_popup.setVisible(False)
            return

        self.mention_popup.clear()
        for cand in candidates[:20]:
            label = cand["name"]
            tags: list[str] = []
            if cand["active"]:
                tags.append(self.tr("active"))
            if cand["selected"] > 0:
                tags.append(self.tr("{0} selected").format(cand["selected"]))
            if tags:
                label = f"{label}  [{', '.join(tags)}]"
            item = QListWidgetItem(label, self.mention_popup)
            item.setData(Qt.ItemDataRole.UserRole, cand)
        self.mention_popup.setCurrentRow(0)
        self._position_mention_popup()
        self.mention_popup.setVisible(True)
        self.mention_popup.raise_()

    def _position_mention_popup(self) -> None:
        count = min(8, self.mention_popup.count())
        if count <= 0:
            return
        row_h = max(24, self.mention_popup.sizeHintForRow(0))
        popup_h = min(220, count * row_h + 10)
        comp_tl = self.composer_frame.mapTo(self._container, QPoint(0, 0))
        popup_w = max(200, self.composer_frame.width())
        y = max(self.header_frame.height() + 4, comp_tl.y() - popup_h - 4)
        self.mention_popup.setGeometry(comp_tl.x(), y, popup_w, popup_h)

    def _insert_mention_item(self, item: Optional[QListWidgetItem]) -> bool:
        if item is None:
            return False
        cand = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(cand, dict) or not cand.get("name"):
            return False
        name = str(cand["name"])
        token = f'@"{name}" ' if any(ch.isspace() for ch in name) else f"@{name} "

        cursor = self.input.textCursor()
        pos = cursor.position()
        before = self.input.toPlainText()[:pos]
        match = _MENTION_TRIGGER_RE.search(before)
        if match:
            start = match.start()
            cursor.setPosition(start)
            cursor.setPosition(pos, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(token)
            self.input.setTextCursor(cursor)
        self.mention_popup.setVisible(False)
        self.input.setFocus()
        return True

    def _on_mention_item_clicked(self, item: QListWidgetItem) -> None:
        self._insert_mention_item(item)

    def _extract_mentioned_layer_notes(self, text: str) -> str:
        if not text or "@" not in text:
            return ""
        layers, _active_id = self._loaded_layers_snapshot()
        candidates = build_mention_candidates(layers, None, "")
        if not candidates:
            return ""
        by_name = {c["name"].lower(): c for c in candidates}
        matched: list[str] = []
        seen: set[str] = set()
        for m in _MENTION_TOKEN_RE.finditer(text):
            raw_name = (m.group(1) or m.group(2) or "").strip()
            key = raw_name.lower()
            cand = by_name.get(key)
            if cand is not None and cand["id"] not in seen:
                seen.add(cand["id"])
                matched.append(
                    f"'{cand['name']}' (id={cand['id']}, {cand['selected']} selected)"
                )
        if not matched:
            return ""
        return f"[Mentioned layers: {', '.join(matched)}]"

    def eventFilter(self, obj, event) -> bool:
        if obj is self.scroll_area and event.type() == QEvent.Type.Resize:
            self._reposition_jump_button()
        if obj is self.input:
            if event.type() == QEvent.Type.Resize:
                self._sync_input_height()
                if self.mention_popup.isVisible():
                    self._position_mention_popup()
            elif event.type() == QEvent.Type.FocusIn:
                self.composer_frame.setProperty("focused", "true")
                st = self.composer_frame.style()
                if st is not None:
                    st.unpolish(self.composer_frame)
                    st.polish(self.composer_frame)
            elif event.type() == QEvent.Type.FocusOut:
                self.composer_frame.setProperty("focused", "false")
                st = self.composer_frame.style()
                if st is not None:
                    st.unpolish(self.composer_frame)
                    st.polish(self.composer_frame)
                if self.mention_popup.isVisible() and not self.mention_popup.underMouse():
                    self.mention_popup.setVisible(False)
            elif event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if self.mention_popup.isVisible():
                    if key == Qt.Key.Key_Up:
                        cur = self.mention_popup.currentRow()
                        cnt = self.mention_popup.count()
                        if cnt > 0:
                            self.mention_popup.setCurrentRow((cur - 1) % cnt)
                        return True
                    if key == Qt.Key.Key_Down:
                        cur = self.mention_popup.currentRow()
                        cnt = self.mention_popup.count()
                        if cnt > 0:
                            self.mention_popup.setCurrentRow((cur + 1) % cnt)
                        return True
                    if key in (
                        Qt.Key.Key_Return,
                        Qt.Key.Key_Enter,
                        Qt.Key.Key_Tab,
                    ):
                        self._insert_mention_item(self.mention_popup.currentItem())
                        return True
                    if key == Qt.Key.Key_Escape:
                        self.mention_popup.setVisible(False)
                        return True
                if key == Qt.Key.Key_Escape and self.stop_button.isEnabled():
                    self._on_stop_clicked()
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    mods = event.modifiers()
                    if (mods & Qt.KeyboardModifier.ControlModifier) or not (
                        mods & Qt.KeyboardModifier.ShiftModifier
                    ):
                        self._on_send_clicked()
                        return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    ext = os.path.splitext(url.toLocalFile())[1].lower()
                    if ext in SUPPORTED_DROP_EXTENSIONS:
                        event.acceptProposedAction()
                        return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls():
            handled = False
            for url in mime.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    ext = os.path.splitext(path)[1].lower()
                    if ext in SUPPORTED_DROP_EXTENSIONS:
                        if self.stage_attachment(path):
                            handled = True
            if handled:
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _on_files_pasted(self, paths: list) -> None:
        for p in paths:
            self.stage_attachment(p)

    def stage_attachment(self, path: str) -> bool:
        """Stage an image or geospatial file inside the composer before sending."""
        clean_path = os.path.abspath(path) if path else ""
        if not clean_path or not os.path.isfile(clean_path):
            return False
        ext = os.path.splitext(clean_path)[1].lower()
        if ext in SUPPORTED_IMAGE_EXTENSIONS:
            kind = "image"
        elif ext in SUPPORTED_GEO_EXTENSIONS:
            kind = "geo"
        else:
            return False

        if any(a["path"] == clean_path for a in self._staged_attachments):
            return True

        self._staged_attachments.append(
            {
                "path": clean_path,
                "kind": kind,
                "name": os.path.basename(clean_path),
            }
        )
        self._rebuild_attachment_strip()
        self._sync_send_button_state()
        return True

    def remove_staged_attachment(self, index: int) -> None:
        """Remove one staged attachment chip by index."""
        if 0 <= index < len(self._staged_attachments):
            self._staged_attachments.pop(index)
            self._rebuild_attachment_strip()
            self._sync_send_button_state()

    def clear_staged_attachments(self) -> None:
        """Clear all staged attachment chips from the composer."""
        self._staged_attachments.clear()
        self._rebuild_attachment_strip()
        self._sync_send_button_state()

    def _rebuild_attachment_strip(self) -> None:
        while self.attachment_layout.count() > 0:
            item = self.attachment_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not self._staged_attachments:
            self.attachment_strip.setVisible(False)
            self.attachment_layout.addStretch(1)
            return

        u = card_colors(is_dark(self))["ui"]
        for idx, att in enumerate(self._staged_attachments):
            chip = QFrame(self.attachment_strip)
            chip.setObjectName("AigisAttachmentChip")
            c_lay = QHBoxLayout(chip)
            c_lay.setContentsMargins(6, 3, 4, 3)
            c_lay.setSpacing(5)

            if att["kind"] == "image":
                icon_lbl = ClickableLabel("", chip)
                icon_lbl.setStyleSheet("border: none; background: transparent;")
                pix = QPixmap(att["path"])
                if not pix.isNull():
                    icon_lbl.setPixmap(
                        pix.scaled(
                            20,
                            20,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                    icon_lbl.setFixedSize(20, 20)
                else:
                    icon_lbl.setPixmap(svg_icon("image", u["accent"], 14).pixmap(14, 14))
                    icon_lbl.setFixedSize(16, 16)
                icon_lbl.setToolTip(f"{att['path']} — {self.tr('Click to preview')}")
                icon_lbl.clicked.connect(
                    lambda p=att["path"]: self._open_image_preview(p)
                )
            else:
                icon_lbl = QLabel(chip)
                icon_lbl.setStyleSheet("border: none; background: transparent;")
                icon_lbl.setPixmap(svg_icon("attach", u["accent"], 14).pixmap(14, 14))
                icon_lbl.setFixedSize(16, 16)
            c_lay.addWidget(icon_lbl)

            name = att["name"]
            short_name = name if len(name) <= 24 else name[:21] + "…"
            if att["kind"] == "image":
                name_lbl = ClickableLabel(short_name, chip)
                name_lbl.setToolTip(f"{att['path']} — {self.tr('Click to preview')}")
                name_lbl.clicked.connect(
                    lambda p=att["path"]: self._open_image_preview(p)
                )
            else:
                name_lbl = QLabel(short_name, chip)
                name_lbl.setToolTip(att["path"])
            name_lbl.setStyleSheet(
                f"color: {u['text']}; font-size: 11px; border: none; background: transparent;"
            )
            c_lay.addWidget(name_lbl)

            close_btn = QPushButton("", chip)
            close_btn.setObjectName("AigisAttachmentClose")
            close_btn.setIcon(svg_icon("close", u["muted"], size=11))
            close_btn.setIconSize(QSize(11, 11))
            close_btn.setToolTip(self.tr("Remove attachment"))
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.clicked.connect(
                lambda _=False, i=idx: self.remove_staged_attachment(i)
            )
            c_lay.addWidget(close_btn)

            self.attachment_layout.addWidget(chip)

        self.attachment_layout.addStretch(1)
        self.attachment_strip.setVisible(True)

    def attach_file(self, path: str) -> Optional[dict]:
        """Load a local geospatial file into QGIS and notify the chat feed."""
        self._hide_welcome()
        if self._journal is None:
            self._append_card(
                MessageCard(
                    "system",
                    self.tr("Journal is not attached; cannot load file."),
                    self.feed_container,
                )
            )
            return None
        try:
            self._journal.begin_task(f"Load {os.path.basename(path)}")
            info = copy_and_load_file(path, self._journal)
            self._append_card(
                MessageCard(
                    "system",
                    self.tr("Loaded layer **{0}** (`{1}`) from `{2}`.").format(
                        info["name"], info["crs"] or "unknown CRS", info["source"]
                    ),
                    self.feed_container,
                )
            )
            return info
        except Exception as exc:
            err_msg = self.tr("**Error loading file:** {0}").format(exc)
            self._last_error_text = to_plain_text(err_msg)
            self._append_card(
                MessageCard(
                    "system",
                    err_msg,
                    self.feed_container,
                    is_error=True,
                )
            )
            return None

    def _on_attach_clicked(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self.tr("Attach File or Image"),
            self._cwd_provider(),
            self.tr(
                "Supported Files (*.png *.jpg *.jpeg *.webp *.bmp *.shp *.gpkg *.geojson *.json *.tif *.tiff *.csv *.kml);;"
                "Images (*.png *.jpg *.jpeg *.webp *.bmp);;"
                "Geospatial Files (*.shp *.gpkg *.geojson *.json *.tif *.tiff *.csv *.kml);;"
                "All Files (*)"
            ),
        )
        for p in paths or []:
            self.stage_attachment(p)

    def _welcome_texts(self) -> tuple[list[str], str, list[tuple[str, str]]]:
        greetings = [
            self.tr("What are we mapping today?"),
            self.tr("Where should we start?"),
        ]
        subtitle = self.tr("Ask about layers, spatial analysis, basemaps, or layouts.")
        chips = [
            (
                self.tr("Inspect loaded layers"),
                self.tr("What layers are currently loaded in this QGIS project?"),
            ),
            (
                self.tr("Add Esri satellite basemap"),
                self.tr("Add esri_world_imagery basemap"),
            ),
            (
                self.tr("Render map preview"),
                self.tr("Render a preview of the current map canvas"),
            ),
        ]
        return greetings, subtitle, chips

    def _add_welcome_message(self) -> None:
        if self._welcome_widget is not None:
            self._welcome_widget.deleteLater()
            self._welcome_widget = None

        hero = QFrame(self.feed_container)
        hero.setObjectName("AigisWelcomeCard")
        hero.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        hero.setMinimumWidth(0)

        lay = QVBoxLayout(hero)
        lay.setContentsMargins(16, 28, 16, 12)
        lay.setSpacing(10)

        icon_lbl = QLabel(hero)
        icon_lbl.setObjectName("AigisWelcomeIcon")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(icon_lbl)

        greetings, subtitle, chips = self._welcome_texts()
        self._welcome_greeting_idx = secrets.randbelow(len(greetings))
        title = QLabel(greetings[self._welcome_greeting_idx], hero)
        title.setObjectName("AigisWelcomeTitle")
        title.setWordWrap(True)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        self._welcome_title = title

        sub = QLabel(subtitle, hero)
        sub.setObjectName("AigisWelcomeSubtitle")
        sub.setWordWrap(True)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sub)
        self._welcome_sub = sub

        self._welcome_chips = []
        for idx, (label_text, _prompt_text) in enumerate(chips):
            btn = QPushButton(f"→  {label_text}", hero)
            btn.setProperty("chip", True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _=False, i=idx: self._send_quick_prompt(
                    self._welcome_texts()[2][i][1]
                )
            )
            lay.addWidget(btn)
            self._welcome_chips.append((btn, idx))

        self._welcome_widget = hero
        self._append_card(hero)

    def _hide_welcome(self) -> None:
        if self._welcome_widget is not None:
            self._welcome_widget.setVisible(False)
            self.feed_layout.removeWidget(self._welcome_widget)
            self._welcome_widget.deleteLater()
            self._welcome_widget = None
            self._welcome_title = None
            self._welcome_sub = None
            self._welcome_chips = []

    def _send_quick_prompt(self, prompt_text: str) -> None:
        self.input.setPlainText(prompt_text)
        self._on_send_clicked()

    def _make_message_card(
        self,
        role: str,
        text: str,
        attachments: Optional[list[dict]] = None,
        is_error: bool = False,
    ) -> MessageCard:
        card = MessageCard(
            role,
            text,
            self.feed_container,
            attachments=attachments,
            is_error=is_error,
        )
        card.copyRequested.connect(self._on_card_copy)
        card.quoteRequested.connect(self._on_card_quote)
        card.editRequested.connect(self._on_card_edit)
        card.retryRequested.connect(self._on_card_retry)
        card.undoHereRequested.connect(lambda _c: self._on_undo_clicked())
        return card

    def _on_card_copy(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)

    def _on_card_quote(self, text: str) -> None:
        clean = " ".join((text or "").strip().splitlines())
        if not clean:
            return
        self._quoted_text = (text or "").strip()
        preview = clean if len(clean) <= 90 else clean[:89] + "…"
        self.quote_label.setText(self.tr("Quoting: {0}").format(preview))
        self.quote_frame.setVisible(True)
        self.input.setFocus()

    def _clear_quote(self) -> None:
        self._quoted_text = ""
        self.quote_label.setText("")
        self.quote_frame.setVisible(False)

    def _on_card_edit(self, text: str) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()

    def _on_card_retry(self, text: str) -> None:
        self.input.setPlainText(text)
        self._on_send_clicked()

    def _append_card(self, widget: QWidget) -> None:
        insert_idx = max(0, self.feed_layout.count() - 1)
        self.feed_layout.insertWidget(insert_idx, widget)
        if not self._user_scrolled_up:
            QTimer.singleShot(0, self._scroll_to_bottom)
        else:
            self._has_unread_below = True
            self._update_jump_button()

    def _ensure_steps_group(self) -> TurnStepsGroup:
        if self._current_steps_group is None:
            grp = TurnStepsGroup(self.feed_container)
            self._current_steps_group = grp
            self._append_card(grp)
        return self._current_steps_group

    def _finalize_steps_group(self, collapse: bool = True) -> None:
        if self._current_steps_group is not None:
            self._current_steps_group.finalize(collapse=collapse)
            self._current_steps_group = None

    def _update_jump_button(self) -> None:
        self.jump_bottom_button.setVisible(self._user_scrolled_up)
        u = card_colors(is_dark(self))["ui"]
        if self._has_unread_below:
            self.jump_bottom_button.setText(self.tr("New message"))
            self.jump_bottom_button.setProperty("unread", "true")
            self.jump_bottom_button.setIcon(svg_icon("arrow_down", "#FFFFFF", size=13))
        else:
            self.jump_bottom_button.setText(self.tr("Latest"))
            self.jump_bottom_button.setProperty("unread", "false")
            self.jump_bottom_button.setIcon(svg_icon("arrow_down", u["text"], size=13))
        st = self.jump_bottom_button.style()
        if st is not None:
            st.unpolish(self.jump_bottom_button)
            st.polish(self.jump_bottom_button)
        self._reposition_jump_button()

    def _reposition_jump_button(self) -> None:
        if not hasattr(self, "jump_bottom_button"):
            return
        vp = self.scroll_area.viewport()
        w = vp.width() if vp is not None else self.scroll_area.width()
        h = vp.height() if vp is not None else self.scroll_area.height()
        self.jump_bottom_button.adjustSize()
        bw = self.jump_bottom_button.width()
        bh = self.jump_bottom_button.height()
        x = max(8, (w - bw) // 2)
        y = max(8, h - bh - 10)
        self.jump_bottom_button.move(x, y)
        self.jump_bottom_button.raise_()

    def _on_scroll_changed(self, value: int) -> None:
        bar = self.scroll_area.verticalScrollBar()
        if bar is None:
            return
        dist = bar.maximum() - value
        self._user_scrolled_up = dist > 40
        if not self._user_scrolled_up:
            self._has_unread_below = False
        self._update_jump_button()

    def _on_scroll_range_changed(self, _min: int, new_max: int) -> None:
        if self._user_scrolled_up:
            if new_max > self._last_scroll_max:
                self._has_unread_below = True
            self._update_jump_button()
        else:
            bar = self.scroll_area.verticalScrollBar()
            if bar is not None and new_max > 0:
                bar.setValue(new_max)
        self._last_scroll_max = new_max

    def _jump_to_latest(self) -> None:
        self._user_scrolled_up = False
        self._has_unread_below = False
        self._update_jump_button()
        self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        bar = self.scroll_area.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    def _ensure_backend_started(self) -> None:
        if self._backend is None or self._mcp is None:
            return
        if not self._backend.is_running:
            cwd = self._cwd_provider()
            self._backend.start(cwd, [self._mcp.stdio_server_config()])

    def _record_history(self, role: str, content: str, title_hint: str = "") -> None:
        if self._history is None:
            return
        if self._history_session_id is None:
            cfg = load_config()
            self._history_session_id = self._history.new_session(
                title_hint or "Chat", cfg.backend
            )
        self._history.add_message(self._history_session_id, role, content)

    def load_history_session(self, session_id: str) -> None:
        """Reload a previous chat session from SQLite into the dock feed."""
        if self._history is None:
            return
        msgs = self._history.get_messages(session_id)
        self._welcome_widget = None
        while self.feed_layout.count() > 1:
            item = self.feed_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._current_assistant_card = None
        self._current_steps_group = None
        self._steps_by_id.clear()
        self._acp_steps.clear()
        self._acp_titles_by_id.clear()
        self._ignored_acp_call_ids.clear()
        self._history_session_id = session_id

        pending_group: Optional[TurnStepsGroup] = None
        for m in msgs:
            role = (m.get("role") or "assistant").lower()
            content = m.get("content") or ""
            if role == "tool":
                if pending_group is None:
                    pending_group = TurnStepsGroup(self.feed_container)
                    self._append_card(pending_group)
                step = StepCard(content, parent=pending_group)
                step.set_finished(True)
                pending_group.add_step(step)
            else:
                if pending_group is not None:
                    pending_group.finalize(collapse=True)
                    pending_group = None
                if role in ("user", "assistant"):
                    self._append_card(self._make_message_card(role, content))
        if pending_group is not None:
            pending_group.finalize(collapse=True)

        restored_tokens = 0
        restored_est = load_config().backend != "byok"
        if hasattr(self._history, "get_session_context"):
            try:
                restored_tokens, restored_est = self._history.get_session_context(session_id)
            except Exception:
                restored_tokens, restored_est = 0, load_config().backend != "byok"
        self._token_usage = (0, 0)
        self._context_tokens = max(0, int(restored_tokens))
        self._context_estimated = bool(restored_est)
        self._turn_count = sum(
            1 for m in msgs if (m.get("role") or "").lower() == "user"
        )
        self._tool_count = sum(
            1 for m in msgs if (m.get("role") or "").lower() == "tool"
        )
        if self._backend is not None and hasattr(self._backend, "restore_context_tokens"):
            try:
                self._backend.restore_context_tokens(
                    self._context_tokens, self._context_estimated
                )
            except Exception:
                pass
        self._refresh_usage_label()
        self.apply_theme()
        self._jump_to_latest()

    def _on_send_clicked(self) -> None:
        raw = self.input.toPlainText().strip()
        staged = list(self._staged_attachments)
        if not raw and not staged:
            return

        if self._quoted_text:
            snippet = "\n".join(
                f"> {line}" for line in self._quoted_text.splitlines()[:5]
            )
            display_text = f"{snippet}\n\n{raw}".strip() if raw else snippet
        else:
            display_text = raw

        self._clear_quote()
        self.clear_staged_attachments()
        self._hide_welcome()
        self.input.clear()
        self._user_scrolled_up = False
        self._has_unread_below = False
        self._update_jump_button()
        self._current_assistant_card = None
        self._finalize_steps_group(collapse=True)
        self._turn_count += 1
        self._refresh_usage_label()

        title_hint = (raw or (staged[0]["name"] if staged else "Chat"))[:60]
        if self._journal is not None:
            self._journal.begin_task(title_hint)

        loaded_notes: list[str] = []
        encoded_images: list[dict] = []
        for att in staged:
            if att["kind"] == "geo":
                info = self.attach_file(att["path"])
                if info is not None:
                    loaded_notes.append(
                        f"[Loaded QGIS layer '{info['name']}' ({info['crs'] or 'unknown CRS'}) from {info['source']}]"
                    )
            elif att["kind"] == "image":
                enc = _encode_image_for_ai(att["path"])
                if enc is not None:
                    encoded_images.append(enc)

        self._append_card(
            self._make_message_card(
                "user",
                display_text,
                attachments=staged if staged else None,
            )
        )
        history_text = display_text or ", ".join(a["name"] for a in staged)
        self._record_history("user", history_text, title_hint=title_hint)

        prompt_parts: list[str] = []
        layout_ctx = self.current_layout_context()
        if layout_ctx:
            prompt_parts.append(f"[{layout_ctx}]")
        mention_notes = self._extract_mentioned_layer_notes(display_text)
        if mention_notes:
            prompt_parts.append(mention_notes)
        if loaded_notes:
            prompt_parts.append("\n".join(loaded_notes))
        if display_text:
            prompt_parts.append(display_text)
        elif encoded_images:
            prompt_parts.append("Please analyze the attached image in the context of this QGIS project.")
        prompt_text = "\n\n".join(prompt_parts).strip()
        if not prompt_text:
            return

        if self._backend is None:
            self._append_card(
                MessageCard(
                    "system",
                    self.tr("Backend is not attached."),
                    self.feed_container,
                )
            )
            return

        self._ensure_backend_started()
        if encoded_images:
            try:
                self._backend.send_prompt(prompt_text, images=encoded_images)
                return
            except TypeError:
                pass
        self._backend.send_prompt(prompt_text)

    def _on_stop_clicked(self) -> None:
        if self._current_assistant_card is not None:
            txt = self._current_assistant_card.text().strip()
            if txt:
                self._record_history("assistant", txt)
        self._current_assistant_card = None
        self._finalize_steps_group(collapse=True)
        if self._processing is not None:
            self._processing.cancel_active()
        if self._executor is not None:
            self._executor.reject_all_pending()
        if self._backend is not None:
            self._backend.cancel_prompt()

    def _on_undo_clicked(self) -> None:
        if self._journal is None:
            return
        count, errors = self._journal.undo_task()
        if count == 0 and not errors:
            return
        msg = self.tr("Undone **{0}** action(s) from the latest task.").format(count)
        if errors:
            msg += "\n\n**Errors:**\n- " + "\n- ".join(errors)
        self._append_card(MessageCard("system", msg, self.feed_container))

    def _on_journal_updated(self, _task_id: str, count: int) -> None:
        self._sync_undo_button(count)

    def _sync_undo_button(self, count: int) -> None:
        if count > 0:
            self.undo_button.setEnabled(True)
            self.undo_button.setText(str(count))
        else:
            self.undo_button.setEnabled(False)
            self.undo_button.setText("")

    def _on_new_chat(self) -> None:
        if self._executor is not None:
            self._executor.reject_all_pending()
        self._welcome_widget = None
        while self.feed_layout.count() > 1:
            item = self.feed_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._current_assistant_card = None
        self._current_steps_group = None
        self._steps_by_id.clear()
        self._acp_steps.clear()
        self._acp_titles_by_id.clear()
        self._ignored_acp_call_ids.clear()
        self._history_session_id = None
        self._token_usage = (0, 0)
        self._context_tokens = 0
        self._context_estimated = load_config().backend != "byok"
        self._turn_count = 0
        self._tool_count = 0
        if self._backend is not None and hasattr(self._backend, "restore_context_tokens"):
            try:
                self._backend.restore_context_tokens(0, self._context_estimated)
            except Exception:
                pass
        self._user_scrolled_up = False
        self._has_unread_below = False
        self._update_jump_button()
        self._refresh_usage_label()
        self._add_welcome_message()
        self.apply_theme()

        if self._backend is not None and self._mcp is not None and self._backend.is_running:
            self._start_activity(self.tr("Starting new chat"))
            self._backend.new_session(
                self._cwd_provider(), [self._mcp.stdio_server_config()]
            )

    def _open_image_preview(self, image_path: str) -> None:
        dlg = ImagePreviewDialog(image_path, parent=self)
        dlg.exec()

    def _current_debug_info(self) -> str:
        return collect_debug_info(
            backend_label=self._connected_info,
            last_error=self._last_error_text,
        )

    def _open_github_issue(self) -> None:
        url = build_issue_url(self._current_debug_info())
        QDesktopServices.openUrl(QUrl(url))

    def _copy_debug_info(self) -> None:
        info = self._current_debug_info()
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(info)
        self._hide_welcome()
        self._append_card(
            MessageCard(
                "system",
                self.tr("Sanitized debug info copied to clipboard."),
                self.feed_container,
            )
        )

    def _on_bug_clicked(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(menu_stylesheet(is_dark(self)))
        act_issue = QAction(self.tr("Open GitHub Issue"), menu)
        act_issue.triggered.connect(self._open_github_issue)
        menu.addAction(act_issue)

        act_copy = QAction(self.tr("Copy Debug Info"), menu)
        act_copy.triggered.connect(self._copy_debug_info)
        menu.addAction(act_copy)

        pos = self.bug_button.mapToGlobal(QPoint(0, self.bug_button.height() + 2))
        menu.exec(pos)

    def _on_reconnect(self) -> None:
        if self._backend is None or self._mcp is None:
            return
        self._start_activity(self.tr("Reconnecting"))
        self._backend.start(self._cwd_provider(), [self._mcp.stdio_server_config()])

    def _refresh_usage_label(self) -> None:
        cfg = load_config()
        service = resolve_service_name(cfg)
        model = self._current_model_id or cfg.byok_model or ""
        limit = get_context_limit(service, model)

        used = self._context_tokens
        if used == 0 and self._token_usage != (0, 0):
            used = self._token_usage[0] + self._token_usage[1]

        pct, level = context_usage_level(used, limit)
        prefix = "~" if (self._context_estimated and used > 0) else ""
        pct_int = min(999, round(pct))
        label = (
            f"{prefix}{format_token_count(used)} / {format_token_count(limit)} · {pct_int}%"
        )
        self.usage_label.setText(label)
        self.usage_label.setVisible(True)

        u = card_colors(is_dark(self))["ui"]
        if level == "danger":
            color = u["danger"]
            weight = "700"
        elif level == "warn":
            color = u["warn"]
            weight = "600"
        else:
            color = u["muted"]
            weight = "400"
        self.usage_label.setStyleSheet(
            f"color: {color}; font-size: 10.5px; font-weight: {weight}; "
            "border: none; background: transparent;"
        )

        svc_display = f"{service} ({model})" if model else service
        est_note = self.tr(" (estimated)") if self._context_estimated else ""
        tip_lines = [
            self.tr("Context window: {0}").format(svc_display),
            f"{used:,} / {limit:,} tokens ({pct:.1f}%){est_note}",
        ]
        in_tok, out_tok = self._token_usage
        if in_tok or out_tok:
            tip_lines.append(f"Session: {in_tok:,} in • {out_tok:,} out")
        self.usage_label.setToolTip("\n".join(tip_lines))

        busy = self._backend is not None and getattr(self._backend, "status", "") in (
            "busy",
            "connecting",
        )
        has_chat = bool(self._history_session_id) or self._turn_count > 0 or used > 0
        self.compact_button.setEnabled(has_chat and not busy)
        self._refresh_status_tooltip()

    def _on_compact_clicked(self) -> None:
        if self._backend is None:
            return
        if getattr(self._backend, "status", "") in ("busy", "connecting"):
            return
        if not hasattr(self._backend, "compact_context"):
            return
        summary = ""
        if self._history is not None and self._history_session_id:
            summary = self._history.build_handoff_context(
                self._history_session_id, max_messages=10, max_chars=3000
            )
        try:
            ok = self._backend.compact_context(summary)
        except TypeError:
            ok = self._backend.compact_context()
        if ok is False:
            self._append_card(
                MessageCard(
                    "system",
                    self.tr("Not enough conversation turns to compact yet."),
                    self.feed_container,
                )
            )

    def apply_history_handoff(self, announce: bool = True) -> bool:
        """Carry active chat history into a newly switched backend service."""
        if (
            self._backend is None
            or self._history is None
            or not self._history_session_id
        ):
            return False
        handoff = self._history.build_handoff_context(self._history_session_id)
        if not handoff or not hasattr(self._backend, "set_handoff_context"):
            return False
        self._backend.set_handoff_context(handoff)
        self._context_tokens = max(1, len(handoff) // 4)
        self._context_estimated = True
        self._refresh_usage_label()
        if announce:
            self._append_card(
                MessageCard(
                    "system",
                    self.tr("Switched service — conversation context carried over."),
                    self.feed_container,
                )
            )
        return True

    def _refresh_status_tooltip(self) -> None:
        parts = []
        if self._connected_info:
            parts.append(self._connected_info)
        if self._turn_count or self._tool_count:
            parts.append(
                self.tr("Session: {0} prompt(s), {1} tool(s)").format(
                    self._turn_count, self._tool_count
                )
            )
        self.status_label.setToolTip("\n".join(parts))

    def _refresh_ready_label(self) -> None:
        self.status_label.setText(self.tr("● Ready"))
        self._refresh_status_tooltip()
        self._refresh_usage_label()

    def _start_activity(self, base_text: str) -> None:
        self._activity_base = base_text
        self._activity_started_at = time.monotonic()
        self.activity_label.setText(f"✦ {base_text} · 0.0s")
        self.activity_bar.setVisible(True)
        if not self._activity_timer.isActive():
            self._activity_timer.start()

    def _stop_activity(self) -> None:
        self._activity_timer.stop()
        self.activity_bar.setVisible(False)

    def _tick_activity(self) -> None:
        elapsed = max(0.0, time.monotonic() - self._activity_started_at)
        self.activity_label.setText(f"✦ {self._activity_base} · {elapsed:.1f}s")

    def _on_status_changed(self, status: str) -> None:
        busy = status in ("busy", "connecting")
        self.send_button.setEnabled(not busy)
        self.send_button.setVisible(not busy)
        self.stop_button.setEnabled(status == "busy")
        self.stop_button.setVisible(status == "busy")
        if status == "connecting":
            self.status_label.setText(self.tr("◌ Connecting"))
            self._start_activity(self.tr("Connecting to agent"))
        elif status == "busy":
            self.status_label.setText(self.tr("◌ Busy"))
            self._start_activity(self.tr("Thinking"))
        elif status == "ready":
            self._stop_activity()
            self._refresh_ready_label()
        elif status == "disconnected":
            self._stop_activity()
            self.status_label.setText(self.tr("○ Disconnected"))
        elif status == "error":
            self._stop_activity()
            self.status_label.setText(self.tr("✖ Error"))
            if not self._last_error_text:
                self._last_error_text = "Backend status: error"
        self._refresh_usage_label()

    def _on_connected_info(self, info: str) -> None:
        self._connected_info = info
        self._refresh_ready_label()

    def _persist_context_usage(self) -> None:
        if self._history is None or not self._history_session_id:
            return
        if not hasattr(self._history, "update_session_context"):
            return
        used = self._context_tokens
        if used == 0 and self._token_usage != (0, 0):
            used = self._token_usage[0] + self._token_usage[1]
        if used > 0:
            try:
                self._history.update_session_context(
                    self._history_session_id, int(used), bool(self._context_estimated)
                )
            except Exception:
                pass

    def _toast_anchor(self):
        return self._borrower if self._borrower is not None else self

    def _focus_active_dock(self) -> None:
        target = self._toast_anchor()
        try:
            target.show()
            target.raise_()
            win = target.window()
            if win is not None:
                win.raise_()
                win.activateWindow()
        except Exception:
            pass

    def _notify_user(self, title: str, body: str, kind: str = "info") -> None:
        clean_body = to_plain_text(str(body or "")).strip()
        if len(clean_body) > 140:
            clean_body = clean_body[:139].rstrip() + "…"
        show_notification_toast(
            title=title,
            body=clean_body,
            kind=kind,
            parent=self._toast_anchor(),
            on_click=self._focus_active_dock,
        )

    def _on_usage_updated(self, in_tok: int, out_tok: int) -> None:
        prev_in, prev_out = self._token_usage
        self._token_usage = (prev_in + in_tok, prev_out + out_tok)
        self._persist_context_usage()
        self._refresh_usage_label()

    def _on_context_usage_updated(self, tokens: int, is_estimated: bool) -> None:
        self._context_tokens = max(0, int(tokens))
        self._context_estimated = bool(is_estimated)
        self._persist_context_usage()
        self._refresh_usage_label()

    def _on_context_compacted(self) -> None:
        self._current_assistant_card = None
        self._finalize_steps_group(collapse=True)
        self._append_card(
            MessageCard(
                "system",
                self.tr("Conversation context compacted."),
                self.feed_container,
            )
        )

    def _on_message_chunk(self, chunk: str) -> None:
        notice, remainder = split_system_cancel_chunk(chunk)
        if notice is not None:
            if self._current_assistant_card is not None:
                prev_txt = self._current_assistant_card.text().strip()
                if prev_txt:
                    self._record_history("assistant", prev_txt)
            self._current_assistant_card = None
            self._finalize_steps_group(collapse=True)
            self._append_card(
                MessageCard("system", notice, self.feed_container)
            )
            if not remainder.strip():
                return
            chunk = remainder

        self._finalize_steps_group(collapse=True)
        if self._current_assistant_card is None:
            self._current_assistant_card = self._make_message_card("assistant", chunk)
            self._append_card(self._current_assistant_card)
        else:
            self._current_assistant_card.append_text(chunk)

        if not self._user_scrolled_up:
            QTimer.singleShot(0, self._scroll_to_bottom)
        else:
            self._has_unread_below = True
            self._update_jump_button()

    def _on_prompt_finished(self, stop_reason: str) -> None:
        self._stop_activity()
        self._finalize_steps_group(collapse=True)
        reply_preview = ""
        if self._current_assistant_card is not None:
            txt = self._current_assistant_card.text().strip()
            if txt:
                self._record_history("assistant", txt)
                reply_preview = txt.splitlines()[0]
        self._current_assistant_card = None
        self._persist_context_usage()
        if (stop_reason or "").strip().lower() != "cancelled":
            self._notify_user(
                self.tr("AIGIS finished"),
                reply_preview or self.tr("Your request is complete."),
                kind="success",
            )

    def _on_executor_tool_started(
        self, call_id: str, name: str, args: dict
    ) -> None:
        self._tool_count += 1
        self._refresh_usage_label()
        self._start_activity(self.tr("Running {0}").format(name))
        detail = json.dumps(args, ensure_ascii=False, indent=2) if args else ""
        self._current_assistant_card = None
        grp = self._ensure_steps_group()
        card = StepCard(name, detail=detail, parent=grp.steps_container)
        self._steps_by_id[call_id] = card
        grp.add_step(card)

    def _on_executor_tool_finished(
        self,
        call_id: str,
        name: str,
        ok: bool,
        summary: str,
        duration_ms: int,
        result: object,
    ) -> None:
        card = self._steps_by_id.pop(call_id, None)
        if card is None:
            grp = self._ensure_steps_group()
            card = StepCard(name, parent=grp.steps_container)
            grp.add_step(card)
        card.set_finished(ok, summary, duration_ms)
        if self._current_steps_group is not None:
            self._current_steps_group.refresh_state()

        if self._backend is not None and self._backend.status == "busy":
            self._start_activity(self.tr("Thinking"))

        icon = "✔" if ok else "✖"
        self._record_history("tool", f"{name} {icon} ({duration_ms} ms)")

        if ok and isinstance(result, dict) and result.get("preview_path"):
            self._finalize_steps_group(collapse=True)
            self._append_card(
                ImagePreviewCard(
                    str(result["preview_path"]), parent=self.feed_container
                )
            )

    def _on_executor_confirmation(
        self, call_id: str, name: str, args: dict, risk: str
    ) -> None:
        if name == "run_pyqgis_script" and isinstance(args.get("code"), str):
            detail = args["code"]
        else:
            detail = json.dumps(args, ensure_ascii=False, indent=2) if args else ""

        card = PermissionCard(
            call_id,
            f"{name} [{risk}]",
            [
                {"optionId": "allow", "kind": "allow_once"},
                {"optionId": "reject", "kind": "reject_once"},
            ],
            detail=detail,
            parent=self.feed_container,
        )
        if self._executor is not None:
            card.decided.connect(
                lambda cid, opt: self._executor.resolve_confirmation(
                    str(cid), opt == "allow"
                )
            )
        self._current_assistant_card = None
        self._append_card(card)
        self._notify_user(
            self.tr("AIGIS needs approval"),
            f"{name} [{risk}]",
            kind="permission",
        )

    def _is_aigis_mcp_tool_title(self, title: str) -> bool:
        lower_title = (title or "").lower()
        if self._registry is not None:
            return any(
                t["name"].lower() in lower_title
                for t in self._registry.list_tools()
            )
        return any(tool in lower_title for tool in READ_ONLY_AIGIS_TOOLS)

    def _on_acp_tool_event(
        self, call_id: str, title: str, status: str, detail: str
    ) -> None:
        clean_title = (title or "").strip()
        if call_id and clean_title and clean_title.lower() != "tool":
            self._acp_titles_by_id[call_id] = clean_title
        eff_title = clean_title if clean_title and clean_title.lower() != "tool" else self._acp_titles_by_id.get(call_id, "")

        if call_id and call_id in self._ignored_acp_call_ids:
            return
        if eff_title and self._is_aigis_mcp_tool_title(eff_title):
            if call_id:
                self._ignored_acp_call_ids.add(call_id)
            return
        if not eff_title or eff_title.lower() == "tool":
            return

        card = self._acp_steps.get(call_id)
        if card is None:
            self._current_assistant_card = None
            grp = self._ensure_steps_group()
            card = StepCard(eff_title, detail=detail, parent=grp.steps_container)
            if call_id:
                self._acp_steps[call_id] = card
            grp.add_step(card)

        st = status.lower()
        if st in ("completed", "done", "succeeded", "success"):
            card.set_finished(True, detail)
        elif st in ("failed", "error", "cancelled"):
            card.set_finished(False, detail)
        else:
            card.set_running(detail)

        if self._current_steps_group is not None:
            self._current_steps_group.refresh_state()

    def _on_permission_requested(
        self, rpc_id, title: str, options: list
    ) -> None:
        card = PermissionCard(rpc_id, title, options, parent=self.feed_container)
        if self._backend is not None:
            card.decided.connect(self._backend.respond_permission)
        self._current_assistant_card = None
        self._append_card(card)
        self._notify_user(
            self.tr("AIGIS needs approval"),
            title or self.tr("Permission required to continue."),
            kind="permission",
        )

    def _is_cli_not_found_error(self, message: str) -> bool:
        low = (message or "").lower()
        return (
            ("cli executable" in low and "not found" in low)
            or "settings -> cli" in low
            or "settings → cli" in low
        )

    def _append_cli_error_action_card(self) -> None:
        u = card_colors(is_dark(self))["ui"]
        box = QFrame(self.feed_container)
        box.setObjectName("AigisCliErrorAction")
        box.setStyleSheet(
            f"QFrame#AigisCliErrorAction {{ background-color: {u['panel']}; "
            f"border: 1px solid {u['border']}; border-radius: 8px; }}"
        )
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        hint = QLabel(
            self.tr(
                "Open Settings → CLI to browse for the executable, or switch to another CLI, Direct API Key, or offline Ollama."
            ),
            box,
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {u['muted']}; font-size: 11px; background: transparent; border: none;"
        )
        lay.addWidget(hint)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn = QPushButton(self.tr("Open Settings → CLI"), box)
        btn.setObjectName("AigisOpenCliSettingsBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton#AigisOpenCliSettingsBtn {{ background-color: {u['accent']}; "
            f"color: #FFFFFF; border: none; border-radius: 6px; padding: 5px 12px; "
            f"font-size: 11px; font-weight: 600; }}"
            f"QPushButton#AigisOpenCliSettingsBtn:hover {{ background-color: {u['accent_hover']}; }}"
        )
        btn.clicked.connect(lambda _=False: self.settingsTabRequested.emit(1))
        btn_row.addWidget(btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        self._append_card(box)

    def _on_error(self, message: str) -> None:
        self._stop_activity()
        self._finalize_steps_group(collapse=True)
        self._current_assistant_card = None
        clean_err = to_plain_text(str(message or ""))
        self._last_error_text = clean_err
        self._append_card(
            MessageCard(
                "system",
                message,
                self.feed_container,
                is_error=True,
            )
        )
        if self._is_cli_not_found_error(message):
            self._append_cli_error_action_card()
        self._notify_user(
            self.tr("AIGIS error"),
            clean_err or self.tr("An error occurred while processing your request."),
            kind="error",
        )
