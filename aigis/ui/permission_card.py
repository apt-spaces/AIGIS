"""Permission card with three risk tiers: Read, Modify, Destructive."""

import re
from typing import Optional

from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from ..bridge.acp_client import READ_ONLY_AIGIS_TOOLS, select_permission_option
from ..scripting.ast_guard import (
    is_destructive_pyqgis_script,
    is_turbo_safe_pyqgis_script,
)
from .icons import svg_pixmap
from .theme import FONT_FAMILY, card_colors, is_dark

TIER_READ = 1
TIER_MODIFY = 2
TIER_DESTRUCTIVE = 3

_DESTRUCTIVE_RISKS = frozenset({"destructive", "irreversible"})
_DESTRUCTIVE_TOOLS = frozenset(
    {
        "delete_field",
        "execute_sql_write",
    }
)
_DELETE_TOOLS = frozenset({"delete_field", "execute_sql_write"})
_DESTRUCTIVE_WORDS = ("delete", "drop", "truncate", "overwrite", "erase")

_TITLE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*(?:\[([A-Za-z_]+)\])?")

# Living Topography WCAG AA light and dark tier colors (from contrast_v3.json).
_TIER_COLORS = {
    False: {
        TIER_READ: {"text": "#065F46", "bg": "#ECFDF5", "border": "#047857", "solid": "#047857", "solid_text": "#FFFFFF"},
        TIER_MODIFY: {"text": "#92400E", "bg": "#FFFBEB", "border": "#B45309", "solid": "#B45309", "solid_text": "#FFFFFF"},
        TIER_DESTRUCTIVE: {"text": "#991B1B", "bg": "#FEF2F2", "border": "#B91C1C", "solid": "#B91C1C", "solid_text": "#FFFFFF"},
        "focus": "#1D4ED8",
    },
    True: {
        TIER_READ: {"text": "#6EE7B7", "bg": "#0B2B23", "border": "#2ED4A7", "solid": "#2ED4A7", "solid_text": "#04231C"},
        TIER_MODIFY: {"text": "#FCD34D", "bg": "#2D210E", "border": "#F59E0B", "solid": "#FCD34D", "solid_text": "#1C1609"},
        TIER_DESTRUCTIVE: {"text": "#FCA5A5", "bg": "#33161B", "border": "#EF4444", "solid": "#FCA5A5", "solid_text": "#1F1013"},
        "focus": "#60A5FA",
    },
}

_TIER_ICONS = {TIER_READ: "step_ok", TIER_MODIFY: "shield", TIER_DESTRUCTIVE: "trash"}


def _resolve_action_kind(title: str, detail: str, tier: int) -> str:
    """Classify confirmation button context as 'delete', 'code', or 'modify'."""
    match = _TITLE_RE.match(title or "")
    name = ((match.group(1) or "") if match else "").strip().lower()
    risk = ((match.group(2) or "") if match else "").strip().lower()
    low_title = (title or "").lower()

    if name == "run_pyqgis_script" or risk == "code":
        if detail and is_destructive_pyqgis_script(detail):
            return "delete"
        return "code"

    if name == "remove_layer":
        return "modify"

    if (
        name in _DELETE_TOOLS
        or any(w in name for w in _DESTRUCTIVE_WORDS)
        or any(w in low_title for w in _DESTRUCTIVE_WORDS)
        or (risk == "destructive")
    ):
        return "delete"

    if tier >= TIER_DESTRUCTIVE:
        return "delete"
    return "modify"


def tier_palette(dark: bool, tier: int) -> dict[str, str]:
    """Return the color set for *tier* in light or dark mode."""
    return dict(_TIER_COLORS[bool(dark)][_clamp_tier(tier)])


def _clamp_tier(tier: int) -> int:
    try:
        value = int(tier)
    except (TypeError, ValueError):
        return TIER_MODIFY
    return max(TIER_READ, min(TIER_DESTRUCTIVE, value))


