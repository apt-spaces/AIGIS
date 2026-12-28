"""Ultra-compact collapsible tool execution timeline row and turn group widgets."""

import time
from typing import Optional

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import svg_icon, svg_pixmap
from .theme import FONT_FAMILY, card_colors, is_dark


def _truncate_title(text: str, max_len: int = 90) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + "…"


class StepCard(QFrame):
    """Shows live tool-call status (running/ok/error), duration, and details as a slim timeline row."""

    def __init__(self, title: str, detail: str = "", parent=None):
        super().__init__(parent)
        self._title = title
        self._detail = detail
        self._expanded = False
        self._state = "running"

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 2, 4, 2)
        root.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(6)

        self.status_label = QLabel(self)
        self.status_label.setFixedSize(14, 14)
        header.addWidget(self.status_label)

        self.title_label = QLabel(_truncate_title(title), self)
        self.title_label.setToolTip(title)
        self.title_label.setWordWrap(False)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        header.addWidget(self.title_label, 1)

        self.duration_label = QLabel("", self)
        header.addWidget(self.duration_label)

        self.toggle_button = QPushButton(self)
        self.toggle_button.setFixedSize(20, 20)
        self.toggle_button.setIconSize(QSize(12, 12))
        self.toggle_button.setProperty("ghost", True)
        self.toggle_button.setToolTip(self.tr("Show/hide tool details"))
        self.toggle_button.clicked.connect(self.toggle_details)
        header.addWidget(self.toggle_button)

        root.addLayout(header)

        self.detail_view = QPlainTextEdit(self)
        self.detail_view.setReadOnly(True)
        self.detail_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.detail_view.setMaximumHeight(120)
        self.detail_view.setPlainText(detail)
        self.detail_view.setVisible(False)
        root.addWidget(self.detail_view)

        self.restyle()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_details()
        super().mouseReleaseEvent(event)

    def restyle(self) -> None:
        """Apply current light/dark theme colors."""
        pal = card_colors(is_dark(self))
        c = pal["step"]
        u = pal["ui"]
        badge_color = (
            c["ok"]
            if self._state == "ok"
            else (c["err"] if self._state == "err" else c["run"])
        )
        line_color = badge_color if self._state != "ok" else c["border"]
        self.setStyleSheet(
            f"StepCard {{ margin-left: 6px; background: transparent; border: none; "
            f"border-left: 2px solid {line_color}; border-radius: 0px; }}"
            f"StepCard:hover {{ background-color: {u['ghost_hover']}; }}"
        )
        icon_name = (
            "step_ok"
            if self._state == "ok"
            else ("step_err" if self._state == "err" else "step_run")
        )
        self.status_label.setPixmap(svg_pixmap(icon_name, badge_color, size=13))
        self.status_label.setStyleSheet("background: transparent; border: none;")
        self.title_label.setStyleSheet(
            f"font-family: \"{FONT_FAMILY}\"; font-weight: 500; font-size: 10.5px; "
            f"color: {c['muted']}; background: transparent; border: none;"
        )
        self.duration_label.setStyleSheet(
            f"font-family: \"{FONT_FAMILY}\"; color: {c['muted']}; font-size: 10px; background: transparent; border: none;"
        )
        chev = "chevron_down" if self._expanded else "chevron_right"
        self.toggle_button.setIcon(svg_icon(chev, c["muted"], size=12))
        self.toggle_button.setText("")
        self.detail_view.setStyleSheet(
            f"font-family: \"{FONT_FAMILY}\"; font-size: 10.5px; "
            f"background-color: {c['detail_bg']}; color: {c['title']}; "
            f"border: 1px solid {c['border']}; border-radius: 6px;"
        )

    def toggle_details(self) -> None:
        """Show or hide the detail pane."""
        self._expanded = not self._expanded
        self.detail_view.setVisible(self._expanded)
        self.restyle()

    def set_running(self, detail: str = "") -> None:
        """Mark step as currently executing."""
        self._state = "running"
        if detail:
            self._detail = detail
            self.detail_view.setPlainText(detail)
        self.restyle()

    def set_finished(
        self, ok: bool, detail: str = "", duration_ms: int = -1
    ) -> None:
        """Mark step as completed (success or failure) with optional duration."""
        self._state = "ok" if ok else "err"
        if duration_ms >= 0:
            self.duration_label.setText(f"{duration_ms} ms")
        if detail:
            if self._detail:
                combined = f"{self._detail}\n\n--- Result ---\n{detail}"
            else:
                combined = detail
            self._detail = combined
            self.detail_view.setPlainText(combined)
        self.restyle()


