"""Phase-3-Werkzeuge für die Seitenansicht: Text bearbeiten/einfügen, Bild, Link, Formularfelder.
Dazu: Formulare ausfüllen, Links öffnen, Kontextmenü. Als Mixin für ToolController."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pymupdf
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
)
from shiboken6 import isValid

from pdfuchs.core import annotations as an
from pdfuchs.core import content as ct
from pdfuchs.core import forms
from pdfuchs.core import security as sec
from pdfuchs.core import text_edit as te
from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.theme import ACCENT

if TYPE_CHECKING:
    from pdfuchs.ui.tools import ToolContext

FIELD_TOOLS = {
    "field_text": "text",
    "field_checkbox": "checkbox",
    "field_radio": "radio",
    "field_combobox": "combobox",
    "field_signature": "signature",
}
EDIT_TOOLS = {"fill", "edittext", "image", "link", "redact", "sign", *FIELD_TOOLS}
DEFAULT_FIELD_SIZE = {
    "text": (160, 22),
    "checkbox": (14, 14),
    "radio": (14, 14),
    "combobox": (140, 22),
    "signature": (180, 50),
}
IMAGE_FILTER = "Bilder (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff)"
SAFE_SCHEMES = {"http", "https", "mailto"}
CAP_MID = 0.36  # Mitte der Grossbuchstaben über der Grundlinie (Anteil der Schriftgrösse)


def _line_box(ln: te.TextLine) -> tuple[float, float, float, float]:
    boxes = ln.char_boxes or [ln.bbox]
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


@dataclass
class TextEditState:
    page: int
    block: te.TextBlock | None  # None = neuer Text
    anchor: tuple[float, float]  # unrotierter Punkt im Block bzw. sichtbare Einfügeposition
    visual_rect: tuple[float, float, float, float]
    font: te.FontChoice
    size: float
    color: tuple[float, float, float]
    width: float | None = None  # Umbruchbreite für neuen Text (gezogener Rahmen)
    revision: int = 0

    @property
    def is_new(self) -> bool:
        return self.block is None


class TextEditBox(QPlainTextEdit):
    """Editor direkt auf der Seite. Ctrl+Enter übernimmt, Esc bricht ab. Ein Klick in das
    Eigenschaften-Panel übernimmt den Text nicht, damit Grösse/Farbe änderbar bleiben."""

    def __init__(self, parent, on_commit, on_cancel) -> None:
        super().__init__(parent)
        self.setObjectName("textEditBox")
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._on_commit = on_commit
        self._on_cancel = on_cancel
        self._done = False
        self.min_height = 0
        self.document().contentsChanged.connect(self.fit_height)

    def fit_height(self) -> None:
        """Höhe an die umbrochenen Zeilen anpassen, damit nichts verdeckt ist."""
        lines = 0
        block = self.document().begin()
        while block.isValid():
            layout = block.layout()
            lines += max(1, layout.lineCount() if layout else 1)
            block = block.next()
        h = lines * self.fontMetrics().lineSpacing() + 2 * self.document().documentMargin() + 6
        self.setFixedHeight(max(self.min_height, int(h)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            QTimer.singleShot(0, self.fit_height)

    def apply_style(self, family: str, px: float, color, bold: bool, italic: bool) -> None:
        # Schrift im Stylesheet setzen: das App-Stylesheet (font-size) würde setFont überschreiben
        c = QColor.fromRgbF(*color).name()
        self.setStyleSheet(
            "QPlainTextEdit#textEditBox { background: rgba(255,255,255,245); "
            f"color: {c}; border: 2px solid {ACCENT}; border-radius: 2px; padding: 0px; "
            f"font-family: '{family}'; font-size: {max(6, round(px))}px; "
            f"font-weight: {700 if bold else 400}; "
            f"font-style: {'italic' if italic else 'normal'}; }}"
        )
        self.document().setDocumentMargin(1)
        self.ensurePolished()
        QTimer.singleShot(0, self.fit_height)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finish(cancel=True)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.finish()
            return
        super().keyPressEvent(event)

    def finish(self, cancel: bool = False) -> None:
        if self._done:
            return
        self._done = True
        text = self.toPlainText()
        self.hide()
        self.deleteLater()
        if cancel:
            self._on_cancel()
        else:
            self._on_commit(text)


def font_family_for_qt(choice: te.FontChoice) -> tuple[str, bool, bool]:
    """Anzeige-Familie und Stil für die Vorschau im Editor."""
    name = choice.display
    bold = " fett" in name
    italic = " kursiv" in name
    family = name.replace(" fett", "").replace(" kursiv", "")
    family = {"Helvetica": "Arial", "Times": "Times New Roman", "Courier": "Courier New"}.get(
        family, family
    )
    return family, bold, italic


class EditToolsMixin:
    """Wird in ToolController gemischt; nutzt dessen view/session/ctx/_apply/_with_page."""

    ctx: ToolContext

    def _init_edit_tools(self) -> None:
        self._cache: dict[tuple[str, int], tuple[int, object]] = {}
        self.text_edit: TextEditState | None = None
        self.text_box: TextEditBox | None = None
        self.selected_field: forms.FieldInfo | None = None
        self.selected_field_visual: tuple[float, float, float, float] | None = None
        self._hover_block: tuple[int, tuple[float, float, float, float]] | None = None
        self._link_pending: ct.LinkInfo | None = None
        self.field_editor = None
        self._tracked: list[tuple[object, int, QPointF, float]] = []

    # ---- Offene Editoren folgen der Seite ------------------------------------------

    def _track_editor(self, widget, page: int) -> None:
        """Editor merken, damit er beim Scrollen und bei Grössenänderungen mitwandert."""
        v = self.view
        top_left = QPointF(v.page_rect(page).topLeft())
        scroll = QPointF(v.horizontalScrollBar().value(), v.verticalScrollBar().value())
        offset = QPointF(widget.pos()) + scroll - top_left
        self._tracked = [t for t in self._tracked if isValid(t[0]) and t[0] is not widget]
        self._tracked.append((widget, page, offset, v.zoom))

    def cancel_editing(self) -> None:
        """Alle offenen Editoren verwerfen (Dokument wird geschlossen)."""
        for widget, *_ in self._tracked:
            if isValid(widget) and not getattr(widget, "_done", False):
                widget.finish(cancel=True)
        self._tracked = []

    def reposition_editors(self) -> None:
        v = self.view
        alive = []
        for widget, page, offset, zoom in self._tracked:
            if not isValid(widget) or getattr(widget, "_done", False):
                continue
            if abs(zoom - v.zoom) > 1e-6 or page >= v.page_count:
                widget.finish()  # neuer Zoom: Text übernehmen statt falsch zu skalieren
                continue
            scroll = QPointF(v.horizontalScrollBar().value(), v.verticalScrollBar().value())
            pos = QPointF(v.page_rect(page).topLeft()) + offset - scroll
            widget.move(round(pos.x()), round(pos.y()))
            alive.append((widget, page, offset, zoom))
        self._tracked = alive

    # ---- Caches je Seite und Revision ---------------------------------------------

    def _cached(self, kind: str, page: int, fn):
        rev = self.session.revision
        hit = self._cache.get((kind, page))
        if hit and hit[0] == rev:
            return hit[1]
        val = self._with_page(page, fn)
        if len(self._cache) > 200:
            self._cache.clear()
        self._cache[(kind, page)] = (rev, val)
        return val

    def page_blocks(self, page: int):
        """(Block, sichtbares Blockrechteck, sichtbare Zeilenrechtecke) je Textblock."""

        def load(pg):
            return [
                (
                    b,
                    an.page_to_visual(pg, b.bbox),
                    [an.page_to_visual(pg, _line_box(ln)) for ln in b.lines],
                )
                for b in te.text_blocks(pg)
            ]

        return self._cached("blocks", page, load)

    def page_field_rects(self, page: int):
        def load(pg):
            if not pg.parent.is_form_pdf:
                return []
            return [(f, an.page_to_visual(pg, f.rect)) for f in forms.page_fields(pg)]

        return self._cached("fields", page, load)

    def page_link_rects(self, page: int):
        return self._cached(
            "links",
            page,
            lambda pg: [(ln, an.page_to_visual(pg, ln.rect)) for ln in ct.page_links(pg)],
        )

    @staticmethod
    def _contains(rect, pt, pad: float = 0.0) -> bool:
        return rect[0] - pad <= pt[0] <= rect[2] + pad and rect[1] - pad <= pt[1] <= rect[3] + pad

    def block_at_visual(self, page: int, pt):
        """Textblock unter dem Punkt – nur wenn wirklich eine Textzeile getroffen ist, nicht
        der leere Raum im Blockrechteck (z. B. ein Kästchen zwischen zwei Beschriftungen)."""
        hits = [
            (b, r)
            for b, r, lines in self.page_blocks(page)
            if any(self._contains(lr, pt, 2) for lr in lines)
        ]
        if not hits:
            return None
        return min(hits, key=lambda h: (h[1][2] - h[1][0]) * (h[1][3] - h[1][1]))

    def field_at_visual(self, page: int, pt):
        hits = [(f, r) for f, r in self.page_field_rects(page) if self._contains(r, pt)]
        if not hits:
            return None
        return min(hits, key=lambda h: (h[1][2] - h[1][0]) * (h[1][3] - h[1][1]))

    def link_at_visual(self, page: int, pt):
        for ln, r in self.page_link_rects(page):
            if self._contains(r, pt):
                return ln
        return None

    # ---- Werkzeugwechsel ------------------------------------------------------------

    def finish_editing(self) -> None:
        """Offenen Texteditor übernehmen (z. B. vor dem Speichern oder Werkzeugwechsel)."""
        if self.text_box is not None:
            self.text_box.finish()
        if self.field_editor is not None:
            self.field_editor.finish()

    def clear_field_selection(self) -> None:
        if self.selected_field is not None:
            self.selected_field = None
            self.selected_field_visual = None
            self.view.viewport().update()
            self.fieldSelected.emit(None)

    def select_field(self, page: int, xref: int) -> None:
        for f, r in self.page_field_rects(page):
            if f.xref == xref:
                self.selected_field = f
                self.selected_field_visual = r
                self.view.viewport().update()
                self.fieldSelected.emit(f)
                return
        self.clear_field_selection()

    def refresh_field_selection(self) -> None:
        f = self.selected_field
        if f is None:
            return
        if f.page >= self.session.page_count:
            self.clear_field_selection()
            return
        self.select_field(f.page, f.xref)

    # ---- Maus -----------------------------------------------------------------------

    def _edit_press(self, page: int, pt) -> None:
        tool = self.tool
        if tool == "fill":
            slot = self.slot_at(page, pt)
            if slot is not None:
                self._pressed = False
                self.open_slot(slot)
            return
        if tool in FIELD_TOOLS:
            hit = self.field_at_visual(page, pt)
            if hit is not None:
                self._pressed = False
                self.select_field(page, hit[0].xref)
                return
            self.clear_field_selection()

    def _edit_release(self, page: int, start, cur, moved: bool) -> None:
        tool = self.tool
        frame = pymupdf.Rect(start, cur).normalize() if moved else None
        if tool == "fill":
            if frame is not None and (frame.width < 20 or frame.height < 6):
                frame = None
            if frame is None:
                self._free_text_at(page, start)
            else:
                st = self.ctx.text
                font = te.new_text_font(st.family, st.bold, st.italic)
                self._edittext_new(page, start, frame, font, st.size, st.color)
        elif tool == "edittext":
            self._edittext_click(page, start, frame)
        elif tool == "image":
            self._insert_image(page, start, frame)
        elif tool == "link":
            if frame is None or frame.width < 4 or frame.height < 4:
                self._error(FuchsError("Bitte einen Rahmen um den Linkbereich ziehen."))
                return
            self._insert_link(page, frame)
        elif tool in FIELD_TOOLS:
            self._insert_field(page, FIELD_TOOLS[tool], start, frame)
        elif tool == "redact":
            if frame is None or frame.width < 2 or frame.height < 2:
                self._error(
                    FuchsError(
                        "Bitte einen Rahmen um den Bereich ziehen, der geschwärzt werden soll."
                    )
                )
                return

            def mark(d):
                pg = d[page]
                return sec.mark_redaction(pg, frame * pg.derotation_matrix)

            self._apply("Schwärzung vormerken", mark)
        elif tool == "sign":
            if frame is None or frame.width < 20 or frame.height < 10:
                self._error(
                    FuchsError(
                        "Bitte einen Rahmen ziehen, wo die sichtbare Signatur "
                        "erscheinen soll (mindestens 20 × 10 Punkte)."
                    )
                )
                return
            with self.session.lock:
                rect = frame * self.session.doc[page].derotation_matrix
            self.signRectDrawn.emit(page, rect)

    def _hover_move(self, pos: QPointF) -> None:
        """Mauszeiger/Hervorhebung beim Überfahren (ohne gedrückte Taste)."""
        if self.tool == "fill":
            h = self.view.hit(pos)
            shape = self._fill_hover(h[0], h[1:]) if h is not None else None
            if h is None and self._hover_slot is not None:
                self._hover_slot = None
                self.view.viewport().update()
            self.view.viewport().setCursor(shape or Qt.CursorShape.IBeamCursor)
            self.view.viewport().setToolTip("")
            return
        if self.tool not in ("select", "edittext"):
            return
        h = self.view.hit(pos)
        cursor = self.cursor()
        old_block = self._hover_block
        self._hover_block = None
        tip = ""
        if h is not None:
            page, x, y = h
            if self.tool == "edittext":
                b = self.block_at_visual(page, (x, y))
                if b is not None:
                    self._hover_block = (page, b[1])
                    cursor = Qt.CursorShape.IBeamCursor
            else:
                f = self.field_at_visual(page, (x, y))
                ln = None if f else self.link_at_visual(page, (x, y))
                area = None if f or ln else self._fill_hover(page, (x, y))
                if area is not None:
                    cursor = area
                    tip = "Klicken zum Ausfüllen"
                elif f is not None and f[0].kind not in ("button",):
                    cursor = Qt.CursorShape.PointingHandCursor
                    tip = f"{f[0].label}: {f[0].name}"
                elif ln is not None:
                    cursor = Qt.CursorShape.PointingHandCursor
                    tip = ln.description
        self.view.viewport().setCursor(cursor)
        self.view.viewport().setToolTip(tip)
        if old_block != self._hover_block:
            self.view.viewport().update()

    def _select_press_extra(self, page: int, pt) -> bool:
        """Auswahl-Werkzeug, kein Kommentar getroffen: Formularfeld ausfüllen oder Link merken.
        True = Klick verbraucht."""
        f = self.field_at_visual(page, pt)
        if f is not None:
            self._active_slot = None
            self._fill_field(f[0], f[1])
            return True
        self._link_pending = self.link_at_visual(page, pt)
        if self._link_pending is None:
            slot = self.slot_at(page, pt)
            if slot is not None and slot.area is not None:
                self.open_slot(slot)
                return True
        return False

    def _select_release_extra(self, moved: bool) -> None:
        ln, self._link_pending = self._link_pending, None
        if ln is not None and not moved:
            self.follow_link(ln)

    # ---- Text bearbeiten / einfügen ------------------------------------------------

    def _edittext_click(self, page: int, pt, frame: pymupdf.Rect | None) -> None:
        hit = None if frame is not None else self.block_at_visual(page, pt)
        if hit is not None:
            blk, vis = hit
            # Ankerpunkt: Mitte des ersten Zeichens der ersten Zeile (unrotiert)
            c = blk.lines[0].char_boxes[0] if blk.lines[0].char_boxes else blk.lines[0].bbox
            anchor = ((c[0] + c[2]) / 2, (c[1] + c[3]) / 2)
            state = TextEditState(
                page,
                blk,
                anchor,
                vis,
                blk.font_choice(),
                round(blk.size, 1),
                blk.color,
                revision=self.session.revision,
            )
            caret = None
            ox, oy = blk.lines[0].origin
            upright = abs(blk.angle) < 0.5 and self.view.view_rotation == 0
            if upright and self._with_page(page, lambda pg: pg.rotation) == 0:
                caret = (blk.lines[0].char_boxes[0][0] if blk.lines[0].char_boxes else ox, oy)
            self._open_text_box(state, blk.text, caret=caret)
            return
        st = self.ctx.text
        font = te.new_text_font(st.family, st.bold, st.italic)
        self._edittext_new(page, pt, frame, font, st.size, st.color)

    def _edittext_new(self, page: int, pt, frame, font: te.FontChoice, size: float, color) -> None:
        """Neuer Text. Ohne Rahmen ist der Klickpunkt die Schreibmarke: links der Textanfang,
        senkrecht die Mitte der Grossbuchstaben. Mit Rahmen beginnt der Text oben links."""
        asc = font.font.ascender
        if frame is not None:
            vis = (frame.x0, frame.y0, frame.x1, frame.y1)
            width = frame.width
            top = frame.y0
        else:
            top = pt[1] - (asc - CAP_MID) * size
            vis = (pt[0], top, pt[0] + max(160.0, size * 12), top + size * 1.3)
            width = None
        state = TextEditState(
            page,
            None,
            (vis[0], top),
            vis,
            font,
            size,
            color,
            width,
            revision=self.session.revision,
        )
        self._open_text_box(state, "", caret=(vis[0], top + asc * size))

    def _open_text_box(self, state: TextEditState, initial: str, caret=None) -> None:
        self.finish_editing()
        v = self.view
        r = v.visual_rect_to_content(state.page, state.visual_rect)
        r.translate(-v.horizontalScrollBar().value(), -v.verticalScrollBar().value())
        px = state.size * v.scale_px()
        lines = max(1, initial.count("\n") + 1)
        r = r.adjusted(-6, -4, 6, 4)
        r.setWidth(max(r.width(), 140))
        r.setHeight(max(r.height(), px * 1.35 * lines + 10))
        box = TextEditBox(v.viewport(), self._commit_text, self._cancel_text)
        box.setGeometry(r.toRect())
        box.min_height = int(r.height())
        box.setPlainText(initial)
        self.text_edit = state
        self.text_box = box
        self._style_text_box()
        box.show()
        if caret is not None:
            self._align_caret(box, state.page, caret)
        self._track_editor(box, state.page)
        box.setFocus()
        if initial and len(initial) < 60:
            box.selectAll()
        self.textEditChanged.emit(state)

    def _align_caret(self, box: TextEditBox, page: int, baseline_visual) -> None:
        """Editor so verschieben, dass seine erste Grundlinie und sein Textanfang genau dort
        liegen, wo PDFuchs den Text ins PDF schreibt."""
        v = self.view
        box.ensurePolished()
        target = v.visual_to_content(page, *baseline_visual)
        target -= QPointF(v.horizontalScrollBar().value(), v.verticalScrollBar().value())
        cur = box.textCursor()
        cur.setPosition(0)
        cr = box.cursorRect(cur)
        origin = box.viewport().mapTo(box, cr.topLeft())
        base_y = origin.y() + box.fontMetrics().ascent()
        dx = target.x() - (box.x() + origin.x())
        dy = target.y() - (box.y() + base_y)
        box.move(round(box.x() + dx), round(box.y() + dy))

    def _style_text_box(self) -> None:
        st, box = self.text_edit, self.text_box
        if st is None or box is None:
            return
        family, bold, italic = font_family_for_qt(st.font)
        box.apply_style(family, st.size * self.view.scale_px(), st.color, bold, italic)

    def update_text_edit(
        self, font: te.FontChoice | None = None, size: float | None = None, color=None
    ) -> None:
        """Vom Panel: Schrift/Grösse/Farbe des offenen Editors ändern."""
        st = self.text_edit
        if st is None:
            return
        if font is not None:
            st.font = font
        if size is not None:
            st.size = size
        if color is not None:
            st.color = tuple(color)
        self._style_text_box()
        if self.text_box is not None:
            self.text_box.setFocus()
        self.textEditChanged.emit(st)

    def _cancel_text(self) -> None:
        self.text_edit = None
        self.text_box = None
        self.textEditChanged.emit(None)
        self.view.setFocus()

    def _commit_text(self, text: str) -> None:
        st = self.text_edit
        self.text_edit = None
        self.text_box = None
        self.textEditChanged.emit(None)
        self.view.setFocus()
        if st is None:
            return
        if st.is_new:
            if not text.strip():
                return

            def add(d):
                return te.add_text(
                    d[st.page], st.anchor, text, st.font, st.size, st.color, width=st.width
                )

            if self._apply("Text einfügen", add) is not None:
                self.session.fonts_added = True
            return
        blk = st.block
        if (
            text == blk.text
            and st.font == blk.font_choice()
            and st.size == round(blk.size, 1)
            and tuple(st.color) == tuple(blk.color)
        ):
            return  # nichts geändert

        def edit(d):
            pg = d[st.page]
            fresh = te.block_at(pg, st.anchor, tolerance=0.5)
            if fresh is None:
                raise FuchsError(
                    "Der Text wurde zwischenzeitlich verändert. Bitte erneut anklicken."
                )
            return te.edit_block(pg, fresh, text, st.font, st.size, st.color)

        res = self._apply("Text bearbeiten", edit)
        if res is not None:
            self.session.fonts_added = True
            self.lastEditResult.emit(res)

    # ---- Bild, Link -----------------------------------------------------------------

    def _insert_image(self, page: int, pt, frame) -> None:
        path, _ = QFileDialog.getOpenFileName(self.view, "Bild einfügen", "", IMAGE_FILTER)
        if not path:
            return
        if frame is None or frame.width < 8 or frame.height < 8:
            frame = pymupdf.Rect(pt[0], pt[1], pt[0] + 200, pt[1] + 200)
        rect = tuple(frame)
        self._apply("Bild einfügen", lambda d: ct.insert_image(d[page], rect, path))

    def replace_image_at(self, page: int, xref: int) -> None:
        path, _ = QFileDialog.getOpenFileName(self.view, "Bild ersetzen", "", IMAGE_FILTER)
        if path:
            self._apply("Bild ersetzen", lambda d: ct.replace_image(d[page], xref, path))

    def delete_image_at(self, page: int, xref: int) -> None:
        self._apply("Bild löschen", lambda d: ct.delete_image(d[page], xref))

    def _insert_link(self, page: int, frame: pymupdf.Rect) -> None:
        from pdfuchs.ui.document_dialogs import LinkDialog

        dlg = LinkDialog(self.session.page_count, self.view.current_page, self.view)
        if not dlg.exec():
            return
        uri, target = dlg.result_target()
        rect = tuple(frame)
        self._apply(
            "Link einfügen", lambda d: ct.add_link(d[page], rect, uri=uri, target_page=target)
        )

    def follow_link(self, ln: ct.LinkInfo) -> None:
        if ln.kind == "page":
            self.view.go_to_page(ln.target)
            return
        if ln.kind != "uri" or not ln.uri:
            self._error(FuchsError("Dieser Link-Typ wird von PDFuchs nicht geöffnet."))
            return
        url = QUrl(ln.uri)
        if url.scheme().lower() not in SAFE_SCHEMES:
            self._error(
                FuchsError(
                    f"Der Link „{ln.uri}“ wird aus Sicherheitsgründen nicht geöffnet. "
                    "PDFuchs öffnet nur Web- und E-Mail-Adressen."
                )
            )
            return
        answer = QMessageBox.question(
            self.view,
            "Link öffnen",
            f"Diese Adresse im Browser öffnen?\n\n{ln.uri}",
            QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Open:
            QDesktopServices.openUrl(url)

    def delete_link_at(self, page: int, index: int) -> None:
        self._apply("Link löschen", lambda d: ct.delete_link(d[page], index))

    # ---- Formularfelder -------------------------------------------------------------

    def _insert_field(self, page: int, kind: str, pt, frame) -> None:
        if frame is None or frame.width < 6 or frame.height < 6:
            w, h = DEFAULT_FIELD_SIZE[kind]
            frame = pymupdf.Rect(pt[0], pt[1], pt[0] + w, pt[1] + h)
        with self.session.lock:
            name = forms.unique_name(self.session.doc, kind)
            groups = sorted(
                {f.name for f in forms.list_fields(self.session.doc) if f.kind == "radio"}
            )
        rect = frame
        options: list[str] = []
        value = ""
        if kind == "combobox":
            text, ok = QInputDialog.getMultiLineText(
                self.view, "Auswahlliste", "Einträge (einer pro Zeile):", "Ja\nNein"
            )
            if not ok:
                return
            options = [t for t in text.splitlines() if t.strip()]
        elif kind == "radio":
            group, ok = QInputDialog.getItem(
                self.view,
                "Optionsfeld",
                "Gruppe (gleiche Gruppe = nur eine Auswahl möglich):",
                groups + ([] if groups else [name]),
                0,
                True,
            )
            if not ok or not group.strip():
                return
            existing = [f for f in self._all_fields() if f.name == group.strip()]
            value, ok = QInputDialog.getText(
                self.view, "Optionsfeld", "Wert dieser Option:", text=f"Option {len(existing) + 1}"
            )
            if not ok or not value.strip():
                return
            name = group.strip()

        def add(d):
            pg = d[page]
            r = pymupdf.Rect(rect) * pg.derotation_matrix
            if kind == "text":
                return forms.add_text_field(pg, r, name)
            if kind == "checkbox":
                return forms.add_checkbox(pg, r, name)
            if kind == "radio":
                return forms.add_radio_button(pg, r, name, value)
            if kind == "combobox":
                return forms.add_combobox(pg, r, name, options)
            return forms.add_signature_field(pg, r, name)

        xref = self._apply(f"{forms.KIND_NAMES[kind]} anlegen", add)
        if xref:
            self.select_field(page, xref)

    def _all_fields(self) -> list[forms.FieldInfo]:
        with self.session.lock:
            return forms.list_fields(self.session.doc)

    def delete_selected_field(self) -> None:
        f = self.selected_field
        if f is None:
            return
        self.clear_field_selection()
        self._apply(f"{f.label} löschen", lambda d: forms.delete_field(d[f.page], f.xref))

    def rename_selected_field(self, name: str) -> None:
        f = self.selected_field
        if f is None or not name.strip() or name.strip() == f.name:
            return
        if (
            self._apply("Feld umbenennen", lambda d: forms.rename_field(d[f.page], f.xref, name))
            is not None
        ):
            self.select_field(f.page, f.xref)

    def set_selected_field_options(self, options: list[str]) -> None:
        f = self.selected_field
        if f is None:
            return
        if (
            self._apply("Einträge ändern", lambda d: forms.set_options(d[f.page], f.xref, options))
            is not None
        ):
            self.select_field(f.page, f.xref)

    def _fill_field(self, f: forms.FieldInfo, vis) -> None:
        if f.readonly:
            self._error(FuchsError(f"Das Feld „{f.name}“ ist schreibgeschützt."))
            return
        page, xref = f.page, f.xref
        if f.kind == "checkbox":
            self._apply(
                "Formular ausfüllen", lambda d: forms.set_value(d[page], xref, not f.checked)
            )
        elif f.kind == "radio":
            if not f.checked:
                self._apply("Formular ausfüllen", lambda d: forms.set_value(d[page], xref, True))
        elif f.kind in ("combobox", "listbox"):
            r = self._vp_rect(page, vis)
            value = self.choose_option(
                f, self.view.viewport().mapToGlobal(QPoint(int(r.left()), int(r.bottom())))
            )
            if value is not None and value != f.value:
                self._apply("Formular ausfüllen", lambda d: forms.set_value(d[page], xref, value))
        elif f.kind == "text":
            self._open_field_editor(f, vis)
        elif f.kind == "signature":
            self.signatureFieldClicked.emit(f)

    def choose_option(self, f: forms.FieldInfo, global_pos: QPoint) -> str | None:
        """Auswahlmenü für eine Auswahlliste; gibt den gewählten Eintrag zurück."""
        menu = QMenu(self.view)
        for opt in f.options:
            act = menu.addAction(opt)
            act.setCheckable(True)
            act.setChecked(opt == f.value)
        chosen = menu.exec(global_pos)
        return chosen.text() if chosen is not None else None

    def _vp_rect(self, page: int, vis) -> QRectF:
        v = self.view
        r = v.visual_rect_to_content(page, vis)
        r.translate(-v.horizontalScrollBar().value(), -v.verticalScrollBar().value())
        return r

    def _open_field_editor(self, f: forms.FieldInfo, vis) -> None:
        """Editor genau über dem Formularfeld, in der Schriftgrösse des Felds."""
        from pdfuchs.ui.fill_tools import (
            EDITOR_FONT,
            FIELD_PAD_PT,
            BoxLineEdit,
            BoxTextEdit,
            Slot,
            accent_css,
        )

        self.finish_editing()
        page, xref = f.page, f.xref
        if (
            self._active_slot is None
            or self._active_slot.field is None
            or (self._active_slot.field.xref != xref)
        ):
            self._active_slot = Slot(page, vis, field=f)

        def commit(text: str) -> None:
            self.field_editor = None
            if text != f.value:
                self._apply("Formular ausfüllen", lambda d: forms.set_value(d[page], xref, text))
            self.view.setFocus()

        r = self._vp_rect(page, vis)
        scale = self.view.scale_px()
        h_pt = (vis[3] - vis[1]) if f.multiline else min(vis[3] - vis[1], vis[2] - vis[0])
        size = f.fontsize or (10.0 if f.multiline else max(6.0, min(12.0, h_pt * 0.62)))
        px = size * scale
        accent = self.view.theme.accent
        if f.multiline:
            ed = BoxTextEdit(self.view.viewport(), commit, self.fill_next)
            ed.setStyleSheet(f"QPlainTextEdit#boxEditor {{ {accent_css(accent, px)} }}")
            ed.document().setDocumentMargin(max(1.0, FIELD_PAD_PT * scale - 2))
            ed.setPlainText(f.value)
        else:
            ed = BoxLineEdit(self.view.viewport(), commit, self.fill_next)
            spacing, pad = 0.0, max(0.0, FIELD_PAD_PT * scale - 2)
            if f.comb:
                from PySide6.QtGui import QFont, QFontMetricsF

                ed.setMaxLength(f.comb)
                font = QFont(EDITOR_FONT)
                font.setPixelSize(max(6, round(px)))
                cw = QFontMetricsF(font).horizontalAdvance("0")
                cell = r.width() / f.comb
                spacing, pad = max(0.0, cell - cw), max(0.0, (cell - cw) / 2 - 2)
            ed.setStyleSheet(
                f"QLineEdit#boxEditor {{ {accent_css(accent, px, spacing)}"
                f" padding: 0 0 0 {pad:.1f}px; }}"
            )
            ed.setText(f.value)
            ed.selectAll()
        extra = r.width() / f.comb if f.comb else 0
        ed.setGeometry(r.adjusted(-1, -1, 1 + extra, 1).toRect())
        self.field_editor = ed
        self._track_editor(ed, page)
        ed.show()
        ed.setFocus()

    # ---- Kontextmenü ---------------------------------------------------------------

    def context_menu(self, pos: QPointF, global_pos: QPoint) -> None:
        menu = self.build_context_menu(pos)
        if menu.actions():
            menu.exec(global_pos)

    def build_context_menu(self, pos: QPointF) -> QMenu:
        """Kontextmenü für eine Viewport-Position (leer, wenn es nichts anzubieten gibt)."""
        h = self.view.hit(pos)
        menu = QMenu(self.view)
        if self.selected_text:
            menu.addAction("Text kopieren", self.copy_text)
        if h is not None:
            page, x, y = h
            xref = self._with_page(page, lambda pg: an.annotation_at(pg, self._unrot(pg, (x, y))))
            if xref is not None:
                self.select(page, xref)
                menu.addAction("Kommentar löschen", self.delete_selected)
            f = self.field_at_visual(page, (x, y))
            if f is not None:
                info = f[0]
                if menu.actions():
                    menu.addSeparator()

                def rename(info=info):
                    name, ok = QInputDialog.getText(
                        self.view, "Feld umbenennen", "Name:", text=info.name
                    )
                    if ok:
                        self.selected_field = info
                        self.rename_selected_field(name)

                def delete(info=info):
                    self.selected_field = info
                    self.delete_selected_field()

                menu.addAction(f"{info.label} „{info.name}“ umbenennen …", rename)
                menu.addAction(f"{info.label} löschen", delete)
            img = self._with_page(page, lambda pg: ct.image_at(pg, self._unrot(pg, (x, y))))
            if img is not None:
                if menu.actions():
                    menu.addSeparator()
                menu.addAction("Bild ersetzen …", lambda: self.replace_image_at(page, img.xref))
                menu.addAction("Bild löschen", lambda: self.delete_image_at(page, img.xref))
            ln = self.link_at_visual(page, (x, y))
            if ln is not None:
                if menu.actions():
                    menu.addSeparator()
                menu.addAction(f"Link öffnen ({ln.description})", lambda: self.follow_link(ln))
                menu.addAction("Link löschen", lambda: self.delete_link_at(page, ln.index))
            if self.tool != "edittext" and self.block_at_visual(page, (x, y)) is not None:
                if menu.actions():
                    menu.addSeparator()
                menu.addAction("Text hier bearbeiten", lambda: self._edit_here(page, (x, y)))
        return menu

    def _edit_here(self, page: int, pt) -> None:
        self.set_tool("edittext")
        self._edittext_click(page, pt, None)

    # ---- Zeichnen ------------------------------------------------------------------

    def paint_edit_overlay(self, p: QPainter) -> None:
        v = self.view
        accent = QColor(v.theme.accent)
        visible = set(v.visible_pages())
        # Formularfelder hervorheben (wie in Formular-Programmen üblich)
        fill = QColor(80, 140, 255, 26)
        border = QColor(80, 140, 255, 90)
        for page in sorted(visible):
            for f, r in self.page_field_rects(page):
                rr = v.visual_rect_to_content(page, r)
                p.fillRect(rr, fill)
                p.setPen(QPen(border, 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(rr)
                if f.kind == "signature":
                    p.setPen(QPen(QColor(150, 110, 20), 1))
                    p.drawText(
                        rr.adjusted(4, 2, -4, -2),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        "✎ Signatur",
                    )
        if self._hover_block is not None and self.text_box is None:
            page, r = self._hover_block
            if page in visible:
                p.setPen(QPen(accent, 1.2, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(v.visual_rect_to_content(page, r).adjusted(-3, -2, 3, 2))
        if self.selected_field is not None and self.selected_field_visual is not None:
            rr = v.visual_rect_to_content(self.selected_field.page, self.selected_field_visual)
            p.setPen(QPen(accent, 2, Qt.PenStyle.DashLine))
            p.drawRect(rr.adjusted(-3, -3, 3, 3))
        if self._pressed and self._start and self._cur and self.tool in EDIT_TOOLS:
            a = v.visual_to_content(self._page, *self._start)
            b = v.visual_to_content(self._page, *self._cur)
            p.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 25))
            p.drawRect(QRectF(a, b).normalized())
