"""Modern light and dark theme palette helpers matching QGIS or user override."""

import logging
from typing import Optional

from qgis.PyQt.QtGui import QPalette
from qgis.PyQt.QtWidgets import QApplication

from ..storage.settings import load_config


def is_dark(widget=None, theme_override: Optional[str] = None) -> bool:
    """Return True if dark theme should be used based on override, settings, or app palette."""
    mode = theme_override
    if mode is None:
        try:
            mode = load_config().ui_theme
        except Exception:
            mode = "auto"
    mode = (mode or "auto").strip().lower()
    if mode == "dark":
        return True
    if mode == "light":
        return False

    try:
        app = QApplication.instance()
        if app is not None:
            color = app.palette().color(QPalette.ColorRole.Window)
            return color.lightness() < 128
    except Exception as exc:
        logging.getLogger(__name__).debug("Failed reading application palette lightness: %s", exc)

    if widget is None:
        return False
    try:
        color = widget.palette().color(QPalette.ColorRole.Window)
        return color.lightness() < 128
    except Exception:
        return False


def card_colors(dark: bool) -> dict[str, dict[str, str]]:
    """Return role-specific modern design tokens for light or dark mode."""
    if dark:
        return {
            "user": {
                "bg": "#1D3658",
                "border": "#2F5485",
                "header": "#93C5FD",
                "text": "#F1F5F9",
                "quote_bg": "#152842",
                "quote_text": "#CBD5E1",
            },
            "assistant": {
                "bg": "#1E222A",
                "border": "#2E3440",
                "header": "#93C5FD",
                "text": "#E2E8F0",
                "code_bg": "#14171D",
                "quote_bg": "#171B22",
                "quote_text": "#94A3B8",
            },
            "system": {
                "bg": "#1C2129",
                "border": "#2C3340",
                "header": "#94A3B8",
                "text": "#CBD5E1",
                "err_bg": "#2B191B",
                "err_border": "#7F1D1D",
                "err_header": "#FCA5A5",
            },
            "step": {
                "bg": "#181C22",
                "border": "#2A303B",
                "title": "#CBD5E1",
                "muted": "#8B95A5",
                "detail_bg": "#12151A",
                "ok": "#34D399",
                "err": "#F87171",
                "run": "#FBBF24",
            },
            "perm": {
                "bg": "#2B2214",
                "border": "#8F6522",
                "detail_bg": "#171A20",
                "text": "#FDE68A",
                "body": "#F1F5F9",
            },
            "ui": {
                "surface": "#14171C",
                "panel": "#1C2027",
                "composer_bg": "#1C2027",
                "border": "#2B313C",
                "text": "#E2E8F0",
                "muted": "#8B95A5",
                "accent": "#3B82F6",
                "accent_hover": "#2563EB",
                "accent_soft": "#1E293B",
                "accent_border": "#2F5485",
                "send_idle": "#2D3542",
                "danger": "#EF4444",
                "danger_hover": "#DC2626",
                "ok": "#34D399",
                "warn": "#FBBF24",
                "ghost_hover": "#252B35",
                "chip_bg": "#1C212A",
                "chip_hover": "#252C38",
                "scroll": "#333A47",
            },
        }
    return {
        "user": {
            "bg": "#E8F1FD",
            "border": "#C7DDFB",
            "header": "#1D4ED8",
            "text": "#0F172A",
            "quote_bg": "#DCE8FA",
            "quote_text": "#334155",
        },
        "assistant": {
            "bg": "#FFFFFF",
            "border": "#E2E8F0",
            "header": "#2563EB",
            "text": "#1E293B",
            "code_bg": "#F1F5F9",
            "quote_bg": "#F1F5F9",
            "quote_text": "#475569",
        },
        "system": {
            "bg": "#F1F5F9",
            "border": "#E2E8F0",
            "header": "#64748B",
            "text": "#475569",
            "err_bg": "#FEF2F2",
            "err_border": "#FCA5A5",
            "err_header": "#B91C1C",
        },
        "step": {
            "bg": "#F8FAFC",
            "border": "#E2E8F0",
            "title": "#334155",
            "muted": "#64748B",
            "detail_bg": "#FFFFFF",
            "ok": "#10B981",
            "err": "#EF4444",
            "run": "#D97706",
        },
        "perm": {
            "bg": "#FFFBEB",
            "border": "#F59E0B",
            "detail_bg": "#FFFFFF",
            "text": "#92400E",
            "body": "#1E293B",
        },
        "ui": {
            "surface": "#F8FAFC",
            "panel": "#FFFFFF",
            "composer_bg": "#FFFFFF",
            "border": "#E2E8F0",
            "text": "#0F172A",
            "muted": "#64748B",
            "accent": "#2563EB",
            "accent_hover": "#1D4ED8",
            "accent_soft": "#EFF6FF",
            "accent_border": "#BFDBFE",
            "send_idle": "#CBD5E1",
            "danger": "#DC2626",
            "danger_hover": "#B91C1C",
            "ok": "#10B981",
            "warn": "#D97706",
            "ghost_hover": "#E2E8F0",
            "chip_bg": "#FFFFFF",
            "chip_hover": "#EFF6FF",
            "scroll": "#CBD5E1",
        },
    }


def menu_stylesheet(dark: bool) -> str:
    """Return high-contrast QMenu stylesheet for light or dark theme."""
    u = card_colors(dark)["ui"]
    return f"""
    QMenu {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {u['text']};
        padding: 5px 18px 5px 10px;
        border-radius: 5px;
        font-size: 11px;
    }}
    QMenu::item:selected {{
        background-color: {u['accent']};
        color: #FFFFFF;
    }}
    QMenu::item:disabled {{
        color: {u['muted']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {u['border']};
        margin: 4px 8px;
    }}
    """


