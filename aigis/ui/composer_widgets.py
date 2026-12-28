"""Custom Qt5/Qt6 composer controls for AIGIS v1.6.0: atomic mentions, model/effort pill, and context window ring."""

import math
import re
from typing import Callable, Optional
import weakref

from qgis.PyQt.QtCore import QObject, QPointF, QRectF, QSize, QSizeF, Qt
from qgis.PyQt.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QTextCharFormat,
    QTextFormat,
    QTextObjectInterface,
)
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import svg_icon, svg_pixmap
from .theme import (
    MENTION_TYPES,
    card_colors,
    context_ring_colors,
    is_dark,
    mention_colors,
    ui_font,
)

MENTION_OBJECT_TYPE = int(QTextFormat.ObjectTypes.UserObject) + 1
MENTION_META_PROP = int(QTextFormat.Property.UserProperty) + 1
OBJECT_REPLACEMENT_CHAR = "\ufffc"

_GEMINI_4_RE = re.compile(r"\bGemini\s+4\s+", re.IGNORECASE)
_GEMINI_SHORT_RE = re.compile(
    r"^Gemini\s+(Neon|Hydrogen|Carbon|Helium|Flash|Pro|Ultra)\b(.*)$",
    re.IGNORECASE,
)
_EFFORT_PAREN_RE = re.compile(
    r"^(.+?)\s*\((Low|Medium|High|Extra High|XHigh|Extra|Max|Minimal|None|Off)\)\s*$",
    re.IGNORECASE,
)

_COMPACT_EFFORT_MAP = {
    "medium": "Med",
    "extra high": "XHigh",
    "xhigh": "XHigh",
    "minimal": "Min",
}


def clean_model_family_name(name: str) -> str:
    """Remove confusing '4' from 'Gemini 4 ...' model labels while preserving real model IDs."""
    raw = (name or "").strip()
    if not raw:
        return ""
    cleaned = _GEMINI_4_RE.sub("Gemini ", raw)
    return " ".join(cleaned.split())


def format_model_effort_parts(
    raw_name: str,
    effort_name: str = "",
    compact: bool = False,
) -> tuple[str, str]:
    """Split a model label and effort into (bold_model_text, regular_effort_text) without '4'."""
    text = clean_model_family_name(raw_name)
    eff = (effort_name or "").strip()

    m_paren = _EFFORT_PAREN_RE.match(text)
    if m_paren:
        text = clean_model_family_name(m_paren.group(1))
        if not eff:
            eff = m_paren.group(2).strip()

    if eff.lower() in ("xhigh", "extra_high", "extra-high", "extra"):
        eff = "Extra High"

    m_gem = _GEMINI_SHORT_RE.match(text)
    if m_gem:
        series = m_gem.group(1)
        rest = m_gem.group(2).strip()
        text = f"{series} {rest}".strip()

    if text.lower() in ("auto", "default model", ""):
        if eff:
            eff_low = eff.lower()
            if compact and eff_low in _COMPACT_EFFORT_MAP:
                eff = _COMPACT_EFFORT_MAP[eff_low]
            return "Auto", eff
        return "Auto", ("Default" if compact else "· Default")

    if compact:
        if text.lower().startswith("claude "):
            text = text[7:].strip()
        if len(text) > 14 and " (" in text:
            text = text.split(" (", 1)[0].strip()
        eff_low = eff.lower()
        if eff_low in _COMPACT_EFFORT_MAP:
            eff = _COMPACT_EFFORT_MAP[eff_low]

    return text, eff


def normalize_mention_type(entity_type: str) -> str:
    """Map an arbitrary layer or geometry tag to one of the 6 supported mention types."""
    low = (entity_type or "").strip().lower()
    if low in MENTION_TYPES:
        return low
    if low in ("linestring", "multiline", "multilinestring", "curve"):
        return "line"
    if low in ("multipoint",):
        return "point"
    if low in ("multipolygon", "surface"):
        return "polygon"
    if low in ("grid", "dem", "imagery"):
        return "raster"
    return "layer"


