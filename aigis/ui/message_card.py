"""Modern markdown message card widget with blockquote styling, attachments, and error badges."""

import os
import re
from typing import Optional

from qgis.PyQt.QtCore import QSize, QTimer, QUrl, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QDesktopServices, QFont, QPixmap, QTextCharFormat, QTextCursor
from qgis.PyQt.QtWidgets import (
    QAction,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
)

from .composer_widgets import (
    MENTION_OBJECT_TYPE,
    OBJECT_REPLACEMENT_CHAR,
    MentionTextObject,
    format_mention_token,
    make_mention_char_format,
)
from .icons import brand_pixmap, svg_icon
from .image_preview_dialog import ClickableLabel, ImagePreviewDialog
from .theme import FONT_FAMILY, card_colors, is_dark, menu_stylesheet, ui_font


def split_leading_quote(text: str) -> tuple[str, str]:
    """Split contiguous leading `> ...` quote lines from the main markdown body."""
    if not text:
        return "", ""
    lines = text.splitlines()
    quote_lines: list[str] = []
    idx = 0
    while idx < len(lines):
        stripped = lines[idx].lstrip()
        if stripped.startswith(">"):
            inner = stripped[1:]
            if inner.startswith(" "):
                inner = inner[1:]
            quote_lines.append(inner)
            idx += 1
        elif quote_lines and not stripped:
            idx += 1
            break
        else:
            break

    if not quote_lines:
        return "", text
    remainder = "\n".join(lines[idx:]).lstrip("\n")
    return "\n".join(quote_lines).strip(), remainder


_INLINE_MENTION_RE = re.compile(
    r'@"([^"\n]+)"'
    r'|(?<![A-Za-z0-9._%+\-])@([A-Za-z0-9_.\-]+)'
    r'|(?<!\S)/"([^"\n]+)"'
    r'|(?<!\S)/([A-Za-z][A-Za-z0-9_.\-]*)(?=\s|$|[,.;:!?])'
)


def extract_inline_mentions_from_text(text: str) -> list[dict]:
    """Parse @"Layer", @layer, /"skill", and /skill tokens when explicit mentions are absent."""
    if not text or ("@" not in text and "/" not in text):
        return []
    found: list[dict] = []
    for match in _INLINE_MENTION_RE.finditer(text):
        q_layer, p_layer, q_skill, p_skill = match.groups()
        if q_layer or p_layer:
            name = (q_layer or p_layer).strip()
            if name:
                found.append(
                    {
                        "trigger": "@",
                        "entity_type": "layer",
                        "id": name,
                        "name": name,
                    }
                )
        elif q_skill or p_skill:
            name = (q_skill or p_skill).strip()
            if name:
                found.append(
                    {
                        "trigger": "/",
                        "entity_type": "skill",
                        "id": f"skill:{name}",
                        "name": name,
                    }
                )
    return found


