"""Modern light and dark theme palette helpers matching QGIS or user override."""

import logging
import os
from typing import Optional

from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QPalette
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


FONT_FAMILY = "Plus Jakarta Sans"
_FONT_FILES = (
    "PlusJakartaSans-ExtraLight.ttf",
    "PlusJakartaSans-Light.ttf",
    "PlusJakartaSans-Regular.ttf",
    "PlusJakartaSans-Medium.ttf",
    "PlusJakartaSans-SemiBold.ttf",
    "PlusJakartaSans-Bold.ttf",
    "PlusJakartaSans-ExtraBold.ttf",
)
_FONTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fonts"))
_fonts_state = {"loaded": False, "ids": []}


def load_ui_fonts() -> bool:
    """Register the bundled Plus Jakarta Sans files once; no network or CDN is used."""
    if _fonts_state["loaded"]:
        return bool(_fonts_state["ids"])
    if QApplication.instance() is None:
        return False
    _fonts_state["loaded"] = True
    for name in _FONT_FILES:
        path = os.path.join(_FONTS_DIR, name)
        if not os.path.isfile(path):
            continue
        font_id = QFontDatabase.addApplicationFont(path)
        if font_id >= 0:
            _fonts_state["ids"].append(font_id)
    return bool(_fonts_state["ids"])


def ui_font(pixel_size: int = 12, bold: bool = False) -> QFont:
    """Return a QFont of the single Plus Jakarta Sans UI family at regular or bold weight."""
    load_ui_fonts()
    font = QFont(FONT_FAMILY)
    font.setPixelSize(int(pixel_size))
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    font.setKerning(True)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.2)
    font.setWordSpacing(0.6)
    return font


def _channel(value: int) -> float:
    c = value / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG 2.x contrast ratio between two #RRGGBB colors."""
    la, lb = _luminance(foreground), _luminance(background)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


MENTION_TYPES = ("skill", "layer", "point", "line", "polygon", "raster")


def mention_colors(dark: bool) -> dict[str, dict[str, str]]:
    """Foreground, background and border colors for the six atomic mention types (Living Topography)."""
    if dark:
        spec = {
            "skill": ("#DDD6FE", "#231B42", "#A78BFA"),
            "layer": ("#67E8F9", "#083344", "#67E8F9"),
            "point": ("#93C5FD", "#172554", "#93C5FD"),
            "line": ("#FCD34D", "#2E2210", "#FCD34D"),
            "polygon": ("#6EE7B7", "#0D2B24", "#6EE7B7"),
            "raster": ("#FDBA74", "#2C160C", "#FDBA74"),
        }
    else:
        spec = {
            "skill": ("#4C1D95", "#EFEAFF", "#6D28D9"),
            "layer": ("#0E7490", "#ECFEFF", "#0E7490"),
            "point": ("#1D4ED8", "#EFF6FF", "#1D4ED8"),
            "line": ("#92400E", "#FFFBEB", "#92400E"),
            "polygon": ("#065F46", "#ECFDF5", "#065F46"),
            "raster": ("#9A3412", "#FFF7ED", "#9A3412"),
        }
    return {k: {"fg": v[0], "bg": v[1], "border": v[2]} for k, v in spec.items()}


def context_ring_colors(dark: bool) -> dict[str, str]:
    """Arc colors for the Context Window ring: normal below 70%, warn 70-89%, crit from 90%."""
    if dark:
        return {
            "normal": "#2ED4A7",
            "warn": "#FCD34D",
            "crit": "#FCA5A5",
            "track": "#1E3350",
            "free": "#1E3350",
            "tools": "#38BDF8",
        }
    return {
        "normal": "#047857",
        "warn": "#B45309",
        "crit": "#B91C1C",
        "track": "#D2E1EF",
        "free": "#E4EEF7",
        "tools": "#0369A1",
    }


