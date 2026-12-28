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
from qgis.PyQt.QtGui import QColor, QDesktopServices, QImage, QPixmap, QTextCharFormat, QTextCursor
from qgis.PyQt.QtWidgets import (
    QAction,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from qgis.core import QgsProject, QgsWkbTypes
from qgis.gui import QgsDockWidget

from ..agent.prompts import DEFAULT_SYSTEM_PROMPT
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
from ..storage.skills import SkillInfo, build_skill_injection_block, discover_skills
from ..tools.core_mutate import copy_and_load_file
from ..utils.sanitize import to_plain_text
from .bug_report import build_issue_url, collect_debug_info
from .composer_widgets import (
    ContextRingButton,
    ContextWindowPopup,
    MENTION_META_PROP,
    MENTION_OBJECT_TYPE,
    MentionTextObject,
    ModelEffortButton,
    OBJECT_REPLACEMENT_CHAR,
    clean_model_family_name,
    format_mention_token,
    format_model_effort_parts,
    make_mention_char_format,
    normalize_mention_type,
    resolve_provider_icon_name,
)
from .icons import brand_emblem_pixmap, brand_pixmap, svg_icon, svg_pixmap
from .image_card import ImagePreviewCard
from .image_preview_dialog import ClickableLabel, ImagePreviewDialog
from .message_card import MessageCard
from .native_notify import notifications_enabled, send_native_notification
from .permission_card import PermissionCard, classify_risk_tier
from .step_card import StepCard, TurnStepsGroup
from .theme import (
    card_colors,
    dock_stylesheet,
    is_dark,
    mention_colors,
    menu_stylesheet,
    perm_mode_colors,
    ui_font,
)
from .welcome_canvas import WelcomeCanvas

SUPPORTED_VECTOR_EXTENSIONS = frozenset(
    {".shp", ".gpkg", ".geojson", ".json", ".kml", ".gml", ".fgb"}
)
SUPPORTED_RASTER_EXTENSIONS = frozenset(
    {".tif", ".tiff", ".img", ".asc", ".vrt", ".nc"}
)
SUPPORTED_TABULAR_EXTENSIONS = frozenset(
    {".csv", ".tsv", ".xlsx", ".ods", ".dbf"}
)
SUPPORTED_GEO_EXTENSIONS = (
    SUPPORTED_VECTOR_EXTENSIONS
    | SUPPORTED_RASTER_EXTENSIONS
    | SUPPORTED_TABULAR_EXTENSIONS
)
SUPPORTED_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
)
SUPPORTED_DROP_EXTENSIONS = SUPPORTED_GEO_EXTENSIONS | SUPPORTED_IMAGE_EXTENSIONS

DEFAULT_GIS_SKILLS: tuple[dict, ...] = (
    {"id": "skill:inspect-layers", "name": "inspect-layers", "entity_type": "skill", "trigger": "/"},
    {"id": "skill:buffer-qa", "name": "buffer-qa", "entity_type": "skill", "trigger": "/"},
    {"id": "skill:crs-check", "name": "crs-check", "entity_type": "skill", "trigger": "/"},
    {"id": "skill:style-map", "name": "style-map", "entity_type": "skill", "trigger": "/"},
    {"id": "skill:layout-a3", "name": "layout-a3", "entity_type": "skill", "trigger": "/"},
)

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


_MENTION_TRIGGER_RE = re.compile(f"@([^{OBJECT_REPLACEMENT_CHAR}\\s@]*)$")
_LIVE_MENTION_HANDLERS: list[MentionTextObject] = []
_SKILL_TRIGGER_RE = re.compile(f"(?:^|\\s)/([^{OBJECT_REPLACEMENT_CHAR}\\s/]*)$")
_MENTION_TOKEN_RE = re.compile(r'@"([^"]+)"|@([^\s@]+)|/"([^"]+)"|(?:^|\s)/([^\s/]+)')


def detect_layer_mention_type(item) -> str:
    """Classify a layer or candidate object into one of the 6 mention entity types."""
    if isinstance(item, dict):
        raw_t = (
            item.get("entity_type")
            or item.get("type")
            or item.get("geometry")
            or ""
        )
        if raw_t:
            return normalize_mention_type(str(raw_t))
        nm = str(item.get("name") or "").lower()
        if nm.endswith(tuple(SUPPORTED_RASTER_EXTENSIONS)):
            return "raster"
        return "layer"
    if isinstance(item, (tuple, list)):
        if len(item) >= 4 and item[3]:
            return normalize_mention_type(str(item[3]))
        return "layer"

    try:
        ltype = item.type() if callable(getattr(item, "type", None)) else getattr(item, "type", None)
        ltype_int = int(getattr(ltype, "value", ltype)) if ltype is not None else -1
        if ltype_int == 1 or item.__class__.__name__ == "QgsRasterLayer":
            return "raster"
    except Exception:
        if item.__class__.__name__ == "QgsRasterLayer":
            return "raster"

    if hasattr(item, "geometryType") and callable(item.geometryType):
        try:
            gtype = item.geometryType()
            if gtype == QgsWkbTypes.GeometryType.PointGeometry or int(getattr(gtype, "value", gtype)) == 0:
                return "point"
            if gtype == QgsWkbTypes.GeometryType.LineGeometry or int(getattr(gtype, "value", gtype)) == 1:
                return "line"
            if gtype == QgsWkbTypes.GeometryType.PolygonGeometry or int(getattr(gtype, "value", gtype)) == 2:
                return "polygon"
        except Exception:
            pass
    return "layer"


def build_mention_candidates(
    layers,
    active_layer_id: Optional[str] = None,
    query: str = "",
    skills: Optional[list] = None,
    trigger: str = "@",
) -> list[dict]:
    """Return sorted layer or skill mention entries matching *query*, active layer first."""
    q = (query or "").strip().lower()
    active_id = str(active_layer_id or "").strip()
    trig = "/" if trigger == "/" else "@"
    out: list[dict] = []

    if trig == "/":
        skill_source = skills if skills is not None else DEFAULT_GIS_SKILLS
        for sk in skill_source or ():
            if isinstance(sk, dict):
                sid = str(sk.get("id") or sk.get("name") or "")
                sname = str(sk.get("name") or "").lstrip("/")
                sdesc = str(sk.get("description") or "")
                ssrc = str(sk.get("source") or "Built-in")
            elif hasattr(sk, "name") and hasattr(sk, "source"):
                sname = str(getattr(sk, "name") or "").lstrip("/")
                sid = str(getattr(sk, "id", "") or f"skill:{sname}")
                sdesc = str(getattr(sk, "description", "") or "")
                ssrc = str(getattr(sk, "source", "Built-in") or "Built-in")
            else:
                sname = str(sk or "").strip().lstrip("/")
                sid = f"skill:{sname}"
                sdesc = ""
                ssrc = "Built-in"
            if not sname:
                continue
            if q and q not in sname.lower() and q not in sdesc.lower():
                continue
            out.append(
                {
                    "id": sid or f"skill:{sname}",
                    "name": sname,
                    "description": sdesc,
                    "source": ssrc,
                    "active": False,
                    "selected": 0,
                    "entity_type": "skill",
                    "trigger": "/",
                }
            )
        out.sort(key=lambda e: e["name"].lower())
        return out

    for item in layers or ():
        if isinstance(item, dict):
            lid = str(item.get("id") or "")
            name = str(item.get("name") or "")
            selected = int(item.get("selected") or 0)
            trig_item = str(item.get("trigger") or "@")
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            lid = str(item[0] or "")
            name = str(item[1] or "")
            selected = int(item[2]) if len(item) >= 3 else 0
            trig_item = "@"
        else:
            lid = str(item.id() if hasattr(item, "id") else "")
            name = str(item.name() if hasattr(item, "name") else "")
            try:
                selected = int(item.selectedFeatureCount()) if hasattr(item, "selectedFeatureCount") else 0
            except Exception:
                selected = 0
            trig_item = "@"
        if not name:
            continue
        if q and q not in name.lower():
            continue
        etype = detect_layer_mention_type(item)
        out.append(
            {
                "id": lid or name,
                "name": name,
                "active": bool(active_id and lid == active_id),
                "selected": max(0, selected),
                "entity_type": etype,
                "trigger": "/" if etype == "skill" and trig_item == "/" else "@",
            }
        )

    for sk in skills or ():
        if isinstance(sk, dict):
            sname = str(sk.get("name") or "").lstrip("/")
            sid = str(sk.get("id") or f"skill:{sname}")
        else:
            sname = str(sk or "").strip().lstrip("/")
            sid = f"skill:{sname}"
        if sname and (not q or q in sname.lower()):
            out.append(
                {
                    "id": sid,
                    "name": sname,
                    "active": False,
                    "selected": 0,
                    "entity_type": "skill",
                    "trigger": "/",
                }
            )

    out.sort(key=lambda e: (e["entity_type"] == "skill", not e["active"], e["name"].lower()))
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
    """Group flat model entries into cleaned family -> effort items without 'Gemini 4'."""
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for item in models or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        mname = clean_model_family_name(str(item.get("name") or mid).strip())
        if not mid:
            continue
        m = _EFFORT_RE.match(mname)
        if m:
            family = clean_model_family_name(m.group(1).strip())
            effort = m.group(2).strip()
            if effort.lower() in ("xhigh", "extra"):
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