def classify_risk_tier(
    tool_name: str, destructive: bool = False, registry=None
) -> int:
    """Return 1 (Read), 2 (Modify) or 3 (Destructive) for a tool.

    *destructive* forces tier 3. When a ToolRegistry is given, its risk
    metadata decides; otherwise the read-only set and known destructive
    tool names are used. Unknown tools default to tier 2.
    """
    if destructive:
        return TIER_DESTRUCTIVE
    name = str(tool_name or "").strip().lower()
    if registry is not None and name:
        try:
            spec = registry.get(name)
        except Exception:
            spec = None
        if spec is not None:
            risk = str(getattr(spec.risk, "value", spec.risk)).lower()
            if risk in _DESTRUCTIVE_RISKS:
                return TIER_DESTRUCTIVE
            if risk == "read":
                return TIER_READ
            return TIER_MODIFY
    if name in READ_ONLY_AIGIS_TOOLS:
        return TIER_READ
    if name in _DESTRUCTIVE_TOOLS or any(w in name for w in _DESTRUCTIVE_WORDS):
        return TIER_DESTRUCTIVE
    return TIER_MODIFY


def tier_requires_confirmation(tier: int, mode: Optional[str] = None) -> bool:
    """Return True if a *tier* request must wait for the user under *mode*."""
    tier = _clamp_tier(tier)
    perm_mode = (mode or "default").strip().lower()
    if perm_mode == "review":
        return True
    if tier >= TIER_DESTRUCTIVE:
        return True
    if tier == TIER_READ:
        return False
    return perm_mode not in ("auto", "turbo")


def infer_tier_from_title(title: str) -> int:
    """Infer a tier from titles like ``remove_layer [reversible]``.

    Never returns tier 1: a request that reaches the card is still pending,
    so the lowest inferred tier is Modify.
    """
    match = _TITLE_RE.match(title or "")
    if not match:
        return TIER_MODIFY
    name, risk = match.group(1), (match.group(2) or "").lower()
    if name.strip().lower() == "remove_layer":
        return TIER_MODIFY
    destructive = risk in _DESTRUCTIVE_RISKS
    return max(TIER_MODIFY, classify_risk_tier(name, destructive=destructive))