class TurnStepsGroup(QFrame):
    """Collapsible slim group containing all tool-call StepCards for one response turn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisTurnStepsGroup")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

        self._started_at = time.monotonic()
        self._elapsed_s: Optional[float] = None
        self._finalized = False
        self._expanded = True
        self.steps: list[StepCard] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 1, 2, 1)
        root.setSpacing(2)

        self.header_frame = QFrame(self)
        self.header_frame.setObjectName("AigisTurnStepsHeader")
        self.header_frame.setCursor(Qt.CursorShape.PointingHandCursor)
        hdr = QHBoxLayout(self.header_frame)
        hdr.setContentsMargins(4, 2, 4, 2)
        hdr.setSpacing(5)

        self.icon_label = QLabel(self.header_frame)
        self.icon_label.setFixedSize(12, 12)
        hdr.addWidget(self.icon_label)

        self.summary_label = QLabel("", self.header_frame)
        self.summary_label.setMinimumWidth(0)
        self.summary_label.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
        )
        hdr.addWidget(self.summary_label)

        self.chevron_label = QLabel(self.header_frame)
        self.chevron_label.setFixedSize(11, 11)
        hdr.addWidget(self.chevron_label)
        hdr.addStretch(1)

        root.addWidget(self.header_frame)

        self.steps_container = QWidget(self)
        self.steps_layout = QVBoxLayout(self.steps_container)
        self.steps_layout.setContentsMargins(6, 1, 0, 2)
        self.steps_layout.setSpacing(2)
        root.addWidget(self.steps_container)

        self.restyle()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.pos()
            if self.header_frame.geometry().contains(pos):
                self.toggle_expanded()
        super().mouseReleaseEvent(event)

    def add_step(self, step: StepCard) -> None:
        """Append a StepCard into this turn group and refresh summary."""
        step.setParent(self.steps_container)
        self.steps.append(step)
        self.steps_layout.addWidget(step)
        self._update_summary()

    def refresh_state(self) -> None:
        """Update header status icon and summary after a child step updates."""
        self._update_summary()

    def set_expanded(self, expanded: bool) -> None:
        """Expand or collapse the nested StepCards."""
        self._expanded = bool(expanded)
        self.steps_container.setVisible(self._expanded)
        self.restyle()

    def toggle_expanded(self) -> None:
        """Toggle visibility of the nested StepCards."""
        self.set_expanded(not self._expanded)

    def finalize(self, collapse: bool = True, duration_s: Optional[float] = None) -> None:
        """Mark the turn complete and collapse by default into a compact 1-line summary."""
        if self._finalized:
            return
        self._finalized = True
        if duration_s is not None:
            self._elapsed_s = max(0.0, float(duration_s))
        else:
            self._elapsed_s = max(0.1, time.monotonic() - self._started_at)
        self._update_summary()
        if collapse:
            self.set_expanded(False)
        else:
            self.restyle()

    def _has_error(self) -> bool:
        return any(getattr(s, "_state", "") == "err" for s in self.steps)

    def _is_running(self) -> bool:
        if self._finalized:
            return False
        return any(getattr(s, "_state", "") == "running" for s in self.steps)

    @staticmethod
    def _format_duration(seconds: float) -> str:
        if seconds >= 60:
            mins = int(seconds // 60)
            rem = int(seconds % 60)
            return f"{mins}m {rem}s"
        if seconds >= 10:
            return f"{int(round(seconds))}s"
        return f"{seconds:.1f}s"

    def _update_summary(self) -> None:
        count = len(self.steps)
        if not self._finalized:
            latest = self.steps[-1]._title if self.steps else ""
            short = _truncate_title(latest, max_len=42)
            if count <= 1:
                txt = self.tr("Running {0}…").format(short) if short else self.tr("Working…")
            else:
                txt = self.tr("Running {0}… ({1} steps)").format(short, count)
        else:
            dur = self._format_duration(self._elapsed_s or 0.1)
            if count == 1:
                txt = self.tr("Worked for {0} · 1 step").format(dur)
            else:
                txt = self.tr("Worked for {0} · {1} steps").format(dur, count)
        self.summary_label.setText(txt)
        self.restyle()

    def restyle(self) -> None:
        """Apply muted, compact styling below bubble chat visual hierarchy."""
        pal = card_colors(is_dark(self))
        c = pal["step"]
        u = pal["ui"]
        self.setStyleSheet(
            "QFrame#AigisTurnStepsGroup { background: transparent; border: none; }"
        )
        self.header_frame.setStyleSheet(
            f"QFrame#AigisTurnStepsHeader {{ background: transparent; border: none; border-radius: 5px; }}"
            f"QFrame#AigisTurnStepsHeader:hover {{ background-color: {u['ghost_hover']}; }}"
        )
        if self._is_running():
            icon_name = "step_run"
            icon_color = c["run"]
        elif self._has_error():
            icon_name = "step_err"
            icon_color = c["err"]
        else:
            icon_name = "step_ok"
            icon_color = c["muted"]

        self.icon_label.setPixmap(svg_pixmap(icon_name, icon_color, size=11))
        self.icon_label.setStyleSheet("background: transparent; border: none;")
        self.summary_label.setStyleSheet(
            f"color: {c['muted']}; font-size: 10.5px; font-weight: 500; "
            f"background: transparent; border: none;"
        )
        chev = "chevron_down" if self._expanded else "chevron_right"
        self.chevron_label.setPixmap(svg_pixmap(chev, c["muted"], size=11))
        self.chevron_label.setStyleSheet("background: transparent; border: none;")
        for step in self.steps:
            step.restyle()