def format_mention_token(meta: dict) -> str:
    """Serialize a single mention metadata dict into a safe prompt token."""
    if not isinstance(meta, dict):
        return ""
    name = str(meta.get("name") or "").strip()
    if not name:
        return ""
    trigger = str(meta.get("trigger") or "@").strip() or "@"
    etype = normalize_mention_type(str(meta.get("entity_type") or "layer"))
    if etype == "skill" and trigger == "/":
        clean_skill = name.lstrip("/")
        return f'/"{clean_skill}"' if any(c.isspace() for c in clean_skill) else f"/{clean_skill}"
    if any(ch.isspace() for ch in name):
        return f'{trigger}"{name}"'
    return f"{trigger}{name}"


def mention_chip_display_text(meta: dict) -> str:
    """Return the visible label drawn inside an inline atomic mention callout."""
    name = str((meta or {}).get("name") or "").strip()
    trigger = str((meta or {}).get("trigger") or "@").strip()
    etype = normalize_mention_type(str((meta or {}).get("entity_type") or "layer"))
    if etype == "skill":
        clean = name.lstrip("/@")
        return f"/{clean}" if trigger == "/" else f"/{clean}"
    return name


class MentionTextObject(QObject, QTextObjectInterface):
    """Inline colored callout with a 12x12 SVG icon aligned to surrounding editor text baseline."""

    def __init__(self, owner: QWidget, layout_parent: Optional[QObject] = None):
        super().__init__(layout_parent)
        self._owner_ref = weakref.ref(owner) if owner is not None else None

    def _owner(self) -> Optional[QWidget]:
        return self._owner_ref() if self._owner_ref is not None else None

    def _editor_font_metrics(self, doc) -> QFontMetrics:
        owner = self._owner()
        if owner is not None:
            return owner.fontMetrics()
        if doc is not None:
            return QFontMetrics(doc.defaultFont())
        return QFontMetrics(ui_font(12, bold=False))

    @staticmethod
    def _chip_font(editor_px: int = 12, bold: bool = False) -> QFont:
        size = max(10, int(editor_px) - 1)
        font = ui_font(size, bold=bold)
        if not bold:
            font.setWeight(QFont.Weight.DemiBold)
        return font

    def _editor_pixel_size(self, doc) -> int:
        owner = self._owner()
        src_font = owner.font() if owner is not None else (doc.defaultFont() if doc is not None else ui_font(12))
        px = src_font.pixelSize()
        if px > 0:
            return px
        pt = src_font.pointSizeF()
        return max(11, int(round(pt * 96.0 / 72.0))) if pt > 0 else 12

    def intrinsicSize(self, doc, posInDocument: int, fmt: QTextFormat) -> QSizeF:
        meta = fmt.property(MENTION_META_PROP)
        if not isinstance(meta, dict):
            meta = {"name": "layer", "entity_type": "layer", "trigger": "@"}
        etype = normalize_mention_type(str(meta.get("entity_type") or "layer"))
        is_skill = etype == "skill"
        label = mention_chip_display_text(meta)
        ed_fm = self._editor_font_metrics(doc)
        chip_fm = QFontMetrics(self._chip_font(self._editor_pixel_size(doc), bold=is_skill))
        rail_extra = 3 if is_skill else 0
        width = 5 + rail_extra + 12 + 4 + chip_fm.horizontalAdvance(label) + 6 + 2
        height = max(ed_fm.height(), chip_fm.height() + 2)
        return QSizeF(float(width), float(height))

    def drawObject(
        self,
        painter: QPainter,
        rect: QRectF,
        doc,
        posInDocument: int,
        fmt: QTextFormat,
    ) -> None:
        meta = fmt.property(MENTION_META_PROP)
        if not isinstance(meta, dict):
            meta = {"name": "layer", "entity_type": "layer", "trigger": "@"}
        etype = normalize_mention_type(str(meta.get("entity_type") or "layer"))
        is_skill = etype == "skill"
        label = mention_chip_display_text(meta)
        dark = is_dark(self._owner())
        colors = mention_colors(dark).get(etype, mention_colors(dark)["layer"])

        ed_fm = self._editor_font_metrics(doc)
        chip_font = self._chip_font(self._editor_pixel_size(doc), bold=is_skill)
        chip_fm = QFontMetrics(chip_font)

        # AlignBottom places rect.bottom() at line_baseline + editor_fm.descent().
        baseline_y = rect.bottom() - float(ed_fm.descent())
        cap_h = float(ed_fm.capHeight() or max(8, ed_fm.ascent() - ed_fm.descent()))
        visual_mid_y = baseline_y - cap_h / 2.0
        box_h = min(max(14.0, rect.height() - 1.0), float(chip_fm.height()))
        box_top = max(rect.top() + 0.5, min(rect.bottom() - box_h - 0.5, visual_mid_y - box_h / 2.0))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        box = QRectF(
            rect.left() + 1.0,
            box_top,
            max(16.0, rect.width() - 2.0),
            box_h,
        )
        radius = 3.0 if is_skill else 6.0
        path = QPainterPath()
        path.addRoundedRect(box, radius, radius)
        painter.fillPath(path, QColor(colors["bg"]))
        if is_skill:
            painter.save()
            painter.setClipPath(path)
            painter.fillRect(
                QRectF(box.left(), box.top(), 2.5, box.height()),
                QColor(colors["border"]),
            )
            painter.restore()
        pen = QPen(QColor(colors["border"]))
        pen.setWidthF(1.0)
        painter.setPen(pen)
        painter.drawPath(path)

        icon_pix = svg_pixmap(f"mention_{etype}", colors["fg"], size=12)
        icon_x = box.left() + (7.5 if is_skill else 5.0)
        icon_y = box.center().y() - 6.0
        if not icon_pix.isNull():
            painter.drawPixmap(QRectF(icon_x, icon_y, 12.0, 12.0), icon_pix, QRectF(icon_pix.rect()))

        painter.setFont(chip_font)
        painter.setPen(QColor(colors["fg"]))
        painter.drawText(QPointF(icon_x + 16.0, baseline_y), label)
        painter.restore()