class PermissionCard(QFrame):
    """Approve/Reject card with a risk tier badge; shrinks to one line once decided."""

    decided = pyqtSignal(object, object)

    def __init__(
        self,
        rpc_id,
        title: str,
        options: list[dict],
        detail: str = "",
        parent=None,
        tier: Optional[int] = None,
    ):
        super().__init__(parent)
        self._rpc_id = rpc_id
        self._options = options
        self._raw_display_title = title
        self._decided_status = ""
        inferred = _clamp_tier(tier) if tier is not None else infer_tier_from_title(title)
        self._action_kind = _resolve_action_kind(title, detail, inferred)
        if self._action_kind == "code":
            if detail and is_turbo_safe_pyqgis_script(detail):
                self._tier = TIER_MODIFY
            elif detail:
                self._tier = TIER_DESTRUCTIVE
            else:
                self._tier = TIER_MODIFY
        else:
            self._tier = inferred

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self.tier_icon = QLabel(self)
        self.tier_icon.setFixedSize(16, 16)
        header.addWidget(self.tier_icon)
        self.tier_label = QLabel(self)
        self.tier_label.setObjectName("AigisTierBadge")
        header.addWidget(self.tier_label)
        self.tier_hint = QLabel(self)
        self.tier_hint.setObjectName("AigisTierHint")
        self.tier_hint.setWordWrap(True)
        self.tier_hint.setMinimumWidth(0)
        self.tier_hint.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        header.addWidget(self.tier_hint, 1)
        layout.addLayout(header)

        display_title = title
        if self._tier == TIER_MODIFY and self._action_kind == "modify":
            display_title = re.sub(
                r"\[(destructive|irreversible)\]",
                "[reversible]",
                display_title,
                count=1,
                flags=re.IGNORECASE,
            )
        effective_detail = detail
        if len(display_title) > 120 and not detail:
            display_title = display_title[:119] + "..."
            effective_detail = title
        self._raw_display_title = display_title

        self.prompt_label = QLabel(
            self.tr("Permission requested: {0}").format(display_title), self
        )
        self.prompt_label.setWordWrap(True)
        self.prompt_label.setMinimumWidth(0)
        self.prompt_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        layout.addWidget(self.prompt_label)

        self.detail_view = None
        if effective_detail:
            self.detail_view = QPlainTextEdit(self)
            self.detail_view.setReadOnly(True)
            self.detail_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self.detail_view.setMaximumHeight(72)
            self.detail_view.setPlainText(effective_detail)
            layout.addWidget(self.detail_view)

        self._btn_row_widget = QFrame(self)
        self._btn_row_widget.setStyleSheet("border: none; background: transparent;")
        btn_row = QHBoxLayout(self._btn_row_widget)
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(6)
        btn_row.addStretch(1)

        self.reject_button = QPushButton(self)
        self.reject_button.setObjectName("AigisRejectBtn")
        self.approve_button = QPushButton(self)
        self.approve_button.setObjectName("AigisApproveBtn")
        for btn in (self.reject_button, self.approve_button):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setMinimumHeight(26)

        self.approve_button.clicked.connect(self._on_approve)
        self.reject_button.clicked.connect(self._on_reject)

        btn_row.addWidget(self.reject_button)
        btn_row.addWidget(self.approve_button)
        layout.addWidget(self._btn_row_widget)

        self.retranslate_ui()
        self.restyle()

        if self._tier == TIER_READ:
            # Read-only requests need no decision: show a compact row and approve at once.
            self._btn_row_widget.setVisible(False)
            if self.detail_view is not None:
                self.detail_view.setVisible(False)
            QTimer.singleShot(0, self._auto_approve)

    @property
    def tier(self) -> int:
        """Risk tier: 1 Read, 2 Modify, 3 Destructive."""
        return self._tier

    @property
    def requires_manual_confirmation(self) -> bool:
        """True when this card can only be resolved by a user click or Esc."""
        return self._tier != TIER_READ

    @property
    def action_kind(self) -> str:
        """Context action kind: 'delete', 'code', or 'modify'."""
        return self._action_kind

    def _tier_text(self) -> tuple[str, str]:
        if self._tier == TIER_READ:
            return self.tr("Read & Inspect"), self.tr("Read only. Runs automatically.")
        if self._action_kind == "code":
            if self._tier == TIER_DESTRUCTIVE:
                return (
                    self.tr("Permanent Disk Change"),
                    self.tr("Cannot be undone. Always asks for approval, even in Turbo mode."),
                )
            return (
                self.tr("Code Execution"),
                self.tr("Review this PyQGIS script before running it."),
            )
        if self._tier == TIER_DESTRUCTIVE:
            return (
                self.tr("Permanent Disk Change"),
                self.tr("Cannot be undone. Always asks for approval, even in Turbo mode."),
            )
        return (
            self.tr("Reversible Project Edit"),
            self.tr("Changes the project. Can be undone via 1-Click Undo."),
        )

    def restyle(self) -> None:
        """Apply current light/dark theme colors."""
        dark = is_dark(self)
        c = tier_palette(dark, self._tier)
        u = card_colors(dark)["ui"]
        focus = _TIER_COLORS[dark]["focus"]
        self.setStyleSheet(
            f"PermissionCard {{ font-family: \"{FONT_FAMILY}\"; background-color: {c['bg']}; "
            f"border: 1px solid {c['border']}; border-radius: 8px; }}"
        )
        icon_name = "shield" if self._action_kind == "code" else _TIER_ICONS[self._tier]
        self.tier_icon.setPixmap(svg_pixmap(icon_name, c["text"], 16))
        self.tier_label.setStyleSheet(
            f"font-weight: 700; font-size: 11px; color: {c['text']}; "
            "background: transparent; border: none;"
        )
        self.tier_hint.setStyleSheet(
            f"font-size: 10.5px; color: {c['text']}; background: transparent; border: none;"
        )
        self.prompt_label.setStyleSheet(
            f"font-weight: 600; font-size: 11px; color: {c['text']}; "
            "background: transparent; border: none;"
        )
        if self.detail_view is not None:
            self.detail_view.setStyleSheet(
                f"font-family: \"{FONT_FAMILY}\"; font-size: 10.5px; "
                f"background-color: {u['surface']}; "
                f"color: {u['text']}; "
                f"border: 1px solid {c['border']}; border-radius: 5px;"
            )
        self.approve_button.setStyleSheet(
            f"QPushButton {{ background-color: {c['solid']}; color: {c['solid_text']}; "
            f"border: 2px solid {c['solid']}; border-radius: 7px; padding: 2px 10px; "
            "font-size: 11px; font-weight: 600; }"
            f"QPushButton:hover {{ border-color: {c['solid_text']}; }}"
            f"QPushButton:focus {{ border: 2px solid {focus}; }}"
            f"QPushButton:disabled {{ background-color: {c['bg']}; color: {c['text']}; "
            f"border-color: {c['border']}; }}"
        )
        self.reject_button.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {c['text']}; "
            f"border: 2px solid {c['border']}; border-radius: 7px; padding: 2px 10px; "
            "font-size: 11px; font-weight: 600; }"
            f"QPushButton:hover {{ background-color: {c['border']}; color: {c['bg']}; }}"
            f"QPushButton:focus {{ border: 2px solid {focus}; }}"
            f"QPushButton:disabled {{ color: {c['text']}; }}"
        )

    def retranslate_ui(self) -> None:
        """Refresh translated label and button texts on language change."""
        badge, hint = self._tier_text()
        self.tier_label.setText(badge)
        self.tier_hint.setText(hint)
        base = self.tr("Permission requested: {0}").format(self._raw_display_title)
        if self._decided_status:
            self.prompt_label.setText(f"{base} ({self.tr(self._decided_status)})")
        else:
            self.prompt_label.setText(base)
        deny_text = self.tr("Deny")
        self.reject_button.setText(deny_text)
        self.reject_button.setToolTip(f"{deny_text} (Esc)")
        self.reject_button.setAccessibleName(f"{deny_text} (Esc)")
        if self._action_kind == "delete":
            approve_text = self.tr("Allow Delete")
        elif self._action_kind == "code":
            approve_text = self.tr("Allow Run")
        else:
            approve_text = self.tr("Allow")
        self.approve_button.setText(approve_text)
        self.approve_button.setToolTip(approve_text)
        self.approve_button.setAccessibleName(approve_text)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and not self._decided_status:
            event.accept()
            self._on_reject()
            return
        super().keyPressEvent(event)

    def _auto_approve(self) -> None:
        if not self._decided_status:
            self._on_approve()

    def _on_approve(self) -> None:
        if self._decided_status:
            return
        self._decided_status = "Approved"
        self._lock(self.tr("Approved"))
        opt_id = select_permission_option(self._options, allow=True)
        self.decided.emit(self._rpc_id, opt_id)

    def _on_reject(self) -> None:
        if self._decided_status:
            return
        self._decided_status = "Rejected"
        self._lock(self.tr("Rejected"))
        opt_id = select_permission_option(self._options, allow=False)
        self.decided.emit(self._rpc_id, opt_id)

    def _lock(self, status_text: str) -> None:
        self.approve_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self._btn_row_widget.setVisible(False)
        if self.detail_view is not None:
            self.detail_view.setVisible(False)
        self.prompt_label.setText(f"{self.prompt_label.text()} ({status_text})")
