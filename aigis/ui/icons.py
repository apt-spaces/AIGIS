"""HiDPI SVG & brand icon helpers backed by AIGIS VectorCraft assets."""

import os

from qgis.PyQt.QtCore import QByteArray, Qt
from qgis.PyQt.QtGui import QIcon, QPainter, QPixmap
from qgis.PyQt.QtSvg import QSvgRenderer

_ICONS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "icons")
)
_UI_ICONS_DIR = os.path.join(_ICONS_DIR, "ui")
_SVG_CACHE: dict[str, str] = {}


def _load_ui_svg(name: str) -> str:
    if name in _SVG_CACHE:
        return _SVG_CACHE[name]
    path = os.path.join(_UI_ICONS_DIR, f"{name}.svg")
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    _SVG_CACHE[name] = raw
    return raw


def svg_pixmap(name: str, color: str, size: int = 16) -> QPixmap:
    """Render a named VectorCraft UI SVG asset to a crisp 2x HiDPI QPixmap."""
    raw = _load_ui_svg(name)
    if not raw:
        return QPixmap()
    tinted = raw.replace("#12192c", color).replace("#12192C", color)
    renderer = QSvgRenderer(QByteArray(tinted.encode("utf-8")))
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    renderer.render(painter)
    painter.end()
    pix.setDevicePixelRatio(2.0)
    return pix


def svg_icon(name: str, color: str, size: int = 16) -> QIcon:
    """Return a crisp 2x HiDPI QIcon for the given UI asset name and color."""
    pix = svg_pixmap(name, color, size=size)
    if pix.isNull():
        return QIcon()
    return QIcon(pix)


def brand_icon() -> QIcon:
    """Return the multi-size official AIGIS brand QIcon for QGIS toolbar/menu."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        p = os.path.join(_ICONS_DIR, f"aigis-{sz}.png")
        if os.path.isfile(p):
            icon.addFile(p)
    svg_path = os.path.join(_ICONS_DIR, "aigis.svg")
    if os.path.isfile(svg_path):
        icon.addFile(svg_path)
    return icon


def brand_pixmap(size: int = 24) -> QPixmap:
    """Return a crisp 2x HiDPI QPixmap of the official AIGIS logo."""
    target = size * 2
    hi_png = os.path.join(_ICONS_DIR, "aigis-128.png")
    if os.path.isfile(hi_png):
        src = QPixmap(hi_png)
        if not src.isNull():
            scaled = src.scaled(
                target,
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(2.0)
            return scaled
    svg_path = os.path.join(_ICONS_DIR, "aigis.svg")
    if os.path.isfile(svg_path):
        renderer = QSvgRenderer(svg_path)
        pix = QPixmap(target, target)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        renderer.render(painter)
        painter.end()
        pix.setDevicePixelRatio(2.0)
        return pix
    return QPixmap()


def brand_emblem_pixmap(size: int = 56) -> QPixmap:
    """Return a transparent-background 2x HiDPI emblem QPixmap rendered directly from aigis.svg."""
    target = max(16, int(size)) * 2
    svg_path = os.path.join(_ICONS_DIR, "aigis.svg")
    if os.path.isfile(svg_path):
        renderer = QSvgRenderer(svg_path)
        if renderer.isValid():
            pix = QPixmap(target, target)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            renderer.render(painter)
            painter.end()
            pix.setDevicePixelRatio(2.0)
            return pix
    return brand_pixmap(size=size)
