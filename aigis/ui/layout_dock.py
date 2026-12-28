"""Print Layout Designer dock host and active layout/Atlas context helper."""

import os
from typing import Callable, Optional

from qgis.PyQt.QtCore import QSize, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget
from qgis.gui import QgsDockWidget

from .theme import FONT_FAMILY, card_colors, is_dark

_SUPPORTED_DROP_EXTS = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".shp", ".gpkg", ".geojson", ".json", ".tif", ".tiff", ".csv", ".kml"}
)


def describe_layout_context(designer) -> str:
    """Return a concise summary of the Print Layout and Atlas active in *designer*."""
    if designer is None:
        return ""
    layout_name = ""
    layout_obj = None
    try:
        master = designer.masterLayout()
        if master is not None and hasattr(master, "name"):
            layout_name = str(master.name() or "").strip()
    except Exception:
        pass

    try:
        layout_obj = designer.layout()
        if not layout_name and layout_obj is not None and hasattr(layout_obj, "name"):
            layout_name = str(layout_obj.name() or "").strip()
    except Exception:
        layout_obj = None

    if not layout_name:
        try:
            win = designer.window()
            if win is not None and hasattr(win, "windowTitle"):
                layout_name = str(win.windowTitle() or "").strip()
        except Exception:
            pass

    if not layout_name:
        return ""

    atlas_text = "Atlas disabled"
    try:
        atlas = layout_obj.atlas() if layout_obj is not None and hasattr(layout_obj, "atlas") else None
        atlas_enabled = bool(atlas is not None and atlas.enabled())
        if not atlas_enabled:
            try:
                atlas_enabled = bool(designer.atlasPreviewEnabled())
            except Exception:
                pass
        if atlas_enabled:
            details: list[str] = []
            if atlas is not None:
                try:
                    cov = atlas.coverageLayer()
                    if cov is not None and hasattr(cov, "name") and cov.name():
                        details.append(f"coverage layer '{cov.name()}'")
                except Exception:
                    pass
                try:
                    total = int(atlas.count())
                    cur = int(atlas.currentFeatureNumber())
                    if total > 0:
                        details.append(f"feature {cur + 1} of {total}")
                except Exception:
                    pass
            atlas_text = (
                f"Atlas enabled ({', '.join(details)})"
                if details
                else "Atlas enabled"
            )
    except Exception:
        pass

    return f"Active Print Layout: '{layout_name}' ({atlas_text})"


class AigisLayoutDock(QgsDockWidget):
    """Dock host inside a Print Layout Designer that borrows the shared AIGIS chat container."""

    bringHereRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisLayoutDock")
        self.setWindowTitle(self.tr("AIGIS"))
        self.setAcceptDrops(True)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self._drop_handler: Optional[Callable[[str], bool]] = None

        self._placeholder = QWidget(self)
        self._placeholder.setObjectName("AigisLayoutPlaceholder")
        lay = QVBoxLayout(self._placeholder)
        lay.setContentsMargins(16, 24, 16, 24)
        lay.setSpacing(10)
        lay.addStretch(1)

        self._msg_label = QLabel(
            self.tr("AIGIS chat is currently active in another window."),
            self._placeholder,
        )
        self._msg_label.setWordWrap(True)
        self._msg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._msg_label)

        self._bring_btn = QPushButton(
            self.tr("Bring AIGIS chat here"), self._placeholder
        )
        self._bring_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._bring_btn.clicked.connect(self.bringHereRequested.emit)
        lay.addWidget(self._bring_btn, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addStretch(1)

        self.setWidget(self._placeholder)
        self.apply_theme()

    def set_drop_handler(self, handler: Optional[Callable[[str], bool]]) -> None:
        self._drop_handler = handler

    def show_placeholder(self) -> None:
        """Restore the placeholder widget when chat moves back to another window."""
        self.setWidget(self._placeholder)
        self._placeholder.show()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(self.tr("AIGIS"))
        self._msg_label.setText(
            self.tr("AIGIS chat is currently active in another window.")
        )
        self._bring_btn.setText(self.tr("Bring AIGIS chat here"))

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 120)

    def apply_theme(self) -> None:
        u = card_colors(is_dark(self))["ui"]
        self._placeholder.setStyleSheet(
            f"QWidget#AigisLayoutPlaceholder {{ font-family: '{FONT_FAMILY}'; background-color: {u['surface']}; color: {u['text']}; }}"
            f"QLabel {{ color: {u['muted']}; font-size: 11.5px; border: none; background: transparent; }}"
            f"QPushButton {{ background-color: {u['accent']}; color: {u['on_accent']}; border: none; "
            f"border-radius: 8px; padding: 6px 14px; font-size: 11.5px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {u['accent_hover']}; }}"
            f"QPushButton:focus {{ border: 2px solid {u['focus']}; }}"
        )

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    ext = os.path.splitext(url.toLocalFile())[1].lower()
                    if ext in _SUPPORTED_DROP_EXTS:
                        event.acceptProposedAction()
                        return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls() and self._drop_handler is not None:
            handled = False
            for url in mime.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    ext = os.path.splitext(path)[1].lower()
                    if ext in _SUPPORTED_DROP_EXTS and self._drop_handler(path):
                        handled = True
            if handled:
                event.acceptProposedAction()
                return
        super().dropEvent(event)