def make_mention_char_format(meta: dict) -> QTextCharFormat:
    """Build a QTextCharFormat tagging a single U+FFFC character as an atomic mention."""
    clean_meta = {
        "trigger": str(meta.get("trigger") or "@"),
        "entity_type": normalize_mention_type(str(meta.get("entity_type") or "layer")),
        "id": str(meta.get("id") or meta.get("name") or ""),
        "name": str(meta.get("name") or "").strip(),
    }
    fmt = QTextCharFormat()
    fmt.setObjectType(MENTION_OBJECT_TYPE)
    fmt.setProperty(MENTION_META_PROP, clean_meta)
    fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignBottom)
    return fmt


def resolve_provider_icon_name(
    backend: str = "",
    preset: str = "",
    provider: str = "",
    model_id: str = "",
    model_name: str = "",
) -> str:
    """Resolve an offline monochrome provider silhouette SVG name for Model Selector."""
    hay = " ".join(
        part.strip().lower()
        for part in (model_id, model_name, provider, preset, backend)
        if part
    )
    if "claude" in hay:
        return "provider_claude"
    if "anthropic" in hay:
        return "provider_anthropic"
    if "codex" in hay:
        return "provider_codex"
    if "copilot" in hay:
        return "provider_copilot"
    if "ollama" in hay or "llama" in hay or "localhost:11434" in hay:
        return "provider_ollama"
    if "openai" in hay or "gpt" in hay or hay.startswith("o1") or hay.startswith("o3") or hay.startswith("o4"):
        return "provider_openai"
    if "gemini" in hay or "neon" in hay or "hydrogen" in hay or "carbon" in hay or "helium" in hay:
        return "provider_gemini"
    if "antigravity" in hay or backend == "acp":
        return "provider_antigravity"
    return "provider_gemini"