class MessageCard(QFrame):
    """Displays a single user, assistant, or system message with markdown, quotes, and actions."""

    copyRequested = pyqtSignal(str)
    quoteRequested = pyqtSignal(str)
    editRequested = pyqtSignal(str)
    retryRequested = pyqtSignal(str)
    undoHereRequested = pyqtSignal(object)

    def __init__(
        self,
        role: str,
        initial_text: str = "",
        parent=None,
        show_actions: bool = True,
        attachments: Optional[list[dict]] = None,
        is_error: bool = False,
        mentions: Optional[list[dict]] = None,
    ):
        super().__init__(parent)
        self.role = role
        self._text = initial_text
        self._show_actions = show_actions
        self._attachments = list(attachments or [])
        self._mentions = [dict(m) for m in (mentions or ()) if isinstance(m, dict)]
        self._is_error = bool(is_error)
        self._copy_btn: Optional[QPushButton] = None

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)

        role_titles = {
            "user": self.tr("You"),
            "assistant": self.tr("AIGIS"),
            "system": self.tr("Error") if self._is_error else self.tr("System"),
        }

        layout = QVBoxLayout(self)
        if role == "user":
            layout.setContentsMargins(12, 8, 12, 5)
            layout.setSpacing(4)
        elif role == "system":
            layout.setContentsMargins(10, 7, 10, 7)
            layout.setSpacing(4)
        else:
            layout.setContentsMargins(12, 10, 12, 6)
            layout.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self.error_badge = QLabel("!", self)
        self.error_badge.setFixedSize(16, 16)
        self.error_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_badge.setVisible(self._is_error)
        header_row.addWidget(self.error_badge)

        self.header_icon = QLabel(self)
        self.header_icon.setFixedSize(14, 14)
        self.header_icon.setStyleSheet("background: transparent; border: none;")
        self.header_icon.setVisible(role == "assistant")
        header_row.addWidget(self.header_icon)

        self.header_label = QLabel(role_titles.get(role, role), self)
        header_row.addWidget(self.header_label, 1)
        if role == "user":
            self.header_label.setVisible(False)
        else:
            layout.addLayout(header_row)

        # Distinct quote block for leading `> ...` quoted replies
        self.quote_box = QFrame(self)
        self.quote_box.setObjectName("AigisCardQuoteBox")
        qb_lay = QVBoxLayout(self.quote_box)
        qb_lay.setContentsMargins(9, 5, 8, 5)
        qb_lay.setSpacing(2)
        self.quote_label = QLabel("", self.quote_box)
        self.quote_label.setWordWrap(True)
        self.quote_label.setMinimumWidth(0)
        self.quote_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        qb_lay.addWidget(self.quote_label)
        self.quote_box.setVisible(False)
        layout.addWidget(self.quote_box)

        # Inline staged attachments preview (thumbnails / file badges) inside user card
        self.attachments_row = QHBoxLayout()
        self.attachments_row.setContentsMargins(0, 0, 0, 2)
        self.attachments_row.setSpacing(6)
        self._attachment_labels: list[QLabel] = []
        if self._attachments:
            for att in self._attachments:
                kind = att.get("kind", "geo")
                path = str(att.get("path") or "")
                name = str(att.get("name") or os.path.basename(path))
                if kind == "image" and path and os.path.isfile(path):
                    pix = QPixmap(path)
                    if not pix.isNull():
                        thumb = ClickableLabel("", self)
                        scaled = pix.scaled(
                            160,
                            100,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                        thumb.setPixmap(scaled)
                        thumb.setToolTip(
                            f"{name} ({self.tr('Click to preview')})"
                        )
                        thumb.setObjectName("AigisCardImgThumb")
                        thumb.clicked.connect(
                            lambda p=path: self._open_image_preview(p)
                        )
                        self.attachments_row.addWidget(thumb)
                        self._attachment_labels.append(thumb)
                        continue
                badge = QLabel(name, self)
                badge.setObjectName("AigisCardFileBadge")
                badge.setToolTip(path or name)
                self.attachments_row.addWidget(badge)
                self._attachment_labels.append(badge)
            self.attachments_row.addStretch(1)
            layout.addLayout(self.attachments_row)

        self.browser = QTextBrowser(self)
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(True)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        body_font = ui_font(12, bold=False)
        self.browser.setFont(body_font)
        self.browser.document().setDefaultFont(body_font)
        self.browser.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.browser.setMinimumWidth(0)
        self.browser.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.browser.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._mention_handler = MentionTextObject(self.browser, layout_parent=QApplication.instance())
        doc_layout = self.browser.document().documentLayout()
        if doc_layout is not None:
            doc_layout.registerHandler(MENTION_OBJECT_TYPE, self._mention_handler)
        self.browser.document().documentLayout().documentSizeChanged.connect(
            self._sync_height
        )
        self.browser.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.browser.customContextMenuRequested.connect(self._on_browser_context_menu)
        layout.addWidget(self.browser)

        self._action_buttons: list[tuple[str, QPushButton]] = []
        if self._show_actions and role in ("user", "assistant"):
            act_row = QHBoxLayout()
            act_row.setContentsMargins(0, 2, 0, 0)
            act_row.setSpacing(2)
            act_row.addStretch(1)

            self._quote_btn = self._add_action_btn(
                act_row,
                "quote",
                self.tr("Quote response"),
                self._on_quote_clicked,
            )
            self._copy_btn = self._add_action_btn(
                act_row,
                "copy",
                self.tr("Copy message text"),
                self._on_copy_clicked,
            )
            if role == "user":
                self._add_action_btn(
                    act_row,
                    "edit",
                    self.tr("Edit and resend this prompt"),
                    lambda: self.editRequested.emit(self._text),
                )
                self._add_action_btn(
                    act_row,
                    "retry",
                    self.tr("Send this prompt again"),
                    lambda: self.retryRequested.emit(self._text),
                )
                self._add_action_btn(
                    act_row,
                    "undo",
                    self.tr("Undo latest QGIS task"),
                    lambda: self.undoHereRequested.emit(self),
                )
            layout.addLayout(act_row)
        else:
            self._quote_btn = None

        self.restyle()

        if initial_text:
            self.set_markdown(initial_text)
        else:
            self._sync_height()

    def _add_action_btn(
        self, row: QHBoxLayout, icon_kind: str, tooltip: str, cb
    ) -> QPushButton:
        btn = QPushButton(self)
        btn.setFixedSize(24, 24)
        btn.setIconSize(QSize(14, 14))
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(cb)
        self._action_buttons.append((icon_kind, btn))
        row.addWidget(btn)
        return btn

    def _open_image_preview(self, image_path: str) -> None:
        dlg = ImagePreviewDialog(image_path, parent=self)
        dlg.exec()

    def _on_quote_clicked(self) -> None:
        selected = (
            self.browser.textCursor().selectedText().replace("\u2029", "\n").strip()
        )
        self.quoteRequested.emit(selected or self._text)

    def _on_copy_clicked(self) -> None:
        self.copyRequested.emit(self._text)
        if self._copy_btn is not None:
            u = card_colors(is_dark(self))["ui"]
            self._copy_btn.setIcon(svg_icon("check", u["ok"], 14))
            QTimer.singleShot(1000, self._restore_copy_icon)

    def _restore_copy_icon(self) -> None:
        if self._copy_btn is not None:
            u = card_colors(is_dark(self))["ui"]
            self._copy_btn.setIcon(svg_icon("copy", u["muted"], 14))

    def build_context_menu(self, pos) -> QMenu:
        """Build the themed right-click context menu with Quote selection / Quote response and Copy."""
        dark = is_dark(self)
        u = card_colors(dark)["ui"]
        menu = QMenu(self)
        menu.setObjectName("AigisMessageContextMenu")
        menu.setStyleSheet(menu_stylesheet(dark))

        selected = (
            self.browser.textCursor().selectedText().replace("\u2029", "\n").strip()
        )
        if selected:
            quote_act = QAction(
                svg_icon("quote", u["text"], 14), self.tr("Quote selection"), menu
            )
            quote_act.triggered.connect(
                lambda _=False, txt=selected: self.quoteRequested.emit(txt)
            )
            menu.addAction(quote_act)

            copy_act = QAction(
                svg_icon("copy", u["text"], 14), self.tr("Copy"), menu
            )
            copy_act.triggered.connect(
                lambda _=False, txt=selected: self._copy_plain_text(txt)
            )
            menu.addAction(copy_act)
        else:
            quote_act = QAction(
                svg_icon("quote", u["text"], 14), self.tr("Quote response"), menu
            )
            quote_act.triggered.connect(
                lambda _=False: self.quoteRequested.emit(self._text)
            )
            menu.addAction(quote_act)

            copy_act = QAction(
                svg_icon("copy", u["text"], 14), self.tr("Copy"), menu
            )
            copy_act.triggered.connect(
                lambda _=False: self._copy_plain_text(self._text)
            )
            menu.addAction(copy_act)

        anchor = self.browser.anchorAt(pos) if pos is not None else ""
        if anchor:
            menu.addSeparator()
            link_act = QAction(self.tr("Open Link"), menu)
            link_act.triggered.connect(
                lambda _=False, url=anchor: QDesktopServices.openUrl(QUrl(url))
            )
            menu.addAction(link_act)

        return menu

    @staticmethod
    def _copy_plain_text(text: str) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)

    def _on_browser_context_menu(self, pos) -> None:
        menu = self.build_context_menu(pos)
        menu.exec(self.browser.mapToGlobal(pos))

    def _apply_document_typography(self) -> None:
        """Ensure QTextDocument renders both prose and inline/block code in Plus Jakarta Sans."""
        palette = card_colors(is_dark(self))
        c = palette.get(self.role, palette["assistant"])
        code_bg = c.get("code_bg", palette["assistant"].get("code_bg", "#EFF3F7"))
        doc = self.browser.document()
        body_font = ui_font(12, bold=False)
        doc.setDefaultFont(body_font)

        code_font = ui_font(11, bold=False)
        code_font.setWeight(QFont.Weight.Medium)
        code_font.setFixedPitch(False)

        spans: list[tuple[int, int, bool]] = []
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.length() > 0:
                    if OBJECT_REPLACEMENT_CHAR in frag.text():
                        it += 1
                        continue
                    fmt = frag.charFormat()
                    fam = str(fmt.fontFamily() or "")
                    is_code = bool(fmt.fontFixedPitch()) or (
                        bool(fam) and fam.lower() != FONT_FAMILY.lower()
                    )
                    spans.append((frag.position(), frag.length(), is_code))
                it += 1
            block = block.next()

        if not spans:
            return

        code_fmt = QTextCharFormat()
        code_fmt.setFont(code_font)
        if hasattr(code_fmt, "setFontFamilies"):
            code_fmt.setFontFamilies([FONT_FAMILY])
        code_fmt.setFontFamily(FONT_FAMILY)
        code_fmt.setFontFixedPitch(False)
        code_fmt.setBackground(QColor(code_bg))
        code_fmt.setForeground(QColor(c["text"]))

        prose_fmt = QTextCharFormat()
        if hasattr(prose_fmt, "setFontFamilies"):
            prose_fmt.setFontFamilies([FONT_FAMILY])
        prose_fmt.setFontFamily(FONT_FAMILY)
        prose_fmt.setFontFixedPitch(False)
        prose_fmt.setFontLetterSpacingType(QFont.SpacingType.AbsoluteSpacing)
        prose_fmt.setFontLetterSpacing(0.2)
        prose_fmt.setFontWordSpacing(0.6)

        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        for start, length, is_code in spans:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(code_fmt if is_code else prose_fmt)
        cursor.endEditBlock()

    def retranslate_ui(self) -> None:
        """Refresh role title and action button tooltips on language change."""
        role_titles = {
            "user": self.tr("You"),
            "assistant": self.tr("AIGIS"),
            "system": self.tr("Error") if self._is_error else self.tr("System"),
        }
        self.header_label.setText(role_titles.get(self.role, self.role))
        tip_map = {
            "quote": self.tr("Quote response"),
            "copy": self.tr("Copy message text"),
            "edit": self.tr("Edit and resend this prompt"),
            "retry": self.tr("Send this prompt again"),
            "undo": self.tr("Undo latest QGIS task"),
        }
        for icon_kind, btn in self._action_buttons:
            tip = tip_map.get(icon_kind)
            if tip:
                btn.setToolTip(tip)
                btn.setAccessibleName(tip)

    def _render_user_body_with_mentions(
        self, body_txt: str, mentions: Optional[list[dict]] = None
    ) -> None:
        """Render user message body with inline atomic `/` skill and `@` layer chips."""
        doc = self.browser.document()
        doc.clear()
        body_font = ui_font(12, bold=False)
        doc.setDefaultFont(body_font)

        cur = QTextCursor(doc)
        cur.beginEditBlock()
        text = body_txt or ""
        pos = 0
        unmatched: list[dict] = []
        active_mentions = mentions if mentions is not None else self._mentions

        for m in active_mentions:
            name = str(m.get("name") or "").strip()
            if not name:
                continue
            trig = str(m.get("trigger") or "@").strip() or "@"
            etype = str(m.get("entity_type") or "layer").strip().lower()
            candidates = []
            tok = format_mention_token(m)
            if tok:
                candidates.append(tok)
            if etype == "skill" or trig == "/":
                clean = name.lstrip("/")
                candidates.extend([f'/"{clean}"', f"/{clean}"])
            else:
                candidates.extend([f'@"{name}"', f"@{name}"])

            best_idx = -1
            best_len = 0
            for pat in candidates:
                idx = text.find(pat, pos)
                if idx >= 0 and (best_idx < 0 or idx < best_idx):
                    best_idx = idx
                    best_len = len(pat)

            if best_idx >= 0:
                if best_idx > pos:
                    cur.insertText(text[pos:best_idx])
                cur.insertText(OBJECT_REPLACEMENT_CHAR, make_mention_char_format(m))
                pos = best_idx + best_len
            else:
                unmatched.append(m)

        if unmatched:
            saved_pos = cur.position()
            cur.setPosition(0)
            for idx_u, um in enumerate(unmatched):
                cur.insertText(OBJECT_REPLACEMENT_CHAR, make_mention_char_format(um))
                if idx_u + 1 < len(unmatched) or text:
                    cur.insertText(" ")
            cur.setPosition(cur.document().characterCount() - 1)
            _ = saved_pos

        if pos < len(text):
            cur.insertText(text[pos:])
        cur.endEditBlock()
        self._apply_document_typography()
        self._sync_height()

    def _render_content(self) -> None:
        quote_txt, body_txt = split_leading_quote(self._text)
        if quote_txt:
            self.quote_label.setText(quote_txt)
            self.quote_box.setVisible(True)
        else:
            self.quote_label.setText("")
            self.quote_box.setVisible(False)

        effective_mentions = self._mentions
        if self.role == "user" and not effective_mentions and body_txt:
            effective_mentions = extract_inline_mentions_from_text(body_txt)

        if body_txt.strip() or (self.role == "user" and effective_mentions):
            self.browser.setVisible(True)
            if self.role == "user" and effective_mentions:
                self._render_user_body_with_mentions(body_txt, mentions=effective_mentions)
            else:
                self.browser.setMarkdown(body_txt)
                self._apply_document_typography()
                self._sync_height()
        else:
            self.browser.clear()
            self.browser.setVisible(not bool(quote_txt) and not bool(self._attachments))
            if self.browser.isVisible():
                self._sync_height()

    def restyle(self) -> None:
        """Apply current light/dark theme colors, quote box styling, and document CSS."""
        palette = card_colors(is_dark(self))
        c = palette.get(self.role, palette["assistant"])
        u = palette["ui"]
        radius = "14px" if self.role == "user" else ("8px" if self.role == "system" else "12px")
        extra_margin = "margin-left: 28px; " if (self.role == "user" and self._show_actions) else ""

        if self._is_error and self.role == "system":
            bg = c.get("err_bg", c["bg"])
            border = c.get("err_border", u["danger"])
            hdr_color = c.get("err_header", u["danger"])
            self.setStyleSheet(
                f"MessageCard {{ background-color: {bg}; border: 1px solid {border}; "
                f"border-left: 3px solid {u['danger']}; border-radius: {radius}; }}"
            )
            self.error_badge.setStyleSheet(
                f"background-color: {u['danger']}; color: #FFFFFF; border: none; "
                f"border-radius: 8px; font-weight: 800; font-size: 11px;"
            )
            self.header_label.setStyleSheet(
                f"font-weight: 700; font-size: 11.5px; color: {hdr_color}; border: none; background: transparent;"
            )
        else:
            self.setStyleSheet(
                f"MessageCard {{ {extra_margin}background-color: {c['bg']}; border: 1px solid {c['border']}; "
                f"border-radius: {radius}; }}"
            )
            self.header_label.setStyleSheet(
                f"font-weight: 700; font-size: 11px; color: {c['header']}; border: none; background: transparent;"
            )

        if self.role == "assistant":
            self.header_icon.setPixmap(brand_pixmap(14))

        quote_bg = c.get("quote_bg", u["surface"])
        quote_text = c.get("quote_text", u["muted"])
        self.quote_box.setStyleSheet(
            f"QFrame#AigisCardQuoteBox {{ background-color: {quote_bg}; border: none; "
            f"border-left: 3px solid {u['accent']}; border-radius: 6px; margin-bottom: 2px; }}"
        )
        self.quote_label.setStyleSheet(
            f"color: {quote_text}; font-size: 11px; border: none; background: transparent;"
        )

        for lbl in self._attachment_labels:
            if lbl.objectName() == "AigisCardImgThumb":
                lbl.setStyleSheet(
                    f"border: 1px solid {c['border']}; border-radius: 6px; padding: 2px; background: {u['panel']};"
                )
            else:
                lbl.setStyleSheet(
                    f"background-color: {u['panel']}; color: {c['text']}; border: 1px solid {c['border']}; "
                    f"border-radius: 6px; padding: 2px 7px; font-size: 10.5px;"
                )

        self.browser.setStyleSheet(
            f"background: transparent; border: none; color: {c['text']};"
        )
        btn_qss = (
            f"QPushButton {{ background: transparent; border: none; border-radius: 5px; "
            f"padding: 2px; }}"
            f"QPushButton:hover {{ background-color: {u['ghost_hover']}; }}"
        )
        for icon_kind, btn in self._action_buttons:
            btn.setStyleSheet(btn_qss)
            btn.setIcon(svg_icon(icon_kind, u["muted"], 14))
            btn.setText("")

        code_bg = c.get("code_bg", palette["assistant"].get("code_bg", "#F1F5F9"))
        self.browser.document().setDefaultStyleSheet(
            f"body {{ font-family: '{FONT_FAMILY}'; color: {c['text']}; font-size: 12px; }}"
            f"code {{ background-color: {code_bg}; padding: 1px 4px; border-radius: 3px; "
            f"font-family: '{FONT_FAMILY}'; font-weight: 500; font-size: 11px; }}"
            f"pre {{ background-color: {code_bg}; padding: 6px 8px; border-radius: 6px; "
            f"font-family: '{FONT_FAMILY}'; font-weight: 500; font-size: 11px; }}"
            f"blockquote {{ background-color: {quote_bg}; color: {quote_text}; "
            f"margin: 4px 0px; padding: 4px 8px; }}"
            f"a {{ color: {u['link']}; }}"
        )
        if self._text or (self.role == "user" and self._mentions):
            self._render_content()
            self.browser.viewport().update()
            self._sync_height()

    def _sync_height(self) -> None:
        doc_height = self.browser.document().size().height()
        self.browser.setFixedHeight(max(22, int(doc_height) + 8))

    def set_markdown(self, text: str) -> None:
        """Replace the card's markdown content."""
        self._text = text
        self._render_content()

    def append_text(self, chunk: str) -> None:
        """Append a streamed text chunk and re-render markdown."""
        self._text += chunk
        self._render_content()

    def text(self) -> str:
        """Return the current raw markdown text."""
        return self._text
