"""Native OS notification dispatcher for AIGIS (Windows Action Center, macOS, Linux)."""

import logging
import os
import shutil
import subprocess
import sys
from typing import Callable, Optional

from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QApplication, QSystemTrayIcon
from qgis.core import QgsSettings

from .icons import brand_icon

_LOGGER = logging.getLogger(__name__)
_ACTIVE_TRAY: dict[str, Optional[QSystemTrayIcon]] = {"icon": None}
_NOTIFY_KEY = "aigis/notify_on_complete"


def notifications_enabled() -> bool:
    """Return True if the user enabled completion/alert notifications in Settings."""
    try:
        return bool(QgsSettings().value(_NOTIFY_KEY, True, type=bool))
    except Exception:
        return True


def set_notifications_enabled(enabled: bool) -> None:
    """Persist whether completion/alert notifications are enabled."""
    QgsSettings().setValue(_NOTIFY_KEY, bool(enabled))


def is_notify_enabled() -> bool:
    """Alias for notifications_enabled()."""
    return notifications_enabled()


def _is_headless_platform() -> bool:
    app = QApplication.instance()
    if app is None:
        return True
    try:
        plat = (app.platformName() or "").strip().lower()
        return plat in ("offscreen", "minimal", "vnc")
    except Exception:
        return False


def _is_notification_suppressed() -> bool:
    """Suppress desktop notifications during unit tests or headless/test runs."""
    if os.environ.get("AIGIS_DISABLE_NATIVE_NOTIFY", "").strip().lower() in ("1", "true", "yes"):
        return True
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() in ("offscreen", "minimal", "vnc"):
        return True
    return "unittest" in sys.modules or "pytest" in sys.modules


def _cleanup_tray() -> None:
    tray = _ACTIVE_TRAY.get("icon")
    if tray is not None:
        try:
            tray.hide()
            tray.deleteLater()
        except Exception:
            pass
        _ACTIVE_TRAY["icon"] = None


def send_native_notification(
    title: str,
    body: str,
    kind: str = "info",
    parent=None,
    on_click: Optional[Callable[[], None]] = None,
) -> bool:
    """Dispatch a non-blocking OS notification.

    Returns True if handed off to the OS notification pipeline, or False when
    the environment is headless or OS notifications are unavailable (so the caller
    can show the 4-second inline header status badge fallback).
    """
    if _is_headless_platform() or _is_notification_suppressed():
        return False

    clean_title = (title or "AIGIS").strip()
    clean_body = (body or "").strip()

    # Primary cross-platform desktop path: QSystemTrayIcon (Windows Toast / Action Center,
    # macOS Notification Center, Linux desktop tray) with zero console flash.
    try:
        if QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages():
            _cleanup_tray()
            icon = brand_icon()
            tray = QSystemTrayIcon(icon, parent)
            _ACTIVE_TRAY["icon"] = tray
            if on_click is not None:
                tray.messageClicked.connect(on_click)
            tray.show()
            msg_icon = (
                QSystemTrayIcon.MessageIcon.Warning
                if kind in ("warn", "permission")
                else QSystemTrayIcon.MessageIcon.Critical
                if kind == "error"
                else QSystemTrayIcon.MessageIcon.Information
            )
            tray.showMessage(clean_title, clean_body, msg_icon, 5000)
            QTimer.singleShot(8000, _cleanup_tray)
            return True
    except Exception as exc:
        _LOGGER.debug("QSystemTrayIcon notification failed: %s", exc)

    # Linux fallback: notify-send
    if sys.platform.startswith("linux"):
        notify_send = shutil.which("notify-send")
        if notify_send:
            try:
                urgency = "critical" if kind == "error" else "normal"
                subprocess.Popen(
                    [notify_send, "-u", urgency, "-a", "AIGIS", clean_title, clean_body],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception as exc:
                _LOGGER.debug("notify-send failed: %s", exc)

    # macOS fallback: osascript
    if sys.platform == "darwin":
        osascript = shutil.which("osascript")
        if osascript:
            try:
                esc_t = clean_title.replace('"', '\\"')
                esc_b = clean_body.replace('"', '\\"')
                subprocess.Popen(
                    [osascript, "-e", f'display notification "{esc_b}" with title "{esc_t}"'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception as exc:
                _LOGGER.debug("osascript notification failed: %s", exc)

    return False