class _AttachMenuRow(QFrame):
    """Two-column attach menu row: crisp SVG icon + category label on left, muted extensions on right."""

    clicked = pyqtSignal(str)

    def __init__(self, category: dict, dark: bool, parent=None):
        super().__init__(parent)
        self.category_id = str(category.get("id") or "")
        self._dark = bool(dark)
        self._highlighted = False
        self.setObjectName("AigisAttachMenuRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(236)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 10, 6)
        lay.setSpacing(8)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(15, 15)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_label)

        self.title_label = QLabel(str(category.get("label") or ""), self)
        self.title_label.setFont(ui_font(11, bold=False))
        lay.addWidget(self.title_label)

        lay.addStretch(1)

        self.ext_label = QLabel(str(category.get("hint") or ""), self)
        self.ext_label.setFont(ui_font(10, bold=False))
        self.ext_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        lay.addWidget(self.ext_label)

        self._icon_name = str(category.get("icon") or "attach")
        self._apply_visual_state()

    def set_highlighted(self, highlighted: bool) -> None:
        flag = bool(highlighted)
        if self._highlighted != flag:
            self._highlighted = flag
            self._apply_visual_state()

    def _apply_visual_state(self) -> None:
        u = card_colors(self._dark)["ui"]
        bg = u["ghost_hover"] if self._highlighted else "transparent"
        self.setStyleSheet(
            f"QFrame#AigisAttachMenuRow {{ background-color: {bg}; border: none; border-radius: 6px; }}"
        )
        self.icon_label.setPixmap(svg_pixmap(self._icon_name, u["text"], size=14))
        self.icon_label.setStyleSheet("background: transparent; border: none;")
        self.title_label.setStyleSheet(
            f"color: {u['text']}; font-size: 11.5px; font-weight: 500; background: transparent; border: none;"
        )
        self.ext_label.setStyleSheet(
            f"color: {u['muted']}; font-size: 10.5px; background: transparent; border: none;"
        )

    def enterEvent(self, event) -> None:
        self.set_highlighted(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.set_highlighted(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.category_id)
        super().mouseReleaseEvent(event)


class _SkillCandidateRow(QFrame):
    """Slash-popup row showing icon, /skill-name, 1-line elided description, and source badge."""

    def __init__(self, cand: dict, dark: bool, source_label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisSkillCandidateRow")
        self.setStyleSheet("background: transparent; border: none;")
        m_col = mention_colors(dark)["skill"]
        u = card_colors(dark)["ui"]

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(8)

        ic = QLabel(self)
        ic.setFixedSize(14, 14)
        ic.setPixmap(svg_pixmap("mention_skill", m_col["fg"], size=14))
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(1)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        name_lbl = QLabel(f"/{cand.get('name', '')}", self)
        name_lbl.setStyleSheet(
            f"font-weight: 700; font-size: 11.5px; color: {u['text']}; background: transparent; border: none;"
        )
        top.addWidget(name_lbl)
        top.addStretch(1)

        badge = QLabel(source_label, self)
        badge.setStyleSheet(
            f"font-size: 9.5px; font-weight: 600; color: {m_col['fg']}; "
            f"background-color: {m_col['bg']}; border: 1px solid {m_col['border']}; "
            "border-radius: 3px; padding: 1px 5px;"
        )
        top.addWidget(badge)
        mid.addLayout(top)

        raw_desc = str(cand.get("description") or "").strip()
        desc_lbl = QLabel(self)
        desc_lbl.setMinimumWidth(0)
        desc_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        desc_lbl.setStyleSheet(
            f"font-size: 10.5px; color: {u['muted']}; background: transparent; border: none;"
        )
        elided = desc_lbl.fontMetrics().elidedText(
            raw_desc, Qt.TextElideMode.ElideRight, 240
        ) if raw_desc else ""
        desc_lbl.setText(elided)
        desc_lbl.setVisible(bool(elided))
        mid.addWidget(desc_lbl)
        lay.addLayout(mid, 1)


class ComposerInput(QTextEdit):
    """Multi-line composer input with atomic colored mention callouts, clipboard paste, and file drops."""

    imagePasted = pyqtSignal(str)
    filesPasted = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptRichText(False)
        ed_font = ui_font(12, bold=False)
        self.setFont(ed_font)
        self.document().setDefaultFont(ed_font)
        doc_layout = self.document().documentLayout()
        # Keep handler alive across Qt DeferredDelete cycles so C++ QAbstractTextDocumentLayout never sees a freed wrapper.
        self._mention_handler = MentionTextObject(self, layout_parent=QApplication.instance())
        _LIVE_MENTION_HANDLERS.append(self._mention_handler)
        if doc_layout is not None:
            doc_layout.registerHandler(MENTION_OBJECT_TYPE, self._mention_handler)

    def document_plain_text(self) -> str:
        """Return raw QTextDocument characters (1:1 with cursor positions; chips are U+FFFC)."""
        return super().toPlainText()

    def mentions(self) -> list[dict]:
        """Return ordered metadata dicts for all atomic mention callouts in the input."""
        items: list[dict] = []
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    fmt = frag.charFormat()
                    if fmt.objectType() == MENTION_OBJECT_TYPE:
                        meta = fmt.property(MENTION_META_PROP)
                        if isinstance(meta, dict):
                            for ch in frag.text():
                                if ch == OBJECT_REPLACEMENT_CHAR:
                                    items.append(dict(meta))
                it += 1
            block = block.next()
        return items

    def serialize(self) -> dict:
        """Serialize input content into structured {'text': str, 'mentions': list[dict]}."""
        mentions_out: list[dict] = []
        lines: list[str] = []
        block = self.document().begin()
        while block.isValid():
            parts: list[str] = []
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    fmt = frag.charFormat()
                    txt = frag.text()
                    if fmt.objectType() == MENTION_OBJECT_TYPE:
                        meta = fmt.property(MENTION_META_PROP)
                        meta_dict = dict(meta) if isinstance(meta, dict) else {}
                        token = format_mention_token(meta_dict)
                        for ch in txt:
                            if ch == OBJECT_REPLACEMENT_CHAR:
                                if meta_dict:
                                    mentions_out.append(dict(meta_dict))
                                parts.append(token)
                            else:
                                parts.append(ch)
                    else:
                        parts.append(txt.replace(OBJECT_REPLACEMENT_CHAR, ""))
                it += 1
            lines.append("".join(parts))
            block = block.next()
        return {"text": "\n".join(lines), "mentions": mentions_out}

    def toPlainText(self) -> str:
        """Return prompt text with atomic mentions serialized as safe quoted tokens."""
        return self.serialize()["text"]

    def insert_mention(
        self,
        cand: dict,
        replace_range: Optional[tuple[int, int]] = None,
        trailing_space: bool = True,
    ) -> dict:
        """Insert an atomic colored mention callout at cursor or *replace_range*."""
        etype = normalize_mention_type(str(cand.get("entity_type") or "layer"))
        default_trig = "/" if etype == "skill" else "@"
        meta = {
            "trigger": str(cand.get("trigger") or default_trig),
            "entity_type": etype,
            "id": str(cand.get("id") or cand.get("name") or ""),
            "name": str(cand.get("name") or "").strip(),
        }
        fmt = make_mention_char_format(meta)
        plain_fmt = QTextCharFormat()

        cursor = self.textCursor()
        cursor.beginEditBlock()
        if replace_range is not None:
            start, end = replace_range
            cursor.setPosition(max(0, int(start)))
            cursor.setPosition(max(0, int(end)), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(OBJECT_REPLACEMENT_CHAR, fmt)
        cursor.setCharFormat(plain_fmt)
        if trailing_space:
            cursor.insertText(" ", plain_fmt)
        cursor.endEditBlock()
        self.setCurrentCharFormat(plain_fmt)
        self.setTextCursor(cursor)
        self.viewport().update()
        return meta

    def keyPressEvent(self, event) -> None:
        key = event.key()
        cursor = self.textCursor()
        if not cursor.hasSelection():
            pos = cursor.position()
            raw_doc = super().toPlainText()
            if key == Qt.Key.Key_Backspace and 0 < pos <= len(raw_doc):
                if raw_doc[pos - 1] == OBJECT_REPLACEMENT_CHAR:
                    cursor.beginEditBlock()
                    cursor.setPosition(pos - 1, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
                    cursor.setCharFormat(QTextCharFormat())
                    cursor.endEditBlock()
                    self.setCurrentCharFormat(QTextCharFormat())
                    self.setTextCursor(cursor)
                    event.accept()
                    return
            if key == Qt.Key.Key_Delete and 0 <= pos < len(raw_doc):
                if raw_doc[pos] == OBJECT_REPLACEMENT_CHAR:
                    cursor.beginEditBlock()
                    cursor.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
                    cursor.setCharFormat(QTextCharFormat())
                    cursor.endEditBlock()
                    self.setCurrentCharFormat(QTextCharFormat())
                    self.setTextCursor(cursor)
                    event.accept()
                    return
        if cursor.charFormat().objectType() == MENTION_OBJECT_TYPE and event.text():
            self.setCurrentCharFormat(QTextCharFormat())
        super().keyPressEvent(event)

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

        if source.hasText():
            self.setCurrentCharFormat(QTextCharFormat())
            self.insertPlainText(source.text())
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
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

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
        self._compact_composer = False
        self._ultra_compact_composer = False
        self._quota_usage_text: Optional[str] = None
        self._custom_skills: Optional[list] = None
        self._last_skill_tokens = 0

        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(350)
        self._activity_timer.timeout.connect(self._tick_activity)

        self._header_badge_timer = QTimer(self)
        self._header_badge_timer.setSingleShot(True)
        self._header_badge_timer.timeout.connect(self._clear_header_badge)

        container = QWidget(self)
        container.setObjectName("AigisDockContainer")
        container.setMinimumWidth(0)
        container.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._container = container
        root = QVBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Single-row modern header
        self.header_frame = QFrame(container)
        self.header_frame.setObjectName("AigisHeader")
        self.header_frame.setMinimumWidth(0)
        self.header_frame.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(8, 6, 8, 6)
        header_layout.setSpacing(3)
        self._header_layout = header_layout

        self.brand_icon = QLabel(self.header_frame)
        self.brand_icon.setFixedSize(18, 18)
        header_layout.addWidget(self.brand_icon)

        self.brand_label = QLabel("AIGIS", self.header_frame)
        self.brand_label.setObjectName("AigisBrandLabel")
        header_layout.addWidget(self.brand_label)

        self.status_label = QLabel(self.tr("● Ready"), self.header_frame)
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
        )
        header_layout.addWidget(self.status_label)

        self.header_notice_badge = QLabel("", self.header_frame)
        self.header_notice_badge.setObjectName("AigisHeaderNoticeBadge")
        self.header_notice_badge.setMinimumWidth(0)
        self.header_notice_badge.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.header_notice_badge.setVisible(False)
        header_layout.addWidget(self.header_notice_badge)
        header_layout.addStretch(1)

        self.undo_button = QPushButton("", self.header_frame)
        self.undo_button.setProperty("ghost", True)
        self.undo_button.setMinimumSize(26, 26)
        self.undo_button.setFixedHeight(26)
        self.undo_button.setIconSize(QSize(15, 15))
        self.undo_button.setEnabled(False)
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.setToolTip(self.tr("Undo all actions in the latest task"))
        self.undo_button.clicked.connect(self._on_undo_clicked)
        header_layout.addWidget(self.undo_button)

        self.new_chat_button = QPushButton("", self.header_frame)
        self.new_chat_button.setProperty("ghost", True)
        self.new_chat_button.setFixedSize(26, 26)
        self.new_chat_button.setIconSize(QSize(15, 15))
        self.new_chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_chat_button.setToolTip(self.tr("New Chat"))
        self.new_chat_button.clicked.connect(self._on_new_chat)
        header_layout.addWidget(self.new_chat_button)

        self.history_button = QPushButton("", self.header_frame)
        self.history_button.setProperty("ghost", True)
        self.history_button.setFixedSize(26, 26)
        self.history_button.setIconSize(QSize(15, 15))
        self.history_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.history_button.setToolTip(self.tr("History"))
        self.history_button.clicked.connect(self.historyRequested.emit)
        header_layout.addWidget(self.history_button)

        self.reconnect_button = QPushButton("", self.header_frame)
        self.reconnect_button.setProperty("ghost", True)
        self.reconnect_button.setFixedSize(26, 26)
        self.reconnect_button.setIconSize(QSize(15, 15))
        self.reconnect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reconnect_button.setToolTip(self.tr("Reconnect"))
        self.reconnect_button.clicked.connect(self._on_reconnect)
        header_layout.addWidget(self.reconnect_button)

        self.bug_button = QPushButton("", self.header_frame)
        self.bug_button.setProperty("ghost", True)
        self.bug_button.setFixedSize(26, 26)
        self.bug_button.setIconSize(QSize(15, 15))
        self.bug_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bug_button.setToolTip(self.tr("Report a bug"))
        self.bug_button.clicked.connect(self._on_bug_clicked)
        header_layout.addWidget(self.bug_button)

        self.settings_button = QPushButton("", self.header_frame)
        self.settings_button.setProperty("ghost", True)
        self.settings_button.setFixedSize(26, 26)
        self.settings_button.setIconSize(QSize(15, 15))
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setToolTip(self.tr("Settings"))
        self.settings_button.clicked.connect(self.settingsRequested.emit)
        header_layout.addWidget(self.settings_button)

        root.addWidget(self.header_frame)

        # Body wrapper
        body = QWidget(container)
        body.setMinimumWidth(0)
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._body_widget = body
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self._body_layout = body_layout

        # Scrollable chat feed
        self.scroll_area = QScrollArea(body)
        self.scroll_area.setObjectName("AigisFeedScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMinimumWidth(0)
        self.scroll_area.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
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

        # Floating Jump-to-Latest overlay pill positioned cleanly above activity/composer bar
        self.jump_bottom_button = QPushButton(self.tr("Latest"), body)
        self.jump_bottom_button.setObjectName("AigisJumpBtn")
        self.jump_bottom_button.setIconSize(QSize(13, 13))
        self.jump_bottom_button.setProperty("unread", "false")
        self.jump_bottom_button.setToolTip(self.tr("Scroll to latest message"))
        self.jump_bottom_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump_bottom_button.setVisible(False)
        jump_shadow = QGraphicsDropShadowEffect(self.jump_bottom_button)
        jump_shadow.setBlurRadius(10)
        jump_shadow.setOffset(0, 2)
        jump_shadow.setColor(QColor(0, 0, 0, 48))
        self.jump_bottom_button.setGraphicsEffect(jump_shadow)
        self.jump_bottom_button.clicked.connect(self._jump_to_latest)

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
        self.activity_icon = QLabel(self.activity_pill)
        self.activity_icon.setFixedSize(13, 13)
        self.activity_icon.setStyleSheet("border: none; background: transparent;")
        pill_layout.addWidget(self.activity_icon)
        self.activity_label = QLabel("", self.activity_pill)
        self.activity_label.setMinimumWidth(0)
        pill_layout.addWidget(self.activity_label)
        act_layout.addWidget(self.activity_pill)
        act_layout.addStretch(1)
        self.activity_bar.setVisible(False)
        self._bottom_dock_layout = QVBoxLayout()
        self._bottom_dock_layout.setContentsMargins(10, 6, 10, 10)
        self._bottom_dock_layout.setSpacing(6)
        self._bottom_dock_layout.addWidget(self.activity_bar)

        # Unified rounded composer card with single-row action bar
        self.composer_frame = QFrame(body)
        self.composer_frame.setObjectName("AigisComposer")
        self.composer_frame.setMinimumWidth(0)
        self.composer_frame.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum
        )
        self.composer_frame.setProperty("focused", "false")
        comp_layout = QVBoxLayout(self.composer_frame)
        comp_layout.setContentsMargins(10, 8, 8, 8)
        comp_layout.setSpacing(6)
        self._comp_layout = comp_layout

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
        self.quote_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self.input.setMinimumWidth(0)
        self.input.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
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
        self.scroll_area.installEventFilter(self)
        body.installEventFilter(self)
        comp_layout.addWidget(self.input)

        comp_footer = QHBoxLayout()
        comp_footer.setContentsMargins(0, 0, 0, 0)
        comp_footer.setSpacing(5)
        self._comp_footer = comp_footer

        self.attach_button = QPushButton("", self.composer_frame)
        self.attach_button.setProperty("ghost", True)
        self.attach_button.setFixedSize(26, 26)
        self.attach_button.setIconSize(QSize(15, 15))
        self.attach_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_button.setToolTip(
            self.tr("Attach image or geospatial file")
        )
        self.attach_button.setAccessibleName(
            self.tr("Attach image or geospatial file")
        )
        self.attach_button.clicked.connect(self._on_attach_clicked)
        comp_footer.addWidget(self.attach_button)

        self.model_button = ModelEffortButton(self.composer_frame)
        self.model_button.setObjectName("AigisModelBtn")
        self.model_button.set_model_effort(self.tr("Auto"), f"· {self.tr('Default')}")
        self.model_button.setToolTip(self.tr("Select AI model & effort"))
        self.model_button.clicked.connect(self._on_model_button_clicked)
        comp_footer.addWidget(self.model_button)

        comp_footer.addStretch(1)

        self.permission_button = QPushButton(self.composer_frame)
        self.permission_button.setObjectName("AigisPermBtn")
        self.permission_button.setIconSize(QSize(13, 13))
        self.permission_button.setFixedHeight(26)
        self.permission_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.permission_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.permission_button.clicked.connect(self._on_permission_button_clicked)
        comp_footer.addWidget(self.permission_button)

        self.context_ring_button = ContextRingButton(self.composer_frame)
        self.context_ring_button.setAccessibleName(self.tr("Context Window"))
        self.context_ring_button.clicked.connect(self._on_context_ring_clicked)
        comp_footer.addWidget(self.context_ring_button)

        # Hidden combo retained for compatibility with scripts/tests
        self.model_combo = QComboBox(self.composer_frame)
        self.model_combo.setVisible(False)
        self.model_combo.addItem(self.tr("Default model"), "")
        self.model_combo.activated.connect(self._on_model_selected)

        self.stop_button = QPushButton("", self.composer_frame)
        self.stop_button.setObjectName("AigisStopBtn")
        self.stop_button.setFixedSize(28, 28)
        self.stop_button.setIconSize(QSize(13, 13))
        self.stop_button.setToolTip(self.tr("Stop current AI response (Esc)"))
        self.stop_button.setAccessibleName(self.tr("Stop current AI response (Esc)"))
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setEnabled(False)
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self._on_stop_clicked)
        comp_footer.addWidget(self.stop_button)

        self.send_button = QPushButton("", self.composer_frame)
        self.send_button.setObjectName("AigisSendBtn")
        self.send_button.setFixedSize(28, 28)
        self.send_button.setIconSize(QSize(14, 14))
        self.send_button.setProperty("hasText", "false")
        self.send_button.setToolTip(self.tr("Send message (Enter)"))
        self.send_button.setAccessibleName(self.tr("Send message (Enter)"))
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setEnabled(True)
        self.send_button.clicked.connect(self._on_send_clicked)
        comp_footer.addWidget(self.send_button)

        comp_layout.addLayout(comp_footer)
        self._bottom_dock_layout.addWidget(self.composer_frame)
        body_layout.addLayout(self._bottom_dock_layout)

        # Context Window breakdown popover anchored to context_ring_button
        self.context_popup = ContextWindowPopup(
            self, on_compact=self._on_compact_clicked_from_popup
        )
        self.usage_label = self.context_popup.usage_label
        self.compact_button = self.context_popup.compact_button

        root.addWidget(body, 1)

        self.mention_popup = QListWidget(container)
        self.mention_popup.setObjectName("AigisMentionPopup")
        self.mention_popup.setIconSize(QSize(14, 14))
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
        self._apply_responsive_composer(self.width())
        self._reposition_jump_button()
        self._sync_input_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_composer(self.width())
        self._reposition_jump_button()
        self._sync_input_height()
        if self.mention_popup.isVisible():
            self._position_mention_popup()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 120)

    def _apply_feed_margins(self, bottom_pad: int = 2) -> None:
        if self._welcome_widget is not None:
            self.feed_layout.setContentsMargins(0, 0, 0, 0)
            self.feed_layout.setSpacing(0)
            return
        hm = 4 if self._ultra_compact_composer else (6 if self._compact_composer else 10)
        tm = 4 if self._ultra_compact_composer else (6 if self._compact_composer else 8)
        self.feed_layout.setContentsMargins(hm, tm, hm, bottom_pad)
        self.feed_layout.setSpacing(6)

    def _apply_responsive_composer(self, width: int) -> None:
        """Reflow composer action bar smoothly across >=300 px, 280 px, and <255 px narrow widths."""
        w = int(width)
        compact = 0 < w <= 300
        ultra = 0 < w < 255
        if compact == self._compact_composer and ultra == self._ultra_compact_composer:
            return
        self._compact_composer = compact
        self._ultra_compact_composer = ultra
        self.status_label.setVisible(not compact)
        if ultra:
            self._header_layout.setContentsMargins(4, 4, 4, 4)
            self._header_layout.setSpacing(0)
            self._bottom_dock_layout.setContentsMargins(4, 4, 4, 6)
            self._comp_layout.setContentsMargins(6, 5, 5, 5)
            self._comp_footer.setSpacing(3)
            self.attach_button.setFixedSize(22, 22)
        elif compact:
            self._header_layout.setContentsMargins(6, 5, 4, 5)
            self._header_layout.setSpacing(1)
            self._bottom_dock_layout.setContentsMargins(6, 5, 6, 8)
            self._comp_layout.setContentsMargins(7, 6, 6, 6)
            self._comp_footer.setSpacing(4)
            self.attach_button.setFixedSize(24, 24)
        else:
            self._header_layout.setContentsMargins(8, 6, 8, 6)
            self._header_layout.setSpacing(3)
            self._bottom_dock_layout.setContentsMargins(10, 6, 10, 10)
            self._comp_layout.setContentsMargins(10, 8, 8, 8)
            self._comp_footer.setSpacing(5)
            self.attach_button.setFixedSize(26, 26)
        btn_sz = 22 if compact else 26
        self.undo_button.setMinimumSize(btn_sz, btn_sz)
        self.undo_button.setFixedHeight(btn_sz)
        for hbtn in (
            self.new_chat_button,
            self.history_button,
            self.reconnect_button,
            self.bug_button,
            self.settings_button,
        ):
            hbtn.setFixedSize(btn_sz, btn_sz)
        for hbtn in (
            self.undo_button,
            self.new_chat_button,
            self.history_button,
            self.reconnect_button,
            self.bug_button,
            self.settings_button,
        ):
            hbtn.setProperty("compact", "true" if compact else "false")
            st = hbtn.style()
            if st is not None:
                st.unpolish(hbtn)
                st.polish(hbtn)
        self.permission_button.setProperty("compact", "true" if compact else "false")
        pst = self.permission_button.style()
        if pst is not None:
            pst.unpolish(self.permission_button)
            pst.polish(self.permission_button)
        self._apply_feed_margins()
        self.model_button.set_compact(compact)
        self._update_model_button_label()
        self._sync_permission_button()

    def _sync_send_button_state(self) -> None:
        has_payload = bool(self.input.toPlainText().strip()) or bool(
            self._staged_attachments
        )
        has_text = "true" if has_payload else "false"
        u = card_colors(is_dark(self))["ui"]
        icon_color = u["on_accent"] if has_payload else u["text"]
        self.send_button.setIcon(svg_icon("send", icon_color, size=14))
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
        vp_w = self.input.viewport().width() if self.input.viewport() is not None else 0
        eff_w = vp_w if vp_w > 24 else max(80, (self.input.width() or 220) - 8)
        avail_w = max(80, eff_w - int(doc.documentMargin() * 2) - 8)
        fm = self.input.fontMetrics()

        raw_doc = self.input.document_plain_text()
        if not raw_doc:
            visual_lines = 1
            if self.input.placeholderText():
                ph_w = fm.horizontalAdvance(self.input.placeholderText())
                if ph_w > avail_w:
                    visual_lines = min(2, max(1, int(math.ceil(ph_w / float(avail_w)))))
            if visual_lines <= 1:
                target = 34
            else:
                line_h = max(16, fm.lineSpacing())
                pad = int(doc.documentMargin() * 2) + 8
                target = max(34, min(130, visual_lines * line_h + pad))
        else:
            doc.setTextWidth(float(eff_w))
            doc_layout = doc.documentLayout()
            doc_h = doc_layout.documentSize().height() if doc_layout is not None else 0.0
            single_max = fm.lineSpacing() + doc.documentMargin() * 2 + 6
            if doc_h <= single_max and "\n" not in raw_doc:
                # Fallback estimate when offscreen viewport width is not yet laid out
                est_w = fm.horizontalAdvance(self.input.toPlainText())
                if est_w > avail_w:
                    est_lines = max(2, int(math.ceil(est_w / float(avail_w))))
                    target = max(34, min(130, est_lines * max(16, fm.lineSpacing()) + int(doc.documentMargin() * 2) + 8))
                else:
                    target = 34
            else:
                target = max(34, min(130, int(math.ceil(doc_h)) + 6))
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
        self.attach_button.setAccessibleName(self.tr("Attach image or geospatial file"))
        self.model_button.setToolTip(self.tr("Select AI model & effort"))
        self.context_ring_button.setAccessibleName(self.tr("Context Window"))
        self.stop_button.setToolTip(self.tr("Stop current AI response (Esc)"))
        self.stop_button.setAccessibleName(self.tr("Stop current AI response (Esc)"))
        self.send_button.setToolTip(self.tr("Send message (Enter)"))
        self.send_button.setAccessibleName(self.tr("Send message (Enter)"))
        self.jump_bottom_button.setToolTip(self.tr("Scroll to latest message"))
        self._update_model_button_label()
        self.context_popup.retranslate_ui()
        self._sync_permission_button()
        self._refresh_usage_label()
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
                    btn.setText(chips[idx][0])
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
        self.stop_button.setIcon(svg_icon("stop", "#FFFFFF", size=13))
        self._sync_send_button_state()
        self.activity_icon.setPixmap(svg_pixmap("step_run", u["accent"], size=13))
        self.status_label.setStyleSheet(
            f"color: {u['muted']}; font-size: 11px; border: none;"
        )
        self._refresh_usage_label()
        self.activity_label.setStyleSheet(
            f"color: {u['accent']}; font-size: 11px; font-weight: 600; border: none; background: transparent;"
        )
        self.quote_label.setStyleSheet(
            f"color: {u['muted']}; font-size: 11px; border: none; background: transparent;"
        )
        self._sync_permission_button()
        self.model_button.update()
        self.context_ring_button.update()
        ed_font = ui_font(12, bold=False)
        self.input.setFont(ed_font)
        self.input.document().setDefaultFont(ed_font)
        self.input.viewport().update()
        self._rebuild_attachment_strip()

        if isinstance(self._welcome_widget, WelcomeCanvas):
            self._welcome_widget.set_animation_mode(load_config().welcome_animation)
            self._welcome_widget.update()
            for lbl in self._welcome_widget.findChildren(QLabel):
                if lbl.objectName() == "AigisWelcomeIcon":
                    lbl.setPixmap(brand_emblem_pixmap(56))
                elif lbl.objectName() == "AigisWelcomeTitle":
                    lbl.setText(self._welcome_title_html(dark))
                    lbl.setStyleSheet(
                        f"color: {u['text']}; font-size: 22px; font-weight: 700; "
                        "background: transparent; border: none;"
                    )
                elif lbl.objectName() == "AigisWelcomeSubtitle":
                    lbl.setStyleSheet(
                        f"color: {u.get('secondary', u['muted'])}; font-size: 13px; "
                        "background: transparent; border: none;"
                    )
            bar = self._welcome_widget.findChild(QFrame, "AigisWelcomeAccentBar")
            if bar is not None:
                bar.setStyleSheet(
                    f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                    f"stop:0 {u['accent']}, stop:1 {u['link']}); "
                    "border: none; border-radius: 2px;"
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
            lbl = self.tr("Review") if self._compact_composer else self.tr("Request Review")
            return (
                lbl,
                self.tr("Request Review: Ask before every tool, edit, and script."),
                "perm_review",
            )
        if m == "auto":
            return (
                self.tr("Auto"),
                self.tr(
                    "Auto: Run read tools and reversible project edits automatically; ask before scripts and permanent file deletion."
                ),
                "perm_auto",
            )
        if m == "turbo":
            return (
                self.tr("Turbo"),
                self.tr(
                    "Turbo: Run tools and non-destructive scripts automatically; always ask before permanent file deletion or system commands."
                ),
                "perm_turbo",
            )
        return (
            self.tr("Default"),
            self.tr(
                "Default: Run read tools automatically; ask before project edits, scripts, and file changes."
            ),
            "perm_default",
        )

    def _sync_permission_button(self) -> None:
        self._permission_mode = load_config().permission_mode
        mode_key = (self._permission_mode or "default").strip().lower()
        label, tip, icon_name = self._permission_mode_meta(mode_key)
        dark = is_dark(self)
        perm_colors = perm_mode_colors(dark)
        icon_color = perm_colors.get(mode_key, perm_colors["default"])["fg"]
        self.permission_button.setProperty("mode", mode_key)
        st = self.permission_button.style()
        if st is not None:
            st.unpolish(self.permission_button)
            st.polish(self.permission_button)
        self.permission_button.setIcon(svg_icon(icon_name, icon_color, size=13))
        if self._ultra_compact_composer:
            btn_text = ""
        elif self._compact_composer:
            btn_text = label
        else:
            btn_text = f"{label} ▾"
        self.permission_button.setText(btn_text)
        self.permission_button.setAccessibleName(label)
        self.permission_button.setToolTip(tip)
        self.permission_button.updateGeometry()

    def set_permission_mode(self, mode: str) -> None:
        """Persist quick permission mode and update the composer permission pill."""
        self._permission_mode = set_permission_mode(mode)
        self._sync_permission_button()

    def _on_permission_button_clicked(self) -> None:
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        perm_colors = perm_mode_colors(dark)
        menu = QMenu(self)
        menu.setStyleSheet(menu_stylesheet(dark))
        modes = [
            (
                "review",
                "perm_review",
                self.tr("Request Review"),
                self.tr("Ask before every tool, edit, and script."),
            ),
            (
                "default",
                "perm_default",
                self.tr("Default"),
                self.tr("Run read tools automatically; ask before project edits, scripts, and file changes."),
            ),
            (
                "auto",
                "perm_auto",
                self.tr("Auto"),
                self.tr("Run read tools and reversible project edits automatically; ask before scripts and permanent file deletion."),
            ),
            (
                "turbo",
                "perm_turbo",
                self.tr("Turbo"),
                self.tr("Run tools and non-destructive scripts automatically; always ask before permanent file deletion or system commands."),
            ),
        ]
        for mode_id, icon_name, title, desc in modes:
            ic_color = perm_colors["turbo"]["fg"] if mode_id == "turbo" else u["text"]
            act = QAction(svg_icon(icon_name, ic_color, 14), f"{title}: {desc}", menu)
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
        cfg = load_config()
        if not self._models_list:
            base = (
                cfg.byok_model.strip()
                if cfg.backend == "byok" and cfg.byok_model.strip()
                else ""
            )
        else:
            base = (
                self.model_combo.currentText()
                or self._current_model_id
                or ""
            ).strip()
        eff_name = ""
        if self._current_effort_id:
            cand_eff = self._effort_display_name(self._current_effort_id)
            if _EFFORT_RE.match(base) or self._effort_options or not base or base.lower() == "auto":
                eff_name = cand_eff

        is_auto_fallback = (not base) or base.lower() in ("auto", "default model")
        if is_auto_fallback:
            model_part = self.tr("Auto")
            if eff_name:
                effort_part = eff_name if self._compact_composer else f"· {eff_name}"
            else:
                def_lbl = self.tr("Default")
                effort_part = def_lbl if self._compact_composer else f"· {def_lbl}"
        else:
            model_part, effort_part = format_model_effort_parts(
                base, eff_name, compact=self._compact_composer
            )
        self.model_button.set_model_effort(model_part, effort_part)
        self.model_button.set_provider_icon(
            resolve_provider_icon_name(
                backend=cfg.backend,
                preset=cfg.acp_preset,
                provider=cfg.byok_provider,
                model_id=self._current_model_id or cfg.byok_model,
                model_name=base,
            )
        )

        service_info = self._connected_info or resolve_service_name(cfg)
        active_model_disp = (
            clean_model_family_name(base) if not is_auto_fallback else self.tr("Auto")
        )
        active_eff_disp = eff_name or (effort_part.lstrip("· ").strip() if effort_part else self.tr("Default"))
        tip_lines = [self.tr("Select AI model & effort")]
        if service_info:
            tip_lines.append(service_info)
        tip_lines.append(
            self.tr("Model: {0} · Effort: {1}").format(active_model_disp, active_eff_disp)
        )
        self.model_button.setToolTip("\n".join(tip_lines))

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
        cfg = load_config()
        u = card_colors(is_dark(self))["ui"]
        menu = QMenu(self)
        menu_qss = menu_stylesheet(is_dark(self))
        menu.setStyleSheet(menu_qss)
        grouped = group_models_by_effort(self._models_list)
        for family, entries in grouped:
            prov_ic = svg_icon(
                resolve_provider_icon_name(
                    backend=cfg.backend,
                    preset=cfg.acp_preset,
                    provider=cfg.byok_provider,
                    model_id=entries[0]["id"] if entries else "",
                    model_name=family,
                ),
                u["text"],
                14,
            )
            if len(entries) == 1 and not entries[0]["effort"]:
                entry = entries[0]
                act = QAction(prov_ic, entry["name"], menu)
                act.setCheckable(True)
                act.setChecked(entry["id"] == self._current_model_id)
                act.triggered.connect(
                    lambda _=False, mid=entry["id"]: self._select_model_id(mid)
                )
                menu.addAction(act)
            else:
                sub = menu.addMenu(prov_ic, family)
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
            f"QPushButton {{ background-color: {u['accent']}; color: {u['on_accent']}; border: none; "
            f"border-radius: 8px; padding: 6px 14px; font-size: 11.5px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {u['accent_hover']}; }}"
            f"QPushButton:focus {{ border: 2px solid {u['focus']}; }}"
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

    def _detect_active_mention_trigger(self) -> Optional[tuple[str, str, int, int]]:
        cursor = self.input.textCursor()
        pos = cursor.position()
        before = self.input.document_plain_text()[:pos]
        m_at = _MENTION_TRIGGER_RE.search(before)
        if m_at:
            return ("@", m_at.group(1), m_at.start(), pos)
        m_sk = _SKILL_TRIGGER_RE.search(before)
        if m_sk:
            slash_idx = before.rfind("/", m_sk.start(), pos)
            if slash_idx >= 0:
                return ("/", m_sk.group(1), slash_idx, pos)
        return None

    def _update_mention_popup(self) -> None:
        trig_info = self._detect_active_mention_trigger()
        if trig_info is None:
            self.mention_popup.setVisible(False)
            return

        trig, query, _start, _end = trig_info
        layers, active_id = self._loaded_layers_snapshot()
        if trig == "/":
            skill_source = (
                self._custom_skills
                if self._custom_skills is not None
                else discover_skills(custom_dirs=load_config().custom_skill_dirs)
            )
        else:
            skill_source = self._custom_skills
        candidates = build_mention_candidates(
            layers,
            active_id,
            query,
            skills=skill_source,
            trigger=trig,
        )
        if not candidates:
            self.mention_popup.setVisible(False)
            return

        dark = is_dark(self)
        m_colors = mention_colors(dark)
        self.mention_popup.clear()
        for cand in candidates[:20]:
            etype = normalize_mention_type(str(cand.get("entity_type") or "layer"))
            if etype == "skill" and trig == "/":
                item = QListWidgetItem(self.mention_popup)
                item.setData(Qt.ItemDataRole.UserRole, cand)
                src_txt = self.tr(str(cand.get("source") or "Built-in"))
                row_w = _SkillCandidateRow(cand, dark=dark, source_label=src_txt, parent=self.mention_popup)
                item.setSizeHint(QSize(0, 42 if cand.get("description") else 28))
                self.mention_popup.addItem(item)
                self.mention_popup.setItemWidget(item, row_w)
                continue
            label = f"/{cand['name']}" if etype == "skill" else str(cand["name"])
            tags: list[str] = []
            if cand.get("active"):
                tags.append(self.tr("active"))
            if int(cand.get("selected") or 0) > 0:
                tags.append(self.tr("{0} selected").format(cand["selected"]))
            type_labels = {
                "point": self.tr("point"),
                "line": self.tr("line"),
                "polygon": self.tr("polygon"),
                "raster": self.tr("raster"),
                "skill": self.tr("skill"),
            }
            if etype in type_labels:
                tags.append(type_labels[etype])
            if tags:
                label = f"{label}  [{', '.join(tags)}]"
            ic_fg = m_colors.get(etype, m_colors["layer"])["fg"]
            item = QListWidgetItem(
                svg_icon(f"mention_{etype}", ic_fg, size=14),
                label,
                self.mention_popup,
            )
            item.setData(Qt.ItemDataRole.UserRole, cand)
        self.mention_popup.setCurrentRow(0)
        self._position_mention_popup()
        self.mention_popup.setVisible(True)
        self.mention_popup.raise_()

    def _position_mention_popup(self) -> None:
        count = min(8, self.mention_popup.count())
        if count <= 0:
            return
        if self._comp_layout is not None:
            self._comp_layout.activate()
        if self._body_layout is not None:
            self._body_layout.activate()
        if self._container.layout() is not None:
            self._container.layout().activate()
        row_h = max(24, self.mention_popup.sizeHintForRow(0))
        popup_h = min(220, count * row_h + 10)
        comp_tl = self.composer_frame.mapTo(self._container, QPoint(0, 0))
        popup_w = max(180, self.composer_frame.width())
        y = max(self.header_frame.height() + 4, comp_tl.y() - popup_h - 4)
        self.mention_popup.setGeometry(comp_tl.x(), y, popup_w, popup_h)

    def _insert_mention_item(self, item: Optional[QListWidgetItem]) -> bool:
        if item is None:
            return False
        cand = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(cand, dict) or not cand.get("name"):
            return False

        trig_info = self._detect_active_mention_trigger()
        replace_range = (trig_info[2], trig_info[3]) if trig_info is not None else None
        self.input.insert_mention(cand, replace_range=replace_range, trailing_space=True)
        self.mention_popup.setVisible(False)
        self.input.setFocus()
        return True

    def _on_mention_item_clicked(self, item: QListWidgetItem) -> None:
        self._insert_mention_item(item)

    def _extract_mentioned_layer_notes(
        self, text: str, mentions: Optional[list[dict]] = None
    ) -> str:
        layers, _active_id = self._loaded_layers_snapshot()
        candidates = build_mention_candidates(layers, None, "")
        by_name = {c["name"].lower(): c for c in candidates}
        by_id = {c["id"]: c for c in candidates if c.get("id")}

        matched_layers: list[str] = []
        matched_skills: list[str] = []
        seen_layers: set[str] = set()
        seen_skills: set[str] = set()

        for m_meta in mentions or ():
            if not isinstance(m_meta, dict):
                continue
            etype = normalize_mention_type(str(m_meta.get("entity_type") or "layer"))
            m_name = str(m_meta.get("name") or "").strip()
            m_id = str(m_meta.get("id") or "")
            if etype == "skill" and m_name:
                clean_sk = m_name.lstrip("/")
                if clean_sk.lower() not in seen_skills:
                    seen_skills.add(clean_sk.lower())
                    matched_skills.append(f"/{clean_sk}")
                continue
            cand = by_id.get(m_id) or by_name.get(m_name.lower())
            if cand is not None and cand["id"] not in seen_layers:
                seen_layers.add(cand["id"])
                matched_layers.append(
                    f"'{cand['name']}' (id={cand['id']}, type={cand['entity_type']}, {cand['selected']} selected)"
                )
            elif m_name and m_name.lower() not in seen_layers:
                seen_layers.add(m_name.lower())
                matched_layers.append(f"'{m_name}' (type={etype})")

        if text and ("@" in text or "/" in text):
            for m in _MENTION_TOKEN_RE.finditer(text):
                sk_name = (m.group(3) or m.group(4) or "").strip()
                if sk_name:
                    if sk_name.lower() not in seen_skills:
                        seen_skills.add(sk_name.lower())
                        matched_skills.append(f"/{sk_name}")
                    continue
                raw_name = (m.group(1) or m.group(2) or "").strip()
                cand = by_name.get(raw_name.lower())
                if cand is not None and cand["id"] not in seen_layers:
                    seen_layers.add(cand["id"])
                    matched_layers.append(
                        f"'{cand['name']}' (id={cand['id']}, type={cand['entity_type']}, {cand['selected']} selected)"
                    )

        notes: list[str] = []
        if matched_layers:
            notes.append(f"[Mentioned layers: {', '.join(matched_layers)}]")
        if matched_skills:
            notes.append(f"[Mentioned skills: {', '.join(matched_skills)}]")
        return " ".join(notes)

    def eventFilter(self, obj, event) -> bool:
        if obj in (getattr(self, "scroll_area", None), getattr(self, "_body_widget", None)) and event.type() == QEvent.Type.Resize:
            self._reposition_jump_button()
        if obj is getattr(self, "input", None):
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
                icon_lbl.setToolTip(f"{att['path']} ({self.tr('Click to preview')})")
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
                name_lbl.setToolTip(f"{att['path']} ({self.tr('Click to preview')})")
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

    def build_attach_categories(self) -> list[dict]:
        """Return the 4 first-stage attachment categories with SVG icon names and wildcard globs."""
        return [
            {
                "id": "images",
                "label": self.tr("Images"),
                "hint": ".png .jpg .webp",
                "icon": "image",
                "exts": "*.png *.jpg *.jpeg *.webp *.bmp",
            },
            {
                "id": "vector",
                "label": self.tr("Vector Files"),
                "hint": ".gpkg .shp .geojson",
                "icon": "file_vector",
                "exts": "*.gpkg *.shp *.geojson *.json *.kml *.gml *.fgb",
            },
            {
                "id": "raster",
                "label": self.tr("Raster Files"),
                "hint": ".tif .tiff .img",
                "icon": "file_raster",
                "exts": "*.tif *.tiff *.img *.asc *.vrt *.nc",
            },
            {
                "id": "tabular",
                "label": self.tr("Tabular Files"),
                "hint": ".csv .xlsx .dbf",
                "icon": "file_tabular",
                "exts": "*.csv *.tsv *.xlsx *.ods *.dbf",
            },
        ]

    def build_attach_dialog_filter(self, category_id: str) -> str:
        """Build the 2-option OS file dialog filter: chosen category first, then All Supported Files."""
        cats = self.build_attach_categories()
        chosen = next(
            (c for c in cats if c["id"] == (category_id or "").strip().lower()),
            cats[0],
        )
        all_exts = " ".join(c["exts"] for c in cats)
        return (
            f"{chosen['label']} ({chosen['exts']});;"
            f"{self.tr('All Supported Files')} ({all_exts})"
        )

    def _open_attach_file_dialog(self, category_id: str) -> list[str]:
        """Stage 2 of Attach: open OS file dialog limited to the selected category and All Supported Files."""
        file_filter = self.build_attach_dialog_filter(category_id)
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self.tr("Attach File or Image"),
            self._cwd_provider(),
            file_filter,
        )
        staged_paths: list[str] = []
        for p in paths or []:
            if self.stage_attachment(p):
                staged_paths.append(p)
        return staged_paths

    def build_attach_menu(self) -> QMenu:
        """Build the 2-column Attach QMenu with left category labels and right-aligned muted extensions."""
        dark = is_dark(self)
        menu = QMenu(self)
        menu.setObjectName("AigisAttachMenu")
        menu.setStyleSheet(menu_stylesheet(dark))
        rows_by_action: dict[QAction, _AttachMenuRow] = {}
        for cat in self.build_attach_categories():
            w_act = QWidgetAction(menu)
            w_act.setData(cat["id"])
            row = _AttachMenuRow(cat, dark=dark, parent=menu)
            w_act.setDefaultWidget(row)

            def _trigger(cid: str = cat["id"]) -> None:
                menu.close()
                self._open_attach_file_dialog(cid)

            row.clicked.connect(lambda cid: _trigger(cid))
            w_act.triggered.connect(lambda _=False, cid=cat["id"]: self._open_attach_file_dialog(cid))
            menu.addAction(w_act)
            rows_by_action[w_act] = row

        def _on_hovered(hovered_act) -> None:
            for act_key, row_widget in rows_by_action.items():
                row_widget.set_highlighted(act_key is hovered_act)

        menu.hovered.connect(_on_hovered)
        menu._attach_rows = list(rows_by_action.values())
        return menu

    def _on_attach_clicked(self) -> None:
        menu = self.build_attach_menu()
        pos = self.attach_button.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 2))
        menu.exec(pos)

    def _welcome_texts(self) -> tuple[list[str], str, list[tuple[str, str]]]:
        headline = self.tr("What are we mapping today?")
        subtitle = self.tr("Ask about layers, spatial analysis, basemaps, or layouts.")
        return [headline], subtitle, []

    def _welcome_title_html(self, dark: bool) -> str:
        text = self.tr("What are we mapping today?")
        accent_hex = card_colors(dark)["ui"]["link"]
        if "mapping" in text:
            return text.replace(
                "mapping",
                f"<span style=\"color:{accent_hex};\">mapping</span>",
                1,
            )
        return text

    def refresh_welcome_animation(self) -> None:
        """Apply current Welcome Background Animation setting to WelcomeCanvas."""
        if isinstance(self._welcome_widget, WelcomeCanvas):
            self._welcome_widget.set_animation_mode(load_config().welcome_animation)

    def _add_welcome_message(self) -> None:
        if self._welcome_widget is not None:
            if isinstance(self._welcome_widget, WelcomeCanvas):
                self._welcome_widget.pause()
            self._welcome_widget.deleteLater()
            self._welcome_widget = None

        hero = WelcomeCanvas(self.feed_container)
        hero.setObjectName("AigisWelcomeCard")
        hero.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        hero.setMinimumWidth(0)
        hero.setMinimumHeight(0)
        hero.set_animation_mode(load_config().welcome_animation)

        lay = QVBoxLayout(hero)
        lay.setContentsMargins(18, 24, 18, 24)
        lay.setSpacing(10)
        lay.addStretch(1)

        icon_lbl = QLabel(hero)
        icon_lbl.setObjectName("AigisWelcomeIcon")
        icon_lbl.setFixedSize(56, 56)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("background: transparent; border: none;")
        icon_lbl.setPixmap(brand_emblem_pixmap(56))
        lay.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
        hero.set_reticle_anchor(icon_lbl)

        _greetings, subtitle, _chips = self._welcome_texts()
        self._welcome_greeting_idx = 0
        title = QLabel(self._welcome_title_html(is_dark(self)), hero)
        title.setObjectName("AigisWelcomeTitle")
        title.setTextFormat(Qt.TextFormat.RichText)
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

        accent_bar = QFrame(hero)
        accent_bar.setObjectName("AigisWelcomeAccentBar")
        accent_bar.setFixedSize(48, 3)
        lay.addWidget(accent_bar, 0, Qt.AlignmentFlag.AlignCenter)

        lay.addStretch(1)
        self._welcome_chips = []
        self._welcome_widget = hero
        self.feed_layout.insertWidget(0, hero, 1)
        if self.feed_layout.count() > 1:
            self.feed_layout.setStretch(self.feed_layout.count() - 1, 0)
        self._apply_feed_margins()

    def _hide_welcome(self) -> None:
        if self._welcome_widget is not None:
            if isinstance(self._welcome_widget, WelcomeCanvas):
                self._welcome_widget.pause()
            self._welcome_widget.setVisible(False)
            self.feed_layout.removeWidget(self._welcome_widget)
            self._welcome_widget.deleteLater()
            self._welcome_widget = None
            self._welcome_title = None
            self._welcome_sub = None
            self._welcome_chips = []
            if self.feed_layout.count() > 0:
                self.feed_layout.setStretch(self.feed_layout.count() - 1, 1)
            self._apply_feed_margins(2)

    def _send_quick_prompt(self, prompt_text: str) -> None:
        self.input.setPlainText(prompt_text)
        self._on_send_clicked()

    def _make_message_card(
        self,
        role: str,
        text: str,
        attachments: Optional[list[dict]] = None,
        is_error: bool = False,
        mentions: Optional[list[dict]] = None,
    ) -> MessageCard:
        card = MessageCard(
            role,
            text,
            self.feed_container,
            attachments=attachments,
            is_error=is_error,
            mentions=mentions,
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
            self.jump_bottom_button.setIcon(svg_icon("arrow_down", u["ok"], size=13))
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
        if not all(
            hasattr(self, attr)
            for attr in ("jump_bottom_button", "composer_frame", "activity_bar", "feed_layout")
        ):
            return
        self.jump_bottom_button.adjustSize()
        bw = self.jump_bottom_button.width()
        bh = self.jump_bottom_button.height()
        if self._welcome_widget is not None:
            self._apply_feed_margins()
            return
        if not self._user_scrolled_up:
            self._apply_feed_margins(2)
            return

        comp_geo = self.composer_frame.geometry()
        act_visible = self.activity_bar.isVisible()
        if act_visible:
            # Share the horizontal band with the left-aligned activity pill, completely outside scroll_area text.
            self._apply_feed_margins(2)
            act_geo = self.activity_bar.geometry()
            x = max(act_geo.left() + 8, comp_geo.right() - bw - 2)
            y = max(4, act_geo.top() + (act_geo.height() - bh) // 2)
        else:
            # Reserve a safe bottom strip inside feed_layout so the pill never covers AI paragraph lines.
            self._apply_feed_margins(bh + 10)
            x = max(8, comp_geo.left() + (comp_geo.width() - bw) // 2)
            y = max(8, comp_geo.top() - bh - 6)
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

    def _record_history(
        self,
        role: str,
        content: str,
        title_hint: str = "",
        mentions: Optional[list[dict]] = None,
    ) -> None:
        if self._history is None:
            return
        if self._history_session_id is None:
            cfg = load_config()
            self._history_session_id = self._history.new_session(
                title_hint or "Chat", cfg.backend
            )
        self._history.add_message(
            self._history_session_id, role, content, mentions=mentions
        )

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
        if self.feed_layout.count() > 0:
            self.feed_layout.setStretch(self.feed_layout.count() - 1, 1)
        self._apply_feed_margins(2)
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
                    self._append_card(
                        self._make_message_card(
                            role, content, mentions=m.get("mentions")
                        )
                    )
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
        serialized = self.input.serialize()
        raw = serialized["text"].strip()
        structured_mentions = serialized["mentions"]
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
                mentions=structured_mentions if structured_mentions else None,
            )
        )
        history_text = display_text or ", ".join(a["name"] for a in staged)
        self._record_history(
            "user",
            history_text,
            title_hint=title_hint,
            mentions=structured_mentions if structured_mentions else None,
        )

        prompt_parts: list[str] = []
        layout_ctx = self.current_layout_context()
        if layout_ctx:
            prompt_parts.append(f"[{layout_ctx}]")
        mention_notes = self._extract_mentioned_layer_notes(
            display_text, mentions=structured_mentions
        )
        if mention_notes:
            prompt_parts.append(mention_notes)

        cfg = load_config()
        skill_block = self._build_active_skills_block(structured_mentions, cfg)
        if skill_block:
            prompt_parts.append(skill_block)
            self._last_skill_tokens = max(1, len(skill_block) // 4)
        else:
            self._last_skill_tokens = 0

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
        if self.feed_layout.count() > 0:
            self.feed_layout.setStretch(self.feed_layout.count() - 1, 1)
        self._apply_feed_margins(2)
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

    def _build_active_skills_block(
        self, mentions: Optional[list[dict]], cfg
    ) -> str:
        """Resolve explicitly mentioned `/` skills + always-on skills and load SKILL.md instructions."""
        wanted: list[str] = []
        seen: set[str] = set()
        for m in mentions or ():
            if not isinstance(m, dict):
                continue
            etype = normalize_mention_type(str(m.get("entity_type") or "layer"))
            if etype == "skill":
                sname = str(m.get("name") or "").strip().lstrip("/")
                if sname and sname.lower() not in seen:
                    seen.add(sname.lower())
                    wanted.append(sname)
        for always_name in getattr(cfg, "always_on_skills", ()) or ():
            sname = str(always_name or "").strip().lstrip("/")
            if sname and sname.lower() not in seen:
                seen.add(sname.lower())
                wanted.append(sname)
        if not wanted:
            return ""
        available = discover_skills(custom_dirs=getattr(cfg, "custom_skill_dirs", None))
        by_name = {sk.name.lower(): sk for sk in available}
        matched: list[SkillInfo] = [by_name[n.lower()] for n in wanted if n.lower() in by_name]
        if not matched:
            return ""
        return build_skill_injection_block(matched, for_acp=(cfg.backend != "byok"))

    def _estimate_instructions_tokens(self) -> int:
        """Estimate baseline tokens consumed by system instructions, active skills, and tool schemas."""
        chars = len(DEFAULT_SYSTEM_PROMPT)
        if self._registry is not None:
            try:
                tools = self._registry.list_tools()
                chars += len(json.dumps(tools, ensure_ascii=False))
            except Exception:
                chars += 4_800
        else:
            chars += 4_800
        return max(400, chars // 4) + max(0, int(self._last_skill_tokens))

    def set_quota_usage(self, quota_text: Optional[str]) -> None:
        """Update provider Usage quota block; hidden automatically when None/unsupported."""
        self._quota_usage_text = (quota_text or "").strip() or None
        self.context_popup.set_quota_usage(self._quota_usage_text)

    def _on_context_ring_clicked(self) -> None:
        self._refresh_usage_label()
        self.context_popup.adjustSize()
        pop_w = self.context_popup.width()
        pop_h = self.context_popup.sizeHint().height()
        anchor_tl = self.context_ring_button.mapToGlobal(QPoint(0, 0))
        x = anchor_tl.x() + self.context_ring_button.width() - pop_w
        y = anchor_tl.y() - pop_h - 6
        app = QApplication.instance()
        if app is not None and app.primaryScreen() is not None:
            avail = app.primaryScreen().availableGeometry()
            x = max(avail.left() + 6, min(x, avail.right() - pop_w - 6))
            if y < avail.top() + 6:
                y = anchor_tl.y() + self.context_ring_button.height() + 6
        self.context_popup.move(QPoint(x, y))
        self.context_popup.show()
        self.context_popup.raise_()

    def _on_compact_clicked_from_popup(self) -> None:
        if self.context_popup.isVisible():
            self.context_popup.close()
        self._on_compact_clicked()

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
            f"{pct_int}% · {prefix}{format_token_count(used)} / {format_token_count(limit)}"
        )
        self.usage_label.setText(label)
        self.usage_label.setVisible(True)

        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        if level == "danger":
            color = u["danger"]
            weight = "700"
        elif level == "warn":
            color = u["warn"]
            weight = "600"
        else:
            color = u["muted"]
            weight = "500"
        self.usage_label.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: {weight}; "
            "border: none; background: transparent;"
        )

        if used > 0:
            instr_tok = min(used, self._estimate_instructions_tokens())
            conv_tok = max(0, used - instr_tok)
        else:
            instr_tok = 0
            conv_tok = 0
        free_tok = max(0, limit - used)

        self.context_ring_button.set_progress(pct, level)
        self.context_popup.segmented_bar.set_segments(instr_tok, conv_tok, limit, level)
        self.context_popup.instr_value_label.setText(
            f"{prefix if instr_tok > 0 else ''}{format_token_count(instr_tok)}"
        )
        self.context_popup.conv_value_label.setText(
            f"{prefix if conv_tok > 0 else ''}{format_token_count(conv_tok)}"
        )
        self.context_popup.free_value_label.setText(format_token_count(free_tok))
        self.context_popup.set_quota_usage(self._quota_usage_text)

        svc_display = f"{service} ({clean_model_family_name(model)})" if model else service
        est_note = self.tr(" (estimated)") if self._context_estimated else ""
        tip_lines = [
            self.tr("Context window: {0}").format(svc_display),
            f"{used:,} / {limit:,} tokens ({pct:.1f}%){est_note}",
        ]
        in_tok, out_tok = self._token_usage
        if in_tok or out_tok:
            tip_lines.append(f"Session: {in_tok:,} in, {out_tok:,} out")
        tip_str = "\n".join(tip_lines)
        self.usage_label.setToolTip(tip_str)
        self.context_ring_button.setToolTip(tip_str)

        busy = self._backend is not None and getattr(self._backend, "status", "") in (
            "busy",
            "connecting",
        )
        has_chat = bool(self._history_session_id) or self._turn_count > 0 or used > 0
        self.compact_button.setEnabled(has_chat and not busy)
        self.context_popup.restyle(dark, level=level)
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
                    self.tr("Switched service. Conversation context carried over."),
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
        self.activity_label.setText(f"{base_text} · 0.0s")
        self.activity_bar.setVisible(True)
        if not self._activity_timer.isActive():
            self._activity_timer.start()
        self._reposition_jump_button()

    def _stop_activity(self) -> None:
        self._activity_timer.stop()
        self.activity_bar.setVisible(False)
        self._reposition_jump_button()

    def _tick_activity(self) -> None:
        elapsed = max(0.0, time.monotonic() - self._activity_started_at)
        self.activity_label.setText(f"{self._activity_base} · {elapsed:.1f}s")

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
        self._update_model_button_label()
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

    def show_header_badge(
        self, text: str, kind: str = "info", duration_ms: int = 4000
    ) -> None:
        """Display a lightweight 4-second inline status badge in the dock header."""
        clean = (text or "").strip()
        if not clean:
            return
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        if kind == "error":
            fg, bg, border = (
                ("#FCA5A5", "#33161B", "#EF4444")
                if dark
                else ("#991B1B", "#FEF2F2", "#B91C1C")
            )
        elif kind in ("warn", "permission"):
            fg, bg, border = (
                ("#FCD34D", "#2D210E", "#F59E0B")
                if dark
                else ("#92400E", "#FFFBEB", "#B45309")
            )
        else:
            fg, bg, border = u["ok"], u["accent_soft"], u["accent"]
        self.header_notice_badge.setText(clean)
        self.header_notice_badge.setMinimumWidth(0)
        self.header_notice_badge.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {fg}; "
            f"background-color: {bg}; border: 1px solid {border}; "
            "border-radius: 9px; padding: 1px 7px;"
        )
        self.status_label.setVisible(False)
        self.header_notice_badge.setVisible(True)
        self.header_notice_badge.adjustSize()
        self._header_badge_timer.start(max(500, int(duration_ms)))

    def _clear_header_badge(self) -> None:
        self.header_notice_badge.setVisible(False)
        self.header_notice_badge.setText("")
        self.status_label.setVisible(not self._compact_composer)

    def _notify_user(
        self, title: str, body: str, kind: str = "info", badge_text: str = ""
    ) -> None:
        if not notifications_enabled():
            return
        clean_body = to_plain_text(str(body or "")).strip()
        if len(clean_body) > 140:
            clean_body = clean_body[:139].rstrip() + "…"
        dispatched = send_native_notification(
            title=title,
            body=clean_body,
            kind=kind,
            parent=self._toast_anchor(),
            on_click=self._focus_active_dock,
        )
        if not dispatched:
            fallback_lbl = badge_text or (
                self.tr("Needs Approval")
                if kind == "permission"
                else self.tr("Error")
                if kind == "error"
                else self.tr("Done")
            )
            self.show_header_badge(fallback_lbl, kind=kind, duration_ms=4000)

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

        tier = classify_risk_tier(
            name,
            destructive=(str(risk or "").lower() in ("destructive", "irreversible", "code")),
            registry=self._registry,
        )
        card = PermissionCard(
            call_id,
            f"{name} [{risk}]",
            [
                {"optionId": "allow", "kind": "allow_once"},
                {"optionId": "reject", "kind": "reject_once"},
            ],
            detail=detail,
            parent=self.feed_container,
            tier=tier,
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
                "Open CLI Settings to browse for the executable, or switch to another CLI, Direct API Key, or offline Ollama."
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
        btn = QPushButton(self.tr("Open CLI Settings"), box)
        btn.setObjectName("AigisOpenCliSettingsBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton#AigisOpenCliSettingsBtn {{ background-color: {u['accent']}; "
            f"color: {u['on_accent']}; border: none; border-radius: 6px; padding: 5px 12px; "
            f"font-size: 11px; font-weight: 600; }}"
            f"QPushButton#AigisOpenCliSettingsBtn:hover {{ background-color: {u['accent_hover']}; }}"
            f"QPushButton#AigisOpenCliSettingsBtn:focus {{ border: 2px solid {u['focus']}; }}"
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