def perm_mode_colors(dark: bool) -> dict[str, dict[str, str]]:
    """Per permission mode foreground, background and border; Turbo carries a calm amber accent."""
    u = card_colors(dark)["ui"]
    turbo_fg = "#FCD34D" if dark else "#92400E"
    turbo_bg = "#2D210E" if dark else "#FFFBEB"
    turbo_border = "#F59E0B" if dark else "#B45309"
    base = {"fg": u["text"], "bg": u["surface"], "border": u["border_ui"]}
    return {
        "review": dict(base),
        "default": dict(base),
        "auto": dict(base),
        "turbo": {"fg": turbo_fg, "bg": turbo_bg, "border": turbo_border},
    }


def card_colors(dark: bool) -> dict[str, dict[str, str]]:
    """Return Living Topography design tokens (WCAG AA 58/58 verified) for light or dark mode."""
    if dark:
        return {
            "user": {
                "bg": "#0F2A3A",
                "border": "#1E4D66",
                "header": "#38BDF8",
                "text": "#F0F6FC",
                "code_bg": "#15263E",
                "quote_bg": "#133548",
                "quote_text": "#B8CAE0",
            },
            "assistant": {
                "bg": "#0E1B2E",
                "border": "#1E3350",
                "header": "#2ED4A7",
                "text": "#F0F6FC",
                "code_bg": "#15263E",
                "quote_bg": "#15263E",
                "quote_text": "#B8CAE0",
            },
            "system": {
                "bg": "#0E1B2E",
                "border": "#1E3350",
                "header": "#8EA6C2",
                "text": "#B8CAE0",
                "err_bg": "#33161B",
                "err_border": "#7F1D1D",
                "err_header": "#FCA5A5",
            },
            "step": {
                "bg": "#0E1B2E",
                "border": "#1E3350",
                "title": "#F0F6FC",
                "muted": "#8EA6C2",
                "detail_bg": "#08111F",
                "ok": "#6EE7B7",
                "err": "#FCA5A5",
                "run": "#FCD34D",
            },
            "perm": {
                "bg": "#2D210E",
                "border": "#F59E0B",
                "detail_bg": "#0E1B2E",
                "text": "#FCD34D",
                "body": "#F0F6FC",
            },
            "ui": {
                "surface": "#08111F",
                "panel": "#0E1B2E",
                "elevated": "#15263E",
                "composer_bg": "#0E1B2E",
                "border": "#1E3350",
                "border_ui": "#4E6E96",
                "text": "#F0F6FC",
                "secondary": "#B8CAE0",
                "muted": "#8EA6C2",
                "accent": "#2ED4A7",
                "accent_hover": "#4ADEB6",
                "accent_soft": "#0B2B23",
                "accent_border": "#1B4D3E",
                "on_accent": "#04231C",
                "link": "#38BDF8",
                "focus": "#60A5FA",
                "warm_accent": "#FB923C",
                "send_idle": "#1E3350",
                "danger": "#B83B44",
                "danger_hover": "#9E3139",
                "danger_text": "#FCA5A5",
                "ok": "#6EE7B7",
                "warn": "#FCD34D",
                "ghost_hover": "#15263E",
                "chip_bg": "#0E1B2E",
                "chip_hover": "#15263E",
                "scroll": "#2D4668",
            },
        }
    return {
        "user": {
            "bg": "#E2F0FA",
            "border": "#B8D4EC",
            "header": "#0369A1",
            "text": "#0B172A",
            "code_bg": "#E4EEF7",
            "quote_bg": "#D6E8F6",
            "quote_text": "#283D5B",
        },
        "assistant": {
            "bg": "#FFFFFF",
            "border": "#D2E1EF",
            "header": "#047857",
            "text": "#0B172A",
            "code_bg": "#E4EEF7",
            "quote_bg": "#F0F5FA",
            "quote_text": "#283D5B",
        },
        "system": {
            "bg": "#F0F5FA",
            "border": "#D2E1EF",
            "header": "#4A607A",
            "text": "#283D5B",
            "err_bg": "#FEF2F2",
            "err_border": "#FCA5A5",
            "err_header": "#991B1B",
        },
        "step": {
            "bg": "#FFFFFF",
            "border": "#D2E1EF",
            "title": "#0B172A",
            "muted": "#4A607A",
            "detail_bg": "#F0F5FA",
            "ok": "#065F46",
            "err": "#991B1B",
            "run": "#92400E",
        },
        "perm": {
            "bg": "#FFFBEB",
            "border": "#B45309",
            "detail_bg": "#FFFFFF",
            "text": "#92400E",
            "body": "#0B172A",
        },
        "ui": {
            "surface": "#F0F5FA",
            "panel": "#FFFFFF",
            "elevated": "#E4EEF7",
            "composer_bg": "#FFFFFF",
            "border": "#D2E1EF",
            "border_ui": "#6B84A0",
            "text": "#0B172A",
            "secondary": "#283D5B",
            "muted": "#4A607A",
            "accent": "#047857",
            "accent_hover": "#065F46",
            "accent_soft": "#ECFDF5",
            "accent_border": "#86EFAC",
            "on_accent": "#FFFFFF",
            "link": "#0369A1",
            "focus": "#1D4ED8",
            "warm_accent": "#C2410C",
            "send_idle": "#CBD5E1",
            "danger": "#991B1B",
            "danger_hover": "#7F1D1D",
            "danger_text": "#991B1B",
            "ok": "#065F46",
            "warn": "#92400E",
            "ghost_hover": "#E4EEF7",
            "chip_bg": "#FFFFFF",
            "chip_hover": "#E4EEF7",
            "scroll": "#B8C9DC",
        },
    }


