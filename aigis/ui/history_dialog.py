"""SQLite conversation history viewer dialog with separated cards and multi-delete."""

from typing import Optional

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..storage.history import HistoryStore
from .icons import svg_icon
from .message_card import MessageCard
from .step_card import StepCard
from .theme import card_colors, dialog_stylesheet, is_dark


def _format_session_row(sess: dict) -> str:
    title = (sess.get("title") or "Chat").strip().replace("\n", " ")
    if len(title) > 46:
        title = title[:45] + "…"
    backend = (sess.get("backend") or "acp").strip().upper()
    created = str(sess.get("created_at") or "")[:16].replace("T", " ")
    meta = f"{backend} · {created}" if created else backend
    return f"{title}\n{meta}"


class HistoryDialog(QDialog):
    """Browse, search, reopen, and multi-delete past AIGIS chat sessions."""

    def __init__(self, store: HistoryStore, parent=None):
        super().__init__(parent)
        self.setObjectName("AigisHistoryDialog")
        self.setWindowTitle(self.tr("AIGIS Chat History"))
        self.resize(780, 520)
        self._store = store
        self._all_sessions: list[dict] = []
        self.selected_session_id: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(6)

        # Left pane: search + count/select-all + separated card list
        left_pane = QWidget(splitter)
        left_pane.setMinimumWidth(230)
        left_lay = QVBoxLayout(left_pane)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(6)

        self.search_edit = QLineEdit(left_pane)
        self.search_edit.setObjectName("AigisHistorySearch")
        self.search_edit.setPlaceholderText(self.tr("Search chat history…"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._filter_sessions)
        left_lay.addWidget(self.search_edit)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(2, 0, 2, 0)
        self.count_label = QLabel("", left_pane)
        meta_row.addWidget(self.count_label, 1)
        self.select_all_btn = QPushButton(self.tr("Select All"), left_pane)
        self.select_all_btn.setObjectName("AigisSelectAllBtn")
        self.select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select_all_btn.clicked.connect(self._on_select_all_clicked)
        meta_row.addWidget(self.select_all_btn)
        left_lay.addLayout(meta_row)

        self.session_list = QListWidget(left_pane)
        self.session_list.setObjectName("AigisHistoryList")
        self.session_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.session_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.session_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.session_list.setWordWrap(False)
        self.session_list.setSpacing(5)
        self.session_list.currentItemChanged.connect(self._on_session_selected)
        self.session_list.itemSelectionChanged.connect(self._on_selection_changed)
        self.session_list.itemDoubleClicked.connect(self._on_open_clicked)
        left_lay.addWidget(self.session_list, 1)

        # Right pane: real widget preview inside QScrollArea
        self.preview = QScrollArea(splitter)
        self.preview.setMinimumWidth(340)
        self.preview.setObjectName("AigisHistoryPreview")
        self.preview.setWidgetResizable(True)
        self.preview.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.preview_container = QWidget(self.preview)
        self.preview_container.setObjectName("AigisHistoryPreviewBody")
        self.preview_layout = QVBoxLayout(self.preview_container)
        self.preview_layout.setContentsMargins(10, 10, 10, 10)
        self.preview_layout.setSpacing(6)
        self.preview_layout.addStretch(1)
        self.preview.setWidget(self.preview_container)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([270, 480])
        root.addWidget(splitter, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.delete_btn = QPushButton(self.tr("Delete Session"), self)
        self.delete_btn.setObjectName("AigisHistoryDeleteBtn")
        self.delete_btn.setIconSize(QSize(14, 14))
        self.delete_btn.setToolTip(
            self.tr("Delete selected session(s). Hold Ctrl or Shift to select multiple.")
        )
        self.delete_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self.delete_btn)
        btn_row.addStretch(1)

        close_btn = QPushButton(self.tr("Close"), self)
        close_btn.clicked.connect(self.reject)
        btn_row.addWidget(close_btn)

        self.open_btn = QPushButton(self.tr("Open Chat"), self)
        self.open_btn.setObjectName("AigisHistoryOpenBtn")
        self.open_btn.clicked.connect(self._on_open_clicked)
        btn_row.addWidget(self.open_btn)
        root.addLayout(btn_row)

        self._apply_styles()
        self._reload_sessions()

    def _apply_styles(self) -> None:
        dark = is_dark(self)
        pal = card_colors(dark)
        u = pal["ui"]
        self.delete_btn.setIcon(svg_icon("trash", u["danger_text"], 14))
        self.count_label.setStyleSheet(f"color: {u['muted']}; font-size: 11px;")
        self.setStyleSheet(
            dialog_stylesheet(dark, "AigisHistoryDialog")
            + f"""
            QLineEdit#AigisHistorySearch {{ background-color: {u['panel']}; color: {u['text']};
                border: 1px solid {u['border_ui']}; border-radius: 8px; padding: 6px 10px; font-size: 11.5px; }}
            QLineEdit#AigisHistorySearch:focus {{ border: 2px solid {u['focus']}; }}
            QPushButton#AigisSelectAllBtn {{ background: transparent; border: none;
                color: {u['accent']}; font-size: 11px; font-weight: 600; padding: 2px 4px; }}
            QPushButton#AigisSelectAllBtn:hover {{ text-decoration: underline; }}
            QListWidget#AigisHistoryList {{ background-color: transparent; border: none; outline: none; }}
            QListWidget#AigisHistoryList::item {{ background-color: {u['panel']}; color: {u['text']};
                border: 1px solid {u['border']}; border-radius: 8px; padding: 8px 10px; font-size: 11.5px; }}
            QListWidget#AigisHistoryList::item:hover {{ background-color: {u['ghost_hover']};
                border-color: {u['accent_border']}; }}
            QListWidget#AigisHistoryList::item:selected {{ background-color: {u['accent']};
                color: {u['on_accent']}; border-color: {u['accent']}; }}
            QScrollArea#AigisHistoryPreview, QWidget#AigisHistoryPreviewBody {{
                background-color: {u['panel']}; border: 1px solid {u['border']}; border-radius: 10px; }}
            QWidget#AigisHistoryPreviewBody {{ border: none; }}
            QPushButton#AigisHistoryDeleteBtn {{ background-color: transparent; color: {u['danger_text']};
                border: 1px solid {u['danger']}; border-radius: 8px; padding: 5px 12px; font-weight: 600; }}
            QPushButton#AigisHistoryDeleteBtn:hover {{ background-color: {u['danger_hover']}; color: #FFFFFF; }}
            QPushButton#AigisHistoryDeleteBtn:disabled {{ color: {u['muted']}; border-color: {u['border']}; }}
            QPushButton#AigisHistoryOpenBtn {{ background-color: {u['accent']}; color: {u['on_accent']};
                border: none; border-radius: 8px; padding: 6px 16px; font-weight: 600; }}
            QPushButton#AigisHistoryOpenBtn:hover {{ background-color: {u['accent_hover']}; }}
            QPushButton#AigisHistoryOpenBtn:disabled {{ background-color: {u['border']}; color: {u['muted']}; }}
            """
        )

    def _reload_sessions(self) -> None:
        self._all_sessions = self._store.list_sessions()
        self._filter_sessions(self.search_edit.text())

    def _filter_sessions(self, query: str) -> None:
        q = (query or "").strip().lower()
        self.session_list.clear()
        self._clear_preview()
        filtered = [
            s
            for s in self._all_sessions
            if not q or q in (s.get("title") or "").lower() or q in (s.get("backend") or "").lower()
        ]
        for sess in filtered:
            item = QListWidgetItem(_format_session_row(sess), self.session_list)
            item.setData(Qt.ItemDataRole.UserRole, sess["id"])
            item.setToolTip(sess.get("title") or "")
        total = len(filtered)
        self.count_label.setText(self.tr("{0} session(s)").format(total))
        self.select_all_btn.setEnabled(total > 0)
        if total > 0:
            self.session_list.setCurrentRow(0)
        self._on_selection_changed()

    def _on_select_all_clicked(self) -> None:
        if self.session_list.count() == 0:
            return
        if len(self.session_list.selectedItems()) == self.session_list.count():
            self.session_list.clearSelection()
        else:
            self.session_list.selectAll()

    def _on_selection_changed(self) -> None:
        selected = self.session_list.selectedItems()
        count = len(selected)
        self.delete_btn.setEnabled(count > 0)
        self.open_btn.setEnabled(self.session_list.currentItem() is not None)
        if count > 1:
            self.delete_btn.setText(self.tr("Delete Sessions ({0})").format(count))
        else:
            self.delete_btn.setText(self.tr("Delete Session"))

    def _clear_preview(self) -> None:
        while self.preview_layout.count() > 1:
            item = self.preview_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _on_session_selected(self, current: QListWidgetItem, _prev) -> None:
        self._clear_preview()
        if current is None:
            return
        sid = current.data(Qt.ItemDataRole.UserRole)
        msgs = self._store.get_messages(sid)
        for m in msgs:
            role = (m["role"] or "assistant").lower()
            content = m["content"] or ""
            if role == "tool":
                card = StepCard(content, parent=self.preview_container)
                card.set_finished(True)
            else:
                card = MessageCard(
                    role,
                    content,
                    parent=self.preview_container,
                    show_actions=False,
                    mentions=m.get("mentions"),
                )
            insert_idx = max(0, self.preview_layout.count() - 1)
            self.preview_layout.insertWidget(insert_idx, card)

    def _on_open_clicked(self, _item=None) -> None:
        item = self.session_list.currentItem()
        if item is None:
            return
        self.selected_session_id = str(item.data(Qt.ItemDataRole.UserRole))
        self.accept()

    def _on_delete(self) -> None:
        items = self.session_list.selectedItems()
        if not items:
            cur = self.session_list.currentItem()
            if cur is not None:
                items = [cur]
        if not items:
            return
        if len(items) > 1 and self.isVisible():
            res = QMessageBox.question(
                self,
                self.tr("Delete Sessions"),
                self.tr("Delete {0} selected chat sessions?").format(len(items)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        for item in items:
            sid = item.data(Qt.ItemDataRole.UserRole)
            if sid:
                self._store.delete_session(sid)
        self._reload_sessions()
