"""Compact inline permission approval card widget."""

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from ..bridge.acp_client import select_permission_option
from .theme import card_colors, is_dark


class PermissionCard(QFrame):
    """Compact Approve/Reject card that shrinks to a 1-line pill once decided."""

    decided = pyqtSignal(object, object)

    def __init__(
        self,
        rpc_id,
        title: str,
        options: list[dict],
        detail: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self._rpc_id = rpc_id
        self._options = options
        self._raw_display_title = title
        self._decided_status = ""

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(5)

        display_title = title
        effective_detail = detail
        if len(title) > 120 and not detail:
            display_title = title[:119] + "…"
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

        self.reject_button = QPushButton(self.tr("Reject"), self)
        self.reject_button.setObjectName("AigisRejectBtn")
        self.approve_button = QPushButton(self.tr("Approve"), self)
        self.approve_button.setObjectName("AigisApproveBtn")

        self.approve_button.clicked.connect(self._on_approve)
        self.reject_button.clicked.connect(self._on_reject)

        btn_row.addWidget(self.reject_button)
        btn_row.addWidget(self.approve_button)
        layout.addWidget(self._btn_row_widget)

        self.restyle()

    def restyle(self) -> None:
        """Apply current light/dark theme colors."""
        palette = card_colors(is_dark(self))
        c = palette["perm"]
        u = palette["ui"]
        self.setStyleSheet(
            f"PermissionCard {{ background-color: {c['bg']}; border: 1px solid {c['border']}; "
            "border-radius: 8px; }"
        )
        self.prompt_label.setStyleSheet(
            f"font-weight: 600; font-size: 11px; color: {c['text']}; border: none;"
        )
        if self.detail_view is not None:
            self.detail_view.setStyleSheet(
                "font-family: Consolas, monospace; font-size: 10.5px; "
                f"background-color: {c['detail_bg']}; color: {c['body']}; "
                f"border: 1px solid {c['border']}; border-radius: 5px;"
            )
        self.approve_button.setStyleSheet(
            f"QPushButton {{ background-color: {u['accent']}; color: #FFFFFF; "
            f"border: none; border-radius: 7px; padding: 3px 10px; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {u['accent_hover']}; }}"
            f"QPushButton:disabled {{ background-color: {u['border']}; color: {u['muted']}; }}"
        )
        self.reject_button.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {c['body']}; "
            f"border: 1px solid {c['border']}; border-radius: 7px; padding: 3px 10px; font-size: 11px; }}"
            f"QPushButton:hover {{ background-color: {u['ghost_hover']}; }}"
            f"QPushButton:disabled {{ color: {u['muted']}; }}"
        )

    def retranslate_ui(self) -> None:
        """Refresh translated label and button texts on language change."""
        base = self.tr("Permission requested: {0}").format(self._raw_display_title)
        if self._decided_status:
            self.prompt_label.setText(f"{base} — {self.tr(self._decided_status)}")
        else:
            self.prompt_label.setText(base)
        self.reject_button.setText(self.tr("Reject"))
        self.approve_button.setText(self.tr("Approve"))

    def _on_approve(self) -> None:
        self._decided_status = "Approved"
        self._lock(self.tr("Approved"))
        opt_id = select_permission_option(self._options, allow=True)
        self.decided.emit(self._rpc_id, opt_id)

    def _on_reject(self) -> None:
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
        self.prompt_label.setText(f"{self.prompt_label.text()} — {status_text}")