class ModelEffortButton(QPushButton):
    """Fit-content composer pill rendering provider silhouette, bold model name, and regular effort."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model_part = ""
        self._effort_part = ""
        self._provider_icon = "provider_antigravity"
        self._compact = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(26)

    @property
    def model_part(self) -> str:
        return self._model_part

    @property
    def effort_part(self) -> str:
        return self._effort_part

    @property
    def provider_icon(self) -> str:
        return self._provider_icon

    @property
    def is_compact(self) -> bool:
        return self._compact

    def set_provider_icon(self, icon_name: str) -> None:
        clean = (icon_name or "provider_antigravity").strip()
        if self._provider_icon != clean:
            self._provider_icon = clean
            self.updateGeometry()
            self.update()

    def set_compact(self, compact: bool) -> None:
        flag = bool(compact)
        if self._compact != flag:
            self._compact = flag
            self.updateGeometry()
            self.update()

    def set_model_effort(self, model_text: str, effort_text: str = "") -> None:
        self._model_part = (model_text or "").strip()
        self._effort_part = (effort_text or "").strip()
        combined = (
            f"{self._model_part} {self._effort_part}".strip()
            if self._effort_part
            else self._model_part
        )
        super().setText(combined)
        self.setAccessibleName(combined)
        self.updateGeometry()
        self.update()

    def setText(self, text: str) -> None:
        raw = (text or "").replace("▾", "").strip()
        model_p, eff_p = format_model_effort_parts(raw, "", compact=self._compact)
        self.set_model_effort(model_p, eff_p)

    def _layout_metrics(self) -> tuple[int, int, int, int]:
        """Return (pad_x, icon_reserve, text_gap, chev_reserve) for normal vs compact."""
        if self._compact:
            return (5, 16, 3, 0)
        return (9, 17, 4, 14)

    def _measure_width(self) -> int:
        fm_bold = QFontMetricsF(ui_font(11, bold=True))
        fm_reg = QFontMetricsF(ui_font(11, bold=False))
        pad_x, icon_reserve, text_gap, chev_reserve = self._layout_metrics()
        w = pad_x * 2 + icon_reserve + math.ceil(fm_bold.horizontalAdvance(self._model_part)) + 3
        if self._effort_part:
            w += text_gap + math.ceil(fm_reg.horizontalAdvance(self._effort_part)) + 3
        w += chev_reserve
        cap = 140 if self._compact else 216
        return max(48, min(cap, int(w)))

    def sizeHint(self) -> QSize:
        return QSize(self._measure_width(), 26)

    def minimumSizeHint(self) -> QSize:
        target = self._measure_width()
        return QSize(min(target, 28), 26)

    def paintEvent(self, _event) -> None:
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        bg = u["ghost_hover"] if (self.underMouse() and self.isEnabled()) else u["surface"]
        if self.hasFocus():
            border_color = u["focus"]
            border_w = 2.0
        elif self.underMouse() and self.isEnabled():
            border_color = u["accent"]
            border_w = 1.0
        else:
            border_color = u["border_ui"]
            border_w = 1.0

        path = QPainterPath()
        path.addRoundedRect(rect, 8.0, 8.0)
        painter.fillPath(path, QColor(bg))
        pen = QPen(QColor(border_color))
        pen.setWidthF(border_w)
        painter.setPen(pen)
        painter.drawPath(path)

        fg_main = u["text"] if self.isEnabled() else u["muted"]
        fg_sub = u["muted"]
        pad_x, icon_reserve, text_gap, chev_reserve = self._layout_metrics()
        avail_right = self.width() - pad_x - chev_reserve

        x = float(pad_x)
        prov_pix = svg_pixmap(self._provider_icon, fg_main, size=13)
        if not prov_pix.isNull() and x + 13.0 <= avail_right:
            py = (self.height() - 13.0) / 2.0
            painter.drawPixmap(QRectF(x, py, 13.0, 13.0), prov_pix, QRectF(prov_pix.rect()))
            x += float(icon_reserve)

        font_bold = ui_font(11, bold=True)
        font_reg = ui_font(11, bold=False)
        fm_bold = QFontMetrics(font_bold)
        fm_reg = QFontMetrics(font_reg)
        fmf_bold = QFontMetricsF(font_bold)
        fmf_reg = QFontMetricsF(font_reg)

        model_need = math.ceil(fmf_bold.horizontalAdvance(self._model_part)) + 2
        eff_need = (
            (math.ceil(fmf_reg.horizontalAdvance(self._effort_part)) + 2)
            if self._effort_part
            else 0
        )
        total_avail = max(0, int(avail_right - x))

        if total_avail > 8:
            if model_need + (text_gap if eff_need else 0) + eff_need <= total_avail:
                model_draw = self._model_part
                eff_draw = self._effort_part
                model_box = float(model_need)
                eff_box = float(eff_need)
            elif self._effort_part:
                min_model = min(model_need, max(36, int(total_avail * 0.62)))
                rem_eff = total_avail - min_model - text_gap
                if rem_eff < 18:
                    eff_draw = ""
                    eff_box = 0.0
                    model_alloc = total_avail
                    model_draw = (
                        self._model_part
                        if model_need <= model_alloc
                        else fm_bold.elidedText(
                            self._model_part, Qt.TextElideMode.ElideRight, model_alloc
                        )
                    )
                    model_box = float(model_alloc)
                else:
                    eff_alloc = min(eff_need, rem_eff)
                    model_alloc = total_avail - text_gap - eff_alloc
                    model_draw = (
                        self._model_part
                        if model_need <= model_alloc
                        else fm_bold.elidedText(
                            self._model_part, Qt.TextElideMode.ElideRight, model_alloc
                        )
                    )
                    eff_draw = (
                        self._effort_part
                        if eff_need <= eff_alloc
                        else fm_reg.elidedText(
                            self._effort_part, Qt.TextElideMode.ElideRight, eff_alloc
                        )
                    )
                    model_box = float(
                        min(model_alloc, math.ceil(fmf_bold.horizontalAdvance(model_draw)) + 2)
                    )
                    eff_box = float(eff_alloc)
            else:
                eff_draw = ""
                eff_box = 0.0
                model_draw = (
                    self._model_part
                    if model_need <= total_avail
                    else fm_bold.elidedText(
                        self._model_part, Qt.TextElideMode.ElideRight, total_avail
                    )
                )
                model_box = float(total_avail)

            painter.setFont(font_bold)
            painter.setPen(QColor(fg_main))
            painter.drawText(
                QRectF(x, 0.0, model_box, float(self.height())),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                model_draw,
            )
            x += model_box

            if eff_draw and x + text_gap < avail_right:
                x += float(text_gap)
                rem = max(10.0, min(eff_box, float(avail_right - x)))
                painter.setFont(font_reg)
                painter.setPen(QColor(fg_sub))
                painter.drawText(
                    QRectF(x, 0.0, rem, float(self.height())),
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    eff_draw,
                )

        if not self._compact:
            chev = svg_pixmap("chevron_down", fg_sub, size=10)
            if not chev.isNull():
                cx = float(self.width() - pad_x - 10)
                cy = (self.height() - 10.0) / 2.0
                painter.drawPixmap(QRectF(cx, cy, 10.0, 10.0), chev, QRectF(chev.rect()))
        painter.end()


class ContextRingButton(QToolButton):
    """24x24 circular QPainter progress ring opening the Context Window breakdown popover."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("AigisContextRing")
        self.setFixedSize(24, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pct = 0.0
        self._level = "normal"

    @property
    def percentage(self) -> float:
        return self._pct

    @property
    def level(self) -> str:
        return self._level

    def set_progress(self, pct: float, level: str) -> None:
        self._pct = max(0.0, float(pct))
        self._level = (level or "normal").strip().lower()
        self.update()

    def paintEvent(self, _event) -> None:
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        ring = context_ring_colors(dark)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.underMouse() and self.isEnabled():
            bg_path = QPainterPath()
            bg_path.addRoundedRect(QRectF(1.0, 1.0, 22.0, 22.0), 11.0, 11.0)
            painter.fillPath(bg_path, QColor(u["ghost_hover"]))

        if self.hasFocus():
            fpen = QPen(QColor(u["focus"]))
            fpen.setWidthF(1.75)
            painter.setPen(fpen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(1.0, 1.0, 22.0, 22.0), 11.0, 11.0)

        arc_rect = QRectF(4.0, 4.0, 16.0, 16.0)
        track_pen = QPen(QColor(ring["track"]))
        track_pen.setWidthF(2.2)
        painter.setPen(track_pen)
        painter.drawEllipse(arc_rect)

        if self._level == "danger":
            arc_color = ring["crit"]
        elif self._level == "warn":
            arc_color = ring["warn"]
        else:
            arc_color = ring["normal"]

        clamped = min(100.0, max(0.0, self._pct))
        if clamped > 0.0:
            deg = max(14.0, (clamped / 100.0) * 360.0)
            arc_pen = QPen(QColor(arc_color))
            arc_pen.setWidthF(2.3)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.drawArc(arc_rect, 90 * 16, -int(round(deg * 16)))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(arc_color if clamped > 0.0 else u["muted"]))
        painter.drawEllipse(QRectF(10.5, 10.5, 3.0, 3.0))
        painter.end()


