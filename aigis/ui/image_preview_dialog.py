"""Clickable labels and full-size Light/Dark image preview dialog."""

import os

from qgis.PyQt.QtCore import QUrl, Qt, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QGuiApplication, QPixmap
from qgis.PyQt.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from .theme import dialog_stylesheet, is_dark


class ClickableLabel(QLabel):
    """QLabel that emits clicked() on left mouse button release."""

    clicked = pyqtSignal()

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        if (
            event is not None
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.pos())
        ):
            self.clicked.emit()
            return
        super().mouseReleaseEvent(event)


class ImagePreviewDialog(QDialog):
    """Modal preview dialog showing an attached or generated image at large scale."""

    def __init__(self, image_path: str, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisImagePreviewDialog")
        self._image_path = image_path
        title = os.path.basename(image_path) if image_path else ""
        self.setWindowTitle(title or self.tr("Image Preview"))

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.image_label = QLabel(self.scroll_area)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        pix = QPixmap(image_path) if image_path else QPixmap()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            max_w = max(480, int(avail.width() * 0.85))
            max_h = max(360, int(avail.height() * 0.85))
        else:
            max_w, max_h = 1020, 720

        if not pix.isNull():
            if pix.width() > max_w - 60 or pix.height() > max_h - 100:
                scaled = pix.scaled(
                    max_w - 60,
                    max_h - 100,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            else:
                scaled = pix
            self.image_label.setPixmap(scaled)
            self.resize(
                min(max_w, max(420, scaled.width() + 48)),
                min(max_h, max(320, scaled.height() + 92)),
            )
        else:
            self.image_label.setText(self.tr("Could not load image."))
            self.resize(420, 260)

        self.scroll_area.setWidget(self.image_label)
        root.addWidget(self.scroll_area, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self.open_external_btn = QPushButton(
            self.tr("Open in system viewer"), self
        )
        self.open_external_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_external_btn.setEnabled(bool(image_path and os.path.isfile(image_path)))
        self.open_external_btn.clicked.connect(self._open_external)
        btn_row.addWidget(self.open_external_btn)

        self.close_btn = QPushButton(self.tr("Close"), self)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.close_btn)
        root.addLayout(btn_row)

        self.apply_theme()

    def _open_external(self) -> None:
        if self._image_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._image_path))

    def apply_theme(self) -> None:
        """Apply Light or Dark dialog styling."""
        self.setStyleSheet(dialog_stylesheet(is_dark(self), "AigisImagePreviewDialog"))
