"""Image preview card widget for map and layout previews."""

import os

from qgis.PyQt.QtCore import QUrl, Qt
from qgis.PyQt.QtGui import QDesktopServices, QPixmap
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .theme import card_colors, is_dark


class ImagePreviewCard(QFrame):
    """Displays a scaled local PNG preview image with an Open button."""

    def __init__(self, image_path: str, caption: str = "", parent=None):
        super().__init__(parent)
        self._image_path = image_path
        self._caption = caption or os.path.basename(image_path)

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        self.header_label = QLabel(self.tr("Preview"), self)
        layout.addWidget(self.header_label)

        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumWidth(0)
        self.image_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        pix = QPixmap(image_path) if image_path and os.path.isfile(image_path) else QPixmap()
        if not pix.isNull():
            scaled = pix.scaledToWidth(
                320, Qt.TransformationMode.SmoothTransformation
            )
            self.image_label.setPixmap(scaled)
        else:
            self.image_label.setWordWrap(True)
            self.image_label.setText(
                self.tr("Preview image not found: {0}").format(self._caption)
            )
        layout.addWidget(self.image_label)

        footer = QHBoxLayout()
        footer.setSpacing(6)

        self.caption_label = QLabel(self._caption, self)
        self.caption_label.setWordWrap(True)
        self.caption_label.setMinimumWidth(0)
        self.caption_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        footer.addWidget(self.caption_label, 1)

        self.open_button = QPushButton(self.tr("Open"), self)
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.clicked.connect(self._on_open_clicked)
        footer.addWidget(self.open_button)

        layout.addLayout(footer)
        self.restyle()

    def _on_open_clicked(self) -> None:
        if self._image_path and os.path.exists(self._image_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._image_path))

    def restyle(self) -> None:
        """Apply current light/dark theme colors."""
        palette = card_colors(is_dark(self))
        c = palette["assistant"]
        u = palette["ui"]
        self.setStyleSheet(
            f"ImagePreviewCard {{ background-color: {c['bg']}; "
            f"border: 1px solid {c['border']}; border-radius: 10px; }}"
        )
        self.header_label.setStyleSheet(
            f"font-weight: 700; font-size: 11px; color: {c['header']}; border: none;"
        )
        self.image_label.setStyleSheet(
            f"border: 1px solid {c['border']}; border-radius: 6px; padding: 2px;"
        )
        self.caption_label.setStyleSheet(
            f"font-size: 11px; color: {u['muted']}; border: none;"
        )
        self.open_button.setStyleSheet(
            f"QPushButton {{ background-color: {u['accent']}; color: {u['on_accent']}; "
            f"border: 1px solid {u['accent']}; border-radius: 8px; padding: 3px 10px; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {u['accent_hover']}; border-color: {u['accent_hover']}; }}"
            f"QPushButton:focus {{ border: 2px solid {u['focus']}; }}"
        )