def menu_stylesheet(dark: bool) -> str:
    """Return high-contrast QMenu stylesheet with soft hover tint for light or dark theme."""
    u = card_colors(dark)["ui"]
    return f"""
    QMenu {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 8px;
        padding: 4px;
        font-family: "{FONT_FAMILY}";
    }}
    QMenu::item {{
        background-color: transparent;
        color: {u['text']};
        padding: 6px 18px 6px 10px;
        border-radius: 5px;
        font-size: 11px;
        min-height: 18px;
    }}
    QMenu::item:selected {{
        background-color: {u['ghost_hover']};
        color: {u['text']};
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
    perm = perm_mode_colors(dark)
    menu_qss = menu_stylesheet(dark)
    load_ui_fonts()
    return f"""
    QWidget#AigisDockContainer {{
        background-color: {u['surface']};
        color: {u['text']};
    }}
    QWidget#AigisDockContainer * {{
        font-family: "{FONT_FAMILY}";
    }}
    QFrame#AigisContextPopup * {{
        font-family: "{FONT_FAMILY}";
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
    QPushButton:focus, QToolButton:focus {{
        border: 2px solid {u['focus']};
    }}
    QPushButton:disabled {{
        color: {u['muted']};
    }}
    QPushButton[ghost="true"] {{
        background-color: transparent;
        border: none;
        border-radius: 6px;
        padding: 2px 3px;
        min-width: 18px;
        min-height: 20px;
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
    QPushButton[ghost="true"][compact="true"] {{
        padding: 1px 1px;
        min-width: 18px;
        min-height: 18px;
    }}
    QFrame#AigisWelcomeCard {{
        background-color: transparent;
        border: none;
    }}
    QPushButton[chip="true"] {{
        background-color: {u['chip_bg']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 8px;
        padding: 8px 12px;
        font-size: 11.5px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton[chip="true"]:hover {{
        background-color: {u['chip_hover']};
        border-color: {u['accent']};
        color: {u['text']};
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
        border: 1.5px solid {u['border_ui']};
        border-radius: 12px;
    }}
    QFrame#AigisComposer[focused="true"] {{
        border: 1.5px solid {u['focus']};
    }}
    QFrame#AigisQuoteBanner {{
        background-color: {u['surface']};
        border: 1px solid {u['border']};
        border-left: 3px solid {u['accent']};
        border-radius: 7px;
    }}
    QTextEdit#AigisInput, QPlainTextEdit#AigisInput {{
        background-color: transparent;
        color: {u['text']};
        border: none;
        padding: 2px;
        font-size: 12px;
        selection-background-color: {u['accent']};
        selection-color: {u['on_accent']};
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
        color: {u['on_accent']};
        border: none;
        border-radius: 14px;
        min-width: 28px;
        max-width: 28px;
        min-height: 28px;
        max-height: 28px;
        padding: 0px;
    }}
    QPushButton#AigisSendBtn[hasText="false"] {{
        background-color: {u['send_idle']};
    }}
    QPushButton#AigisSendBtn:hover {{
        background-color: {u['accent_hover']};
    }}
    QPushButton#AigisSendBtn:focus {{
        border: 2px solid {u['focus']};
    }}
    QPushButton#AigisSendBtn:disabled {{
        background-color: {u['border']};
        color: {u['muted']};
    }}
    QPushButton#AigisStopBtn {{
        background-color: {u['danger']};
        color: #FFFFFF;
        border: none;
        border-radius: 14px;
        min-width: 28px;
        max-width: 28px;
        min-height: 28px;
        max-height: 28px;
        padding: 0px;
    }}
    QPushButton#AigisStopBtn:hover {{
        background-color: {u['danger_hover']};
    }}
    QPushButton#AigisStopBtn:focus {{
        border: 2px solid {u['focus']};
    }}
    QPushButton#AigisModelBtn {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 8px;
        padding: 0px;
        font-size: 11px;
        text-align: left;
    }}
    QPushButton#AigisPermBtn {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 8px;
        padding: 3px 8px;
        min-height: 18px;
        font-size: 11px;
        font-weight: 600;
        text-align: left;
    }}
    QPushButton#AigisPermBtn[compact="true"] {{
        padding: 3px 6px;
    }}
    QPushButton#AigisModelBtn:hover, QPushButton#AigisPermBtn:hover {{
        border-color: {u['accent']};
        background-color: {u['ghost_hover']};
    }}
    QPushButton#AigisModelBtn:focus, QPushButton#AigisPermBtn:focus {{
        border: 2px solid {u['focus']};
    }}
    QPushButton#AigisPermBtn[mode="turbo"] {{
        background-color: {perm['turbo']['bg']};
        color: {perm['turbo']['fg']};
        border: 1px solid {perm['turbo']['border']};
    }}
    QToolButton#AigisContextRing {{
        background: transparent;
        border: none;
        border-radius: 12px;
        padding: 0px;
    }}
    QToolButton#AigisContextRing:hover {{
        background-color: {u['ghost_hover']};
    }}
    QToolButton#AigisContextRing:focus {{
        border: 2px solid {u['focus']};
    }}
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
        border: 1px solid {u['border_ui']};
        border-radius: 12px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#AigisJumpBtn:hover {{
        background-color: {u['ghost_hover']};
        color: {u['text']};
        border-color: {u['accent']};
    }}
    QPushButton#AigisJumpBtn[unread="true"] {{
        background-color: {u['panel']};
        color: {u['ok']};
        border: 1px solid {u['accent']};
    }}
    QPushButton#AigisJumpBtn[unread="true"]:hover {{
        background-color: {u['accent_soft']};
        border-color: {u['accent_hover']};
    }}
    QListWidget#AigisMentionPopup {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 8px;
        padding: 4px;
        font-size: 11.5px;
        outline: none;
    }}
    QListWidget#AigisMentionPopup::item {{
        padding: 5px 8px;
        border-radius: 5px;
        border: 1px solid transparent;
        color: {u['text']};
    }}
    QListWidget#AigisMentionPopup::item:selected {{
        background-color: {u['accent_soft']};
        color: {u['text']};
        border: 1px solid {u['accent']};
    }}
    QListWidget#AigisMentionPopup::item:hover {{
        background-color: {u['ghost_hover']};
    }}
    QToolTip {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        padding: 4px 6px;
        font-size: 11px;
    }}
    """


def dialog_palette(dark: bool) -> QPalette:
    """Return an explicit Light/Dark QPalette so native styles never fall back to host colors."""
    u = card_colors(dark)["ui"]
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(u["surface"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(u["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(u["surface"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(u["panel"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(u["panel"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(u["text"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(u["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(u["surface"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(u["text"]))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(u["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    if hasattr(QPalette.ColorRole, "PlaceholderText"):
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(u["muted"]))
    return pal


def toast_stylesheet(dark: bool, kind: str = "info") -> str:
    """Return Light/Dark stylesheet for the floating AI completion notification toast."""
    u = card_colors(dark)["ui"]
    k = (kind or "info").strip().lower()
    if k == "error":
        accent = u["danger"]
    elif k == "permission":
        accent = u["warn"]
    elif k == "success":
        accent = u["ok"]
    else:
        accent = u["accent"]
    return f"""
    QFrame#AigisToast {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-left: 4px solid {accent};
        border-radius: 10px;
    }}
    QFrame#AigisToast * {{
        font-family: "{FONT_FAMILY}";
    }}
    QFrame#AigisToast QLabel#AigisToastTitle {{
        color: {u['text']};
        font-size: 12px;
        font-weight: 700;
        background: transparent;
        border: none;
    }}
    QFrame#AigisToast QLabel#AigisToastBody {{
        color: {u['muted']};
        font-size: 11px;
        background: transparent;
        border: none;
    }}
    QFrame#AigisToast QPushButton#AigisToastClose {{
        background: transparent;
        color: {u['muted']};
        border: none;
        border-radius: 6px;
        min-width: 20px;
        max-width: 20px;
        min-height: 20px;
        max-height: 20px;
        padding: 0px;
        font-size: 12px;
        font-weight: 700;
    }}
    QFrame#AigisToast QPushButton#AigisToastClose:hover {{
        background-color: {u['ghost_hover']};
        color: {u['text']};
    }}
    """


def dialog_stylesheet(dark: bool, root: str = "AigisDialog") -> str:
    """Return consistent Light/Dark stylesheet for AIGIS dialogs and child controls."""
    u = card_colors(dark)["ui"]
    r = f"QDialog#{root}"
    return f"""
    {r}, QMessageBox, QInputDialog {{
        background-color: {u['surface']};
        color: {u['text']};
    }}
    {r} * {{
        font-family: "{FONT_FAMILY}";
    }}
    {r} QTabWidget::pane {{
        background-color: {u['panel']};
        border: 1px solid {u['border']};
        border-radius: 8px;
        padding: 8px;
    }}
    {r} QTabBar::tab {{
        background-color: {u['surface']};
        color: {u['muted']};
        border: 1px solid {u['border']};
        border-bottom: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        padding: 7px 14px;
        min-width: 56px;
        margin-right: 4px;
        font-size: 11.5px;
        font-weight: 600;
    }}
    {r} QTabBar::tab:hover {{
        color: {u['text']};
    }}
    {r} QTabBar::tab:selected {{
        background-color: {u['panel']};
        color: {u['accent']};
        border-top: 2px solid {u['accent']};
    }}
    {r} QTabWidget QStackedWidget > QWidget,
    {r} QScrollArea,
    {r} QScrollArea > QWidget > QWidget {{
        background: transparent;
        border: none;
    }}
    {r} QLabel, {r} QCheckBox, {r} QRadioButton,
    QMessageBox QLabel, QInputDialog QLabel {{
        color: {u['text']};
        background: transparent;
        font-size: 11.5px;
    }}
    {r} QLabel#AigisSettingsSubtitle {{
        color: {u['muted']};
        font-size: 11px;
        margin-bottom: 4px;
    }}
    {r} QRadioButton, {r} QCheckBox {{
        spacing: 7px;
    }}
    {r} QRadioButton::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 7px;
        border: 1.5px solid {u['border']};
        background-color: {u['surface']};
    }}
    {r} QRadioButton::indicator:hover {{
        border-color: {u['accent']};
    }}
    {r} QRadioButton::indicator:checked {{
        border: 1.5px solid {u['accent']};
        background-color: qradialgradient(
            cx: 0.5, cy: 0.5, radius: 0.45, fx: 0.5, fy: 0.5,
            stop: 0 #FFFFFF, stop: 0.46 #FFFFFF,
            stop: 0.52 {u['accent']}, stop: 1 {u['accent']}
        );
    }}
    {r} QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 4px;
        border: 1.5px solid {u['border']};
        background-color: {u['surface']};
    }}
    {r} QCheckBox::indicator:hover {{
        border-color: {u['accent']};
    }}
    {r} QCheckBox::indicator:checked {{
        border: 1.5px solid {u['accent']};
        background-color: {u['accent']};
    }}
    {r} QLineEdit, {r} QPlainTextEdit, {r} QTextBrowser,
    {r} QComboBox, {r} QDoubleSpinBox, {r} QSpinBox,
    QInputDialog QLineEdit {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border_ui']};
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 11.5px;
        selection-background-color: {u['accent']};
        selection-color: {u['on_accent']};
    }}
    {r} QLineEdit:focus, {r} QPlainTextEdit:focus, {r} QComboBox:focus,
    {r} QDoubleSpinBox:focus, {r} QSpinBox:focus {{
        border: 2px solid {u['focus']};
    }}
    {r} QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 20px;
        border: none;
        background: transparent;
    }}
    {r} QComboBox::down-arrow {{
        width: 0px;
        height: 0px;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid {u['muted']};
    }}
    {r} QComboBox QAbstractItemView {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        selection-background-color: {u['accent_soft']};
        selection-color: {u['text']};
        outline: none;
        padding: 2px;
    }}
    {r} QSpinBox::up-button, {r} QSpinBox::down-button,
    {r} QDoubleSpinBox::up-button, {r} QDoubleSpinBox::down-button {{
        background-color: {u['surface']};
        border-left: 1px solid {u['border']};
        width: 16px;
    }}
    {r} QSpinBox::up-arrow, {r} QDoubleSpinBox::up-arrow {{
        width: 0px;
        height: 0px;
        border-left: 3px solid transparent;
        border-right: 3px solid transparent;
        border-bottom: 4px solid {u['muted']};
    }}
    {r} QSpinBox::down-arrow, {r} QDoubleSpinBox::down-arrow {{
        width: 0px;
        height: 0px;
        border-left: 3px solid transparent;
        border-right: 3px solid transparent;
        border-top: 4px solid {u['muted']};
    }}
    {r} QListWidget {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 6px;
        font-size: 11.5px;
    }}
    {r} QPushButton, QMessageBox QPushButton, QInputDialog QPushButton {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 6px;
        padding: 4px 12px;
        font-size: 11.5px;
    }}
    {r} QPushButton:hover, QMessageBox QPushButton:hover, QInputDialog QPushButton:hover {{
        background-color: {u['ghost_hover']};
        border-color: {u['accent']};
    }}
    {r} QPushButton:disabled {{
        color: {u['muted']};
        border-color: {u['border']};
    }}
    {r} QPushButton:focus {{
        border: 2px solid {u['focus']};
    }}
    {r} QDialogButtonBox QPushButton {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 6px;
        min-width: 72px;
        padding: 5px 14px;
    }}
    {r} QDialogButtonBox QPushButton:hover {{
        background-color: {u['ghost_hover']};
        border-color: {u['accent']};
    }}
    {r} QPushButton#AigisHelpBtn {{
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
    {r} QPushButton#AigisHelpBtn:hover {{
        background-color: {u['accent_soft']};
        color: {u['accent']};
        border-color: {u['accent']};
    }}
    {r} QToolButton#AigisHelpTopicBtn {{
        background-color: {u['surface']};
        color: {u['text']};
        border: 1px solid {u['border']};
        border-radius: 7px;
        padding: 7px 10px;
        font-size: 11.5px;
        font-weight: 600;
        text-align: left;
    }}
    {r} QToolButton#AigisHelpTopicBtn:hover {{
        background-color: {u['ghost_hover']};
        border-color: {u['accent']};
    }}
    {r} QToolButton#AigisHelpTopicBtn:checked {{
        background-color: {u['accent_soft']};
        border-color: {u['accent']};
        color: {u['accent']};
    }}
    {r} QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px 0px 2px 0px;
    }}
    {r} QScrollBar::handle:vertical {{
        background: {u['scroll']};
        min-height: 24px;
        border-radius: 3px;
    }}
    {r} QScrollBar::add-line:vertical, {r} QScrollBar::sub-line:vertical,
    {r} QScrollBar::add-page:vertical, {r} QScrollBar::sub-page:vertical {{
        background: transparent;
        height: 0px;
    }}
    {r} QToolTip {{
        background-color: {u['panel']};
        color: {u['text']};
        border: 1px solid {u['border']};
        padding: 4px 6px;
        font-size: 11px;
    }}
    """
