"""Lightweight themed toast notification shown when AIGIS finishes or needs attention."""

from typing import Callable, Optional

from qgis.PyQt.QtCore import QPoint, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)
from qgis.core import QgsSettings

from .icons import brand_pixmap
from .theme import is_dark, toast_stylesheet

NOTIFY_SETTINGS_KEY = "aigis/notify_on_complete"
_ACTIVE_TOAST: Optional["NotificationToast"] = None


def notifications_enabled() -> bool:
    """Return True when completion pop-up notifications are enabled (default: True)."""
    try:
        val = QgsSettings().value(NOTIFY_SETTINGS_KEY, True, type=bool)
        return bool(val)
    except Exception:
        return True


def set_notifications_enabled(enabled: bool) -> bool:
    """Persist the completion notification preference in QgsSettings."""
    flag = bool(enabled)
    try:
        QgsSettings().setValue(NOTIFY_SETTINGS_KEY, flag)
    except Exception:
        pass
    return flag


class NotificationToast(QFrame):
    """Non-activating floating toast card matching AIGIS Light/Dark theme."""

    clicked = pyqtSignal()

    def __init__(
        self,
        title: str,
        body: str,
        kind: str = "info",
        parent=None,
        timeout_ms: int = 5000,
    ):
        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(parent, flags)
        self.setObjectName("AigisToast")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFixedWidth(320)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._kind = (kind or "info").strip().lower()
        self._timeout_ms = max(0, int(timeout_ms))

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 10, 10)
        outer.setSpacing(10)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(20, 20)
        self.icon_label.setPixmap(brand_pixmap(20))
        self.icon_label.setStyleSheet("background: transparent; border: none;")
        outer.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_label = QLabel(str(title or ""), self)
        self.title_label.setObjectName("AigisToastTitle")
        self.title_label.setWordWrap(True)
        text_col.addWidget(self.title_label)

        self.body_label = QLabel(str(body or ""), self)
        self.body_label.setObjectName("AigisToastBody")
        self.body_label.setWordWrap(True)
        text_col.addWidget(self.body_label)
        outer.addLayout(text_col, 1)

        self.close_button = QPushButton("×", self)
        self.close_button.setObjectName("AigisToastClose")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.close)
        outer.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)

        self.apply_theme()
        self.adjustSize()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.close)
        if self._timeout_ms > 0:
            self._timer.start(self._timeout_ms)

    def apply_theme(self) -> None:
        """Apply current Light/Dark stylesheet to the toast."""
        dark = is_dark(self.parentWidget() or self)
        self.setStyleSheet(toast_stylesheet(dark, self._kind))

    def position_near(self, anchor=None, margin: int = 16) -> None:
        """Move toast to the bottom-right corner of *anchor* window or primary screen."""
        self.adjustSize()
        rect = None
        if anchor is not None:
            try:
                win = anchor.window() if hasattr(anchor, "window") else anchor
                if win is not None and hasattr(win, "isVisible") and win.isVisible():
                    geo = win.frameGeometry()
                    if geo.width() > 200 and geo.height() > 150:
                        rect = geo
            except Exception:
                rect = None
        if rect is None:
            app = QApplication.instance()
            if app is not None:
                screen = app.primaryScreen()
                if screen is not None:
                    rect = screen.availableGeometry()
        if rect is None:
            return
        x = rect.right() - self.width() - margin
        y = rect.bottom() - self.height() - margin
        self.move(QPoint(max(rect.left() + margin, x), max(rect.top() + margin, y)))

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()
        self.close()
        super().mousePressEvent(event)


def dismiss_active_toast() -> None:
    """Close any currently displayed notification toast."""
    global _ACTIVE_TOAST
    toast = _ACTIVE_TOAST
    _ACTIVE_TOAST = None
    if toast is not None:
        try:
            toast.close()
        except Exception:
            pass


def show_notification_toast(
    title: str,
    body: str,
    kind: str = "info",
    parent=None,
    timeout_ms: int = 5000,
    on_click: Optional[Callable[[], None]] = None,
) -> Optional[NotificationToast]:
    """Display a themed completion toast if notifications are enabled in settings."""
    global _ACTIVE_TOAST
    if not notifications_enabled():
        return None

    dismiss_active_toast()
    toast = NotificationToast(
        title=title,
        body=body,
        kind=kind,
        parent=parent,
        timeout_ms=timeout_ms,
    )
    if on_click is not None:
        toast.clicked.connect(on_click)

    def _clear_ref(_obj=None, t=toast) -> None:
        global _ACTIVE_TOAST
        if _ACTIVE_TOAST is t:
            _ACTIVE_TOAST = None

    toast.destroyed.connect(_clear_ref)
    toast.position_near(parent)
    toast.show()
    _ACTIVE_TOAST = toast
    return toast