class _SegmentedContextBar(QWidget):
    """Horizontal segmented progress bar showing Instructions & tools vs Conversation vs Free."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedHeight(8)
        self._instr_ratio = 0.0
        self._conv_ratio = 0.0
        self._level = "normal"

    def set_segments(self, instr_tokens: int, conv_tokens: int, limit_tokens: int, level: str) -> None:
        cap = float(max(1, int(limit_tokens)))
        self._instr_ratio = min(1.0, max(0.0, float(instr_tokens) / cap))
        self._conv_ratio = min(
            max(0.0, 1.0 - self._instr_ratio),
            max(0.0, float(conv_tokens) / cap),
        )
        self._level = (level or "normal").strip().lower()
        self.update()

    def paintEvent(self, _event) -> None:
        dark = is_dark(self)
        ring = context_ring_colors(dark)
        if self._level == "danger":
            conv_color = ring["crit"]
        elif self._level == "warn":
            conv_color = ring["warn"]
        else:
            conv_color = ring["normal"]

        w = float(max(8, self.width()))
        h = float(self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0.0, 0.0, w, h), 4.0, 4.0)
        painter.setClipPath(clip)
        painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(ring["free"]))

        w_instr = w * self._instr_ratio
        if self._instr_ratio > 0:
            w_instr = max(3.0, w_instr)
            painter.fillRect(QRectF(0.0, 0.0, min(w, w_instr), h), QColor(ring["tools"]))
        else:
            w_instr = 0.0

        if self._conv_ratio > 0 and w_instr < w:
            w_conv = max(3.0, w * self._conv_ratio)
            painter.fillRect(
                QRectF(w_instr, 0.0, min(w - w_instr, w_conv), h),
                QColor(conv_color),
            )
        painter.end()


class _ColorDot(QWidget):
    """8x8 colored swatch dot paired with text rows inside ContextWindowPopup."""

    def __init__(self, color: str = "#047857", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedSize(8, 8)
        self._color = color

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(QRectF(0.5, 0.5, 7.0, 7.0))
        painter.end()


class ContextWindowPopup(QFrame):
    """QFrame popup showing segmented Context Window breakdown, optional Usage, and Compact action."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        on_compact: Optional[Callable[[], None]] = None,
    ):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("AigisContextPopup")
        self.setFixedWidth(284)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(6)
        self.title_label = QLabel(self.tr("Context Window"), self)
        self.title_label.setProperty("role", "title")
        hdr.addWidget(self.title_label)
        hdr.addStretch(1)

        self.usage_label = QLabel("", self)
        self.usage_label.setObjectName("AigisUsageLabel")
        self.usage_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        hdr.addWidget(self.usage_label)
        root.addLayout(hdr)

        self.segmented_bar = _SegmentedContextBar(self)
        root.addWidget(self.segmented_bar)

        rows_lay = QVBoxLayout()
        rows_lay.setContentsMargins(0, 2, 0, 2)
        rows_lay.setSpacing(5)

        self.instr_dot, self.instr_name_label, self.instr_value_label = self._add_row(
            rows_lay, self.tr("Instructions and tools")
        )
        self.conv_dot, self.conv_name_label, self.conv_value_label = self._add_row(
            rows_lay, self.tr("Conversation")
        )
        self.free_dot, self.free_name_label, self.free_value_label = self._add_row(
            rows_lay, self.tr("Free")
        )
        root.addLayout(rows_lay)

        # Optional provider Usage block: hidden whenever the provider API does not expose quota endpoints.
        self.usage_section = QWidget(self)
        self.usage_section.setObjectName("AigisContextQuotaSection")
        usage_lay = QVBoxLayout(self.usage_section)
        usage_lay.setContentsMargins(0, 4, 0, 2)
        usage_lay.setSpacing(3)
        self.quota_title_label = QLabel(self.tr("Usage"), self.usage_section)
        self.quota_title_label.setProperty("role", "title")
        usage_lay.addWidget(self.quota_title_label)
        self.quota_body_label = QLabel("", self.usage_section)
        self.quota_body_label.setProperty("role", "muted")
        self.quota_body_label.setWordWrap(True)
        usage_lay.addWidget(self.quota_body_label)
        self.usage_section.setVisible(False)
        root.addWidget(self.usage_section)

        self.compact_button = QPushButton(self.tr("Compact"), self)
        self.compact_button.setObjectName("AigisCompactBtn")
        self.compact_button.setIconSize(QSize(14, 14))
        self.compact_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compact_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.compact_button.setToolTip(
            self.tr("Summarize older turns to free up context space")
        )
        self.compact_button.setEnabled(False)
        if on_compact is not None:
            self.compact_button.clicked.connect(self._handle_compact_click(on_compact))
        root.addWidget(self.compact_button)

    @staticmethod
    def _handle_compact_click(cb: Callable[[], None]):
        def _wrapped(_checked: bool = False) -> None:
            cb()

        return _wrapped

    def _add_row(
        self, parent_layout: QVBoxLayout, text: str
    ) -> tuple[_ColorDot, QLabel, QLabel]:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        dot = _ColorDot(parent=self)
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        lbl = QLabel(text, self)
        lbl.setProperty("role", "muted")
        row.addWidget(lbl, 1)
        val = QLabel("0", self)
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(val, 0)
        parent_layout.addLayout(row)
        return dot, lbl, val

    def set_quota_usage(self, quota_text: Optional[str]) -> None:
        """Show provider quota usage only when supported and non-empty; hide otherwise."""
        clean = (quota_text or "").strip()
        if clean:
            self.quota_body_label.setText(clean)
            self.usage_section.setVisible(True)
        else:
            self.quota_body_label.setText("")
            self.usage_section.setVisible(False)
        self.adjustSize()

    def restyle(self, dark: bool, level: str = "normal") -> None:
        u = card_colors(dark)["ui"]
        ring = context_ring_colors(dark)
        if level == "danger":
            conv_color = ring["crit"]
        elif level == "warn":
            conv_color = ring["warn"]
        else:
            conv_color = ring["normal"]
        self.instr_dot.set_color(ring["tools"])
        self.conv_dot.set_color(conv_color)
        self.free_dot.set_color(ring["free"])
        icon_fg = u["on_accent"] if self.compact_button.isEnabled() else u["muted"]
        self.compact_button.setIcon(svg_icon("context_compact", icon_fg, size=14))
        self.setStyleSheet(
            f"""
            QFrame#AigisContextPopup {{
                background-color: {u['panel']};
                color: {u['text']};
                border: 1px solid {u['border_ui']};
                border-radius: 10px;
            }}
            QFrame#AigisContextPopup QLabel {{
                background: transparent;
                border: none;
                color: {u['text']};
                font-size: 11px;
            }}
            QFrame#AigisContextPopup QLabel[role="muted"] {{
                color: {u['muted']};
            }}
            QFrame#AigisContextPopup QLabel[role="title"] {{
                color: {u['text']};
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#AigisCompactBtn {{
                background-color: {u['accent']};
                color: {u['on_accent']};
                border: 1px solid {u['accent']};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 700;
            }}
            QPushButton#AigisCompactBtn:hover {{
                background-color: {u['accent_hover']};
                border-color: {u['accent_hover']};
            }}
            QPushButton#AigisCompactBtn:disabled {{
                background-color: {u['surface']};
                color: {u['muted']};
                border: 1px solid {u['border_ui']};
            }}
            QPushButton#AigisCompactBtn:focus {{
                border: 2px solid {u['focus']};
            }}
            """
        )

    def retranslate_ui(self) -> None:
        self.title_label.setText(self.tr("Context Window"))
        self.instr_name_label.setText(self.tr("Instructions and tools"))
        self.conv_name_label.setText(self.tr("Conversation"))
        self.free_name_label.setText(self.tr("Free"))
        self.quota_title_label.setText(self.tr("Usage"))
        self.compact_button.setText(self.tr("Compact"))
        self.compact_button.setToolTip(
            self.tr("Summarize older turns to free up context space")
        )