def dock_stylesheet(dark: bool) -> str:
    """Return a clean, modern AI-sidebar stylesheet for the AIGIS dock."""
    u = card_colors(dark)["ui"]
    menu_qss = menu_stylesheet(dark)
    return f"""
    QWidget#AigisDockContainer {{
        background-color: {u['surface']};
        color: {u['text']};
    }}
    QFrame#AigisHeader {{
        background-color: {u['panel']};
        border: none;
        border-bottom: 1px solid {u['border']};
    }}
    QLabel#AigisBrandLabel {{
        color: {u['text']};
        font-size: 13px;
        font-weight: 700;
        border: none;
    }}
    QScrollArea#AigisFeedScroll, QWidget#AigisFeedContainer {{
        background-color: {u['surface']};
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 2px 0px 2px 0px;
    }}
    QScrollBar::handle:vertical {{
        background: {u['scroll']};
        min-height: 24px;
        border-radius: 3px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QPushButton {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 11px;
    }}
    QPushButton:hover {{
        background-color: {u['ghost_hover']};
    }}
    QPushButton:disabled {{
        color: {u['muted']};
        opacity: 0.55;
    }}
    QPushButton[ghost="true"] {{
        background-color: transparent;
        border: none;
        border-radius: 6px;
        padding: 3px 6px;
        min-width: 24px;
        min-height: 24px;
        font-size: 13px;
        color: {u['muted']};
    }}
    QPushButton[ghost="true"]:hover {{
        background-color: {u['ghost_hover']};
        color: {u['text']};
    }}
    QPushButton[ghost="true"]:disabled {{
        color: {u['border']};
    }}
    QFrame#AigisWelcomeCard {{
        background-color: transparent;
        border: none;
    }}
    QPushButton[chip="true"] {{
        background-color: {u['chip_bg']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 10px;
        padding: 8px 12px;
        font-size: 11.5px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton[chip="true"]:hover {{
        background-color: {u['chip_hover']};
        border-color: {u['accent']};
        color: {u['accent']};
    }}
    QFrame#AigisActivityBar {{
        background-color: transparent;
        border: none;
    }}
    QFrame#AigisActivityPill {{
        background-color: {u['accent_soft']};
        border: 1px solid {u['accent_border']};
        border-radius: 11px;
    }}
    QFrame#AigisComposer {{
        background-color: {u['composer_bg']};
        border: 1.5px solid {u['border']};
        border-radius: 14px;
    }}
    QFrame#AigisComposer[focused="true"] {{
        border: 1.5px solid {u['accent']};
    }}
    QFrame#AigisQuoteBanner {{
        background-color: {u['surface']};
        border: 1px solid {u['border']};
        border-left: 3px solid {u['accent']};
        border-radius: 7px;
    }}
    QPlainTextEdit#AigisInput {{
        background-color: transparent;
        color: {u['text']};
        border: none;
        padding: 2px;
        font-size: 12px;
    }}
    QComboBox#AigisModelCombo {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 10px;
        padding: 2px 10px;
        font-size: 11px;
        min-height: 22px;
    }}
    QComboBox#AigisModelCombo:hover {{
        border-color: {u['accent']};
    }}
    QPushButton#AigisSendBtn {{
        background-color: {u['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 16px;
        min-width: 32px;
        max-width: 32px;
        min-height: 32px;
        max-height: 32px;
        padding: 0px;
    }}
    QPushButton#AigisSendBtn[hasText="false"] {{
        background-color: {u['send_idle']};
    }}
    QPushButton#AigisSendBtn:hover {{
        background-color: {u['accent_hover']};
    }}
    QPushButton#AigisSendBtn:disabled {{
        background-color: {u['border']};
        color: {u['muted']};
    }}
    QPushButton#AigisStopBtn {{
        background-color: {u['danger']};
        color: #FFFFFF;
        border: none;
        border-radius: 16px;
        min-width: 32px;
        max-width: 32px;
        min-height: 32px;
        max-height: 32px;
        padding: 0px;
    }}
    QPushButton#AigisStopBtn:hover {{
        background-color: {u['danger_hover']};
    }}
    QPushButton#AigisModelBtn, QPushButton#AigisPermBtn {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 12px;
        padding: 4px 9px;
        font-size: 11px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#AigisModelBtn:hover, QPushButton#AigisPermBtn:hover {{
        border-color: {u['accent']};
    }}
    QFrame#AigisAttachmentChip {{
        background-color: {u['surface']};
        border: 1px solid {u['border']};
        border-radius: 8px;
    }}
    QPushButton#AigisAttachmentClose {{
        background: transparent;
        border: none;
        border-radius: 7px;
        padding: 0px;
        min-width: 16px;
        max-width: 16px;
        min-height: 16px;
        max-height: 16px;
    }}
    QPushButton#AigisAttachmentClose:hover {{
        background-color: {u['ghost_hover']};
    }}
    {menu_qss}
    QPushButton#AigisJumpBtn {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 15px;
        padding: 5px 12px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#AigisJumpBtn:hover {{
        background-color: {u['accent']};
        color: #FFFFFF;
        border-color: {u['accent']};
    }}
    QPushButton#AigisJumpBtn[unread="true"] {{
        background-color: {u['accent']};
        color: #FFFFFF;
        border: 1px solid {u['accent']};
    }}
    QPushButton#AigisJumpBtn[unread="true"]:hover {{
        background-color: {u['accent_hover']};
        border-color: {u['accent_hover']};
    }}
    QToolTip {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        padding: 4px 6px;
        font-size: 11px;
    }}
    """
