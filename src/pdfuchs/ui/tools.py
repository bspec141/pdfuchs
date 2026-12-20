"""Werkzeuge in der Seitenansicht: Auswählen, Hand, Markieren, Notiz, Textfeld, Freihand,
Formen, Stempel, Messen. Vorschauen werden über der Seite gezeichnet; erst beim Loslassen wird
das Dokument (rückgängig machbar) geändert."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QInputDialog, QPlainTextEdit

from pdfuchs.core import annotations as an
from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.edit_tools import EDIT_TOOLS, FIELD_TOOLS, EditToolsMixin
from pdfuchs.ui.fill_tools import FillToolsMixin
from pdfuchs.ui.theme import ACCENT

TOOLS = {
    "select": "Auswählen",
    "hand": "Hand",
    "fill": "Ausfüllen",
    "edittext": "Text bearbeiten",
    "highlight": "Hervorheben",
    "underline": "Unterstreichen",
    "strikeout": "Durchstreichen",
    "note": "Notiz",
    "textbox": "Textfeld",
    "ink": "Freihand",
    "rect": "Rechteck",
    "circle": "Ellipse",
    "line": "Linie",
    "arrow": "Pfeil",
    "stamp": "Stempel",
    "distance": "Abstand messen",
    "area": "Fläche messen",
    "image": "Bild einfügen",
    "link": "Link einfügen",
    "field_text": "Textfeld (Formular)",
    "field_checkbox": "Kontrollkästchen",
    "field_radio": "Optionsfeld",
    "field_combobox": "Auswahlliste",
    "field_signature": "Signaturfeld",
    "redact": "Schwärzen",
    "sign": "Digital signieren",
}
MARKUP_KIND = {"highlight": "Highlight", "underline": "Underline", "strikeout": "StrikeOut"}
DRAG_TOOLS = {"textbox", "rect", "circle", "line", "arrow", "distance"}
IMAGE_STAMP_DPI = 150


@dataclass
class StampChoice:
    name: str
    kind: str = "text"  # "text" oder "image"
    text: str = ""
    color: tuple[float, float, float] = (0.78, 0.12, 0.12)
    path: str = ""
    builtin: bool = False

    def pixmap(self, author: str, with_date: bool) -> tuple[pymupdf.Pixmap, int]:
        if self.kind == "image":
            try:
                pix = pymupdf.Pixmap(self.path)
            except Exception as exc:
                raise FuchsError(
                    f"Das Stempelbild „{Path(self.path).name}“ fehlt oder ist beschädigt.",
                    detail=str(exc),
                ) from exc
            return pix, IMAGE_STAMP_DPI
        stamp = an.TextStamp(self.text, self.color, with_date)
        return an.render_text_stamp(stamp, author), 220


BUILTIN_STAMPS = [
    StampChoice("Genehmigt", text="GENEHMIGT", color=(0.1, 0.55, 0.2), builtin=True),
    StampChoice("Geprüft", text="GEPRÜFT", color=(0.1, 0.55, 0.2), builtin=True),
    StampChoice("Erledigt", text="ERLEDIGT", color=(0.1, 0.55, 0.2), builtin=True),
    StampChoice("Abgelehnt", text="ABGELEHNT", color=(0.78, 0.12, 0.12), builtin=True),
    StampChoice("Vertraulich", text="VERTRAULICH", color=(0.78, 0.12, 0.12), builtin=True),
    StampChoice("Entwurf", text="ENTWURF", color=(0.15, 0.35, 0.8), builtin=True),
    StampChoice("Kopie", text="KOPIE", color=(0.15, 0.35, 0.8), builtin=True),
    StampChoice("Eingegangen", text="EINGEGANGEN", color=(0.15, 0.35, 0.8), builtin=True),
]


@dataclass
class TextStyle:
    """Voreinstellung für neu eingefügten Text."""

    family: str = "arial"
    size: float = 12.0
    color: tuple[float, float, float] = (0.0, 0.0, 0.0)
    bold: bool = False
    italic: bool = False


@dataclass
class ToolContext:
    """Von allen Tabs geteilt: Stile, Stempel, Massstab, Autor."""

    styles: an.ToolStyles = field(default_factory=an.ToolStyles)
    stamps: list[StampChoice] = field(default_factory=lambda: list(BUILTIN_STAMPS))
    stamp_index: int = 0
    stamp_with_date: bool = True
    scale: an.MeasureScale = field(default_factory=an.MeasureScale)
    author: str = ""
    text: TextStyle = field(default_factory=TextStyle)

    @property
    def stamp(self) -> StampChoice:
        self.stamp_index = max(0, min(self.stamp_index, len(self.stamps) - 1))
        return self.stamps[self.stamp_index]

    def style(self, tool: str) -> an.Style:
        s = self.styles.get(tool)
        s.author = self.author
        return s


def qcolor(c, alpha: int = 255) -> QColor:
    col = QColor.fromRgbF(*c[:3]) if c else QColor("#000000")
    col.setAlpha(alpha)
    return col


class InlineEditor(QPlainTextEdit):
    """Texteingabe direkt auf der Seite. Ctrl+Enter oder Klick daneben übernimmt, Esc bricht ab."""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent, font_px: float) -> None:
        super().__init__(parent)
        self.setObjectName("inlineEditor")
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        # Schriftgrösse im Stylesheet: das App-Stylesheet würde setFont überschreiben
        self.setStyleSheet(
            "QPlainTextEdit#inlineEditor { background: rgba(255,255,255,235);"
            f" color: #111; border: 2px dashed {ACCENT}; padding: 2px;"
            f" font-size: {max(8, round(font_px))}px; }}"
        )
        self._done = False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._finish(cancel=True)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self._finish()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._finish()

    def _finish(self, cancel: bool = False) -> None:
        if self._done:
            return
        self._done = True
        text = self.toPlainText().strip()
        if cancel or not text:
            self.cancelled.emit()
        else:
            self.committed.emit(text)
        self.hide()
        self.deleteLater()


class ToolController(FillToolsMixin, EditToolsMixin, QObject):
    selectionChanged = Signal(object)  # an.AnnotInfo | None
    textSelectionChanged = Signal(str)
    toolChanged = Signal(str)
    annotationChanged = Signal()
    fieldSelected = Signal(object)  # forms.FieldInfo | None
    textEditChanged = Signal(object)  # TextEditState | None
    lastEditResult = Signal(object)  # te.EditResult
    signatureFieldClicked = Signal(object)  # forms.FieldInfo
    signRectDrawn = Signal(int, object)  # Seite, unrotiertes pymupdf.Rect

    def __init__(self, tab, context: ToolContext) -> None:
        super().__init__(tab)
        self.tab = tab
        self.view = tab.view
        self.session = tab.session
        self.ctx = context
        self.tool = "select"
        self.on_error: Callable[[FuchsError], None] | None = None
        self.view.tool_handler = self
        self._reset_drag()
        self.selected: an.AnnotInfo | None = None
        self.selected_visual: tuple[float, float, float, float] | None = None
        self.text_words: list[an.Word] = []
        self.text_page = -1
        self._text_visual: list[tuple[float, float, float, float]] = []
        self.editor: InlineEditor | None = None
        self._init_edit_tools()
        self._init_fill_tools()
        self.view.viewport().setMouseTracking(True)

    # ---- Zustand --------------------------------------------------------------

    def _reset_drag(self) -> None:
        self._page = -1
        self._start: tuple[float, float] | None = None
        self._cur: tuple[float, float] | None = None
        self._points: list[tuple[float, float]] = []
        self._moving = False
        self._pressed = False
        self._hover: tuple[float, float] | None = None

    def set_tool(self, tool: str) -> None:
        if tool not in TOOLS:
            raise ValueError(tool)
        self.finish_editing()
        self._reset_drag()
        self._hover_block = None
        self._hover_slot = None
        self._active_slot = None
        if tool not in FIELD_TOOLS:
            self.clear_field_selection()
        if tool != "select":
            self.clear_selection()
        if tool not in ("select", *MARKUP_KIND):
            self.clear_text_selection()
        self.tool = tool
        self.view.pan_mode = tool == "hand"
        self.view.update_cursor()
        self.view.viewport().update()
        self.toolChanged.emit(tool)

    def cursor(self) -> Qt.CursorShape:
        if self.tool == "select":
            return Qt.CursorShape.ArrowCursor
        if self.tool in MARKUP_KIND or self.tool in ("edittext", "fill"):
            return Qt.CursorShape.IBeamCursor
        return Qt.CursorShape.CrossCursor

    def _error(self, exc: FuchsError) -> None:
        if self.on_error:
            self.on_error(exc)
        else:
            raise exc

    def _apply(self, label: str, fn: Callable[[pymupdf.Document], object]) -> object | None:
        try:
            result = self.tab.apply(label, fn)
        except FuchsError as exc:
            self._error(exc)
            return None
        self.annotationChanged.emit()
        return result

    def _with_page(self, page: int, fn: Callable[[pymupdf.Page], object]) -> object:
        with self.session.lock:
            return fn(self.session.doc[page])

    def _unrot(self, page: pymupdf.Page, pt: tuple[float, float]) -> tuple[float, float]:
        return an.visual_to_page(page, *pt)

    # ---- Auswahl --------------------------------------------------------------

    def select(self, page: int, xref: int | None, scroll: bool = False) -> None:
        if xref is None:
            self.clear_selection()
            return
        try:
            info = self._with_page(page, lambda pg: an.get_annotation(pg, xref))
            vis = self._with_page(page, lambda pg: an.page_to_visual(pg, info.rect))
        except FuchsError:
            self.clear_selection()
            return
        self.selected = info
        self.selected_visual = vis
        if scroll:
            self.view.ensure_rect_visible(page, vis)
        self.view.viewport().update()
        self.selectionChanged.emit(info)

    def clear_selection(self) -> None:
        if self.selected is not None:
            self.selected = None
            self.selected_visual = None
            self.view.viewport().update()
            self.selectionChanged.emit(None)

    def refresh_selection(self) -> None:
        """Nach Änderungen: Auswahl neu lesen (xref kann verschwunden sein)."""
        if self.selected is None:
            return
        page, xref = self.selected.page, self.selected.xref
        if page >= self.session.page_count:
            self.clear_selection()
            return
        exists = self._with_page(page, lambda pg: any(a.xref == xref for a in pg.annots()))
        if exists:
            self.select(page, xref)
        else:
            self.clear_selection()

    def clear_text_selection(self) -> None:
        if self.text_words:
            self.text_words = []
            self._text_visual = []
            self.text_page = -1
            self.view.viewport().update()
            self.textSelectionChanged.emit("")

    @property
    def selected_text(self) -> str:
        return an.words_text(self.text_words)

    def copy_text(self) -> bool:
        text = self.selected_text
        if text:
            QApplication.clipboard().setText(text)
        return bool(text)

    def _update_text_selection(self) -> None:
        if self._start is None or self._cur is None:
            return

        def words(pg):
            ws = an.words_between(pg, self._unrot(pg, self._start), self._unrot(pg, self._cur))
            vis = [an.page_to_visual(pg, r) for r in an.line_rects(ws)]
            return ws, vis

        self.text_words, self._text_visual = self._with_page(self._page, words)
        self.text_page = self._page

    # ---- Maus -----------------------------------------------------------------

    def press(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self.text_box is not None:
            self.text_box.finish()  # Klick neben den Editor übernimmt den Text
            return
        if self.tool == "area" and self._points:
            self._points.append(self.view.hit_clamped(self._page, pos))
            self.view.viewport().update()
            return
        h = self.view.hit(pos)
        if h is None:
            if self.tool == "select":
                self.clear_selection()
                self.clear_text_selection()
            return
        page, x, y = h
        self._page, self._start, self._cur = page, (x, y), (x, y)
        self._pressed = True
        tool = self.tool
        if tool in EDIT_TOOLS:
            self._edit_press(page, (x, y))
            return
        if tool == "select":
            xref = self._with_page(page, lambda pg: an.annotation_at(pg, self._unrot(pg, (x, y))))
            if xref is not None:
                self.clear_text_selection()
                self.select(page, xref)
                self._moving = self.selected is not None and self.selected.kind not in (
                    an.TEXT_MARKUP
                )
                return
            self.clear_selection()
            self.clear_text_selection()
            if self._select_press_extra(page, (x, y)):
                self._pressed = False
                return
        elif tool == "note":
            self._pressed = False
            self._create_note(page, (x, y))
        elif tool == "stamp":
            self._pressed = False
            self._place_stamp(page, (x, y))
        elif tool == "ink":
            self._points = [(x, y)]
        elif tool == "area":
            self._points = [(x, y)]
            self._pressed = False

    def move(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self.tool == "area" and self._points:
            self._hover = self.view.hit_clamped(self._page, pos)
            self.view.viewport().update()
            return
        if not self._pressed or self._page < 0:
            self._hover_move(pos)
            return
        self._cur = self.view.hit_clamped(self._page, pos)
        if self.tool == "ink":
            if math.dist(self._points[-1], self._cur) > 0.8:
                self._points.append(self._cur)
        elif self.tool in ("select", *MARKUP_KIND) and not self._moving:
            self._update_text_selection()
            self.textSelectionChanged.emit(self.selected_text)
        self.view.viewport().update()

    def release(self, event: QMouseEvent) -> None:
        if not self._pressed:
            return
        self._pressed = False
        page, start, cur = self._page, self._start, self._cur
        tool = self.tool
        moved = start is not None and cur is not None and math.dist(start, cur) > 1.5
        try:
            if tool == "select":
                if self._moving and moved and self.selected is not None:
                    self._move_selected(start, cur)
                self._select_release_extra(moved)
                return
            if tool in EDIT_TOOLS:
                self._edit_release(page, start, cur, moved)
                return
            if tool in MARKUP_KIND:
                self._create_markup(page, start, cur, moved)
            elif tool == "ink":
                pts = list(self._points)
                if len(pts) >= 2:
                    self._create(
                        "Freihand zeichnen",
                        page,
                        lambda pg: an.add_ink(
                            pg, [[self._unrot(pg, p) for p in pts]], self.ctx.style("ink")
                        ),
                    )
            elif tool in DRAG_TOOLS:
                self._finish_drag(tool, page, start, cur, moved)
        finally:
            self._moving = False
            if tool != "area":
                self._points = []
            self._start = self._cur = None
            self.view.viewport().update()

    def double_click(self, event: QMouseEvent) -> None:
        if self.tool == "area" and len(self._points) >= 3:
            # Der Doppelklick hat bereits einen (doppelten) Punkt hinzugefügt
            pts = self._points[:-1] if len(self._points) > 3 else self._points
            self._finish_area(pts)
            return
        if self.tool == "select" and self.selected is not None:
            if self.selected.kind == "FreeText":
                self._edit_textbox(self.selected)
            elif self.selected.kind == "Text":
                self._edit_note(self.selected)

    def key(self, event: QKeyEvent) -> bool:
        k = event.key()
        if self.tool == "fill" and self.fill_key(event):
            return True
        if k == Qt.Key.Key_Escape:
            if self._points:
                self._reset_drag()
                self.view.viewport().update()
            elif self.selected is not None or self.text_words or self.selected_field:
                self.clear_selection()
                self.clear_text_selection()
                self.clear_field_selection()
            elif self.tool != "select":
                self.set_tool("select")
            return True
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.tool == "area":
            if len(self._points) >= 3:
                self._finish_area(list(self._points))
            return True
        if k == Qt.Key.Key_Delete and self.selected is not None:
            self.delete_selected()
            return True
        if k == Qt.Key.Key_Delete and self.selected_field is not None:
            self.delete_selected_field()
            return True
        return False

    # ---- Anlegen --------------------------------------------------------------

    def _create(self, label: str, page: int, fn: Callable[[pymupdf.Page], object]) -> object:
        return self._apply(label, lambda d: fn(d[page]))

    def _create_markup(self, page, start, cur, moved) -> None:
        kind = MARKUP_KIND[self.tool]
        style = self.ctx.style(self.tool)
        words = list(self.text_words) if self.text_page == page else []
        if words:
            rects = an.line_rects(words)
            text = an.words_text(words)
            self._create(
                TOOLS[self.tool], page, lambda pg: an.add_text_markup(pg, kind, rects, style, text)
            )
        elif moved and kind == "Highlight":
            # Bereich ohne Text (z. B. Bild) als Fläche hervorheben
            def area(pg):
                a, b = self._unrot(pg, start), self._unrot(pg, cur)
                r = pymupdf.Rect(a, b).normalize()
                return an.add_text_markup(pg, kind, [(r.x0, r.y0, r.x1, r.y1)], style)

            self._create("Bereich hervorheben", page, area)
        self.clear_text_selection()

    def _create_note(self, page: int, pt: tuple[float, float]) -> None:
        text, ok = QInputDialog.getMultiLineText(self.view, "Notiz", "Text der Notiz:")
        if ok and text.strip():
            style = self.ctx.style("note")
            self._create(
                "Notiz einfügen",
                page,
                lambda pg: an.add_note(pg, self._unrot(pg, pt), text.strip(), style),
            )

    def _place_stamp(self, page: int, pt: tuple[float, float]) -> None:
        choice = self.ctx.stamp
        try:
            pix, dpi = choice.pixmap(self.ctx.author, self.ctx.stamp_with_date)
        except FuchsError as exc:
            self._error(exc)
            return
        scale = 1.0
        if choice.kind == "image":
            w_pt = pix.width * 72 / dpi
            scale = min(1.0, 220 / w_pt)
        style = self.ctx.style("stamp")

        def place(pg):
            c = self._unrot(pg, pt)
            rect = an.stamp_rect(c, pix, dpi, scale)
            if pg.rotation in (90, 270):
                cx, cy = c
                w, h = rect[2] - rect[0], rect[3] - rect[1]
                rect = (cx - h / 2, cy - w / 2, cx + h / 2, cy + w / 2)
            return an.add_stamp_image(pg, rect, pix, style, choice.name)

        self._create(f"Stempel „{choice.name}“", page, place)

    def _finish_drag(self, tool, page, start, cur, moved) -> None:
        style = self.ctx.style(tool)
        if tool == "textbox":
            if not moved:
                cur = (start[0] + 200, start[1] + 40)
            self._open_textbox_editor(page, start, cur, style)
            return
        if not moved:
            return
        if tool in ("rect", "circle"):
            kind = "Square" if tool == "rect" else "Circle"

            def shape(pg):
                a, b = self._unrot(pg, start), self._unrot(pg, cur)
                return an.add_shape(pg, kind, (*a, *b), style)

            self._create(TOOLS[tool] + " zeichnen", page, shape)
        elif tool in ("line", "arrow"):
            self._create(
                TOOLS[tool] + " zeichnen",
                page,
                lambda pg: an.add_line(
                    pg, self._unrot(pg, start), self._unrot(pg, cur), style, arrow=tool == "arrow"
                ),
            )
        elif tool == "distance":
            scale = self.ctx.scale
            self._create(
                "Abstand messen",
                page,
                lambda pg: an.add_distance(
                    pg, self._unrot(pg, start), self._unrot(pg, cur), scale, style
                ),
            )

    def _finish_area(self, pts) -> None:
        page = self._page
        style = self.ctx.style("area")
        scale = self.ctx.scale
        self._reset_drag()
        self._create(
            "Fläche messen",
            page,
            lambda pg: an.add_area(pg, [self._unrot(pg, p) for p in pts], scale, style),
        )
        self.view.viewport().update()

    def _open_textbox_editor(
        self,
        page,
        start,
        cur,
        style,
        initial: str = "",
        on_commit: Callable[[str], None] | None = None,
    ) -> None:
        r = QRectF(
            self.view.visual_to_content(page, *start), self.view.visual_to_content(page, *cur)
        ).normalized()
        r.translate(
            -self.view.horizontalScrollBar().value(), -self.view.verticalScrollBar().value()
        )
        r.setWidth(max(r.width(), 80))
        r.setHeight(max(r.height(), style.fontsize * self.view.scale_px() * 1.8))
        editor = InlineEditor(self.view.viewport(), style.fontsize * self.view.scale_px())
        editor.setGeometry(r.toRect())
        editor.setPlainText(initial)
        self.editor = editor
        editor.finish = editor._finish
        self._track_editor(editor, page)

        def commit(text: str) -> None:
            self.editor = None
            if on_commit:
                on_commit(text)
                return

            def make(pg):
                a, b = self._unrot(pg, start), self._unrot(pg, cur)
                rr = pymupdf.Rect(a, b).normalize()
                min_h = style.fontsize * (text.count("\n") + 1) * 1.4 + 6
                if rr.height < min_h:
                    rr.y1 = rr.y0 + min_h
                return an.add_textbox(pg, (rr.x0, rr.y0, rr.x1, rr.y1), text, style)

            self._create("Textfeld einfügen", page, make)

        editor.committed.connect(commit)
        editor.cancelled.connect(lambda: setattr(self, "editor", None))
        editor.show()
        editor.setFocus()

    def _edit_textbox(self, info: an.AnnotInfo) -> None:
        page = info.page
        vis = self.selected_visual or info.rect
        style = an.Style(fontsize=12)

        def commit(text: str) -> None:
            new = self._create(
                "Textfeld ändern", page, lambda pg: an.set_content(pg, info.xref, text)
            )
            if new:
                self.select(page, new)

        self._open_textbox_editor(
            page, (vis[0], vis[1]), (vis[2], vis[3]), style, initial=info.content, on_commit=commit
        )

    def _edit_note(self, info: an.AnnotInfo) -> None:
        text, ok = QInputDialog.getMultiLineText(
            self.view, "Notiz", "Text der Notiz:", info.content
        )
        if ok:
            self.set_selected_content(text)

    # ---- Ändern der Auswahl ---------------------------------------------------

    def _move_selected(self, start, cur) -> None:
        info = self.selected
        page = info.page

        def move(pg):
            a, b = self._unrot(pg, start), self._unrot(pg, cur)
            return an.move_annotation(pg, info.xref, b[0] - a[0], b[1] - a[1])

        new = self._create("Kommentar verschieben", page, move)
        if new:
            self.select(page, new)

    def delete_selected(self) -> None:
        info = self.selected
        if info is None:
            return
        self.clear_selection()
        self._create(
            f"{info.label} löschen", info.page, lambda pg: an.delete_annotation(pg, info.xref)
        )

    def set_selected_content(self, text: str) -> None:
        info = self.selected
        if info is None:
            return
        new = self._create(
            "Kommentartext ändern", info.page, lambda pg: an.set_content(pg, info.xref, text)
        )
        if new:
            self.select(info.page, new)

    def set_selected_style(self, color=None, opacity=None, width=None) -> None:
        info = self.selected
        if info is None:
            return
        self._create(
            "Kommentar formatieren",
            info.page,
            lambda pg: an.set_style(pg, info.xref, color, opacity, width),
        )
        self.select(info.page, info.xref)

    # ---- Zeichnen -------------------------------------------------------------

    def paint_overlay(self, p: QPainter) -> None:
        self.paint_edit_overlay(p)
        self.paint_fill_overlay(p)
        v = self.view
        accent = QColor(v.theme.accent)
        if self._text_visual and 0 <= self.text_page < v.page_count:
            sel = QColor(accent)
            sel.setAlpha(80)
            for r in self._text_visual:
                p.fillRect(v.visual_rect_to_content(self.text_page, r), sel)
        if self.selected_visual is not None and self.selected is not None:
            r = v.visual_rect_to_content(self.selected.page, self.selected_visual)
            if self._moving and self._start and self._cur:
                d = v.visual_to_content(self.selected.page, *self._cur) - v.visual_to_content(
                    self.selected.page, *self._start
                )
                r.translate(d)
            pen = QPen(accent, 1.5, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r.adjusted(-3, -3, 3, 3))
        if self._page < 0 or self._page >= v.page_count:
            return
        style = self.ctx.style(self.tool) if self.tool in TOOLS else an.Style()
        pen = QPen(qcolor(style.color), max(1.0, style.width * v.scale_px()))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pg = self._page
        if self.tool == "ink" and len(self._points) >= 2:
            path = QPainterPath(v.visual_to_content(pg, *self._points[0]))
            for pt in self._points[1:]:
                path.lineTo(v.visual_to_content(pg, *pt))
            p.drawPath(path)
        elif self.tool == "area" and self._points:
            pts = [v.visual_to_content(pg, *pt) for pt in self._points]
            if self._hover:
                pts.append(v.visual_to_content(pg, *self._hover))
            fill = qcolor(style.color, 50)
            p.setBrush(fill)
            p.drawPolygon(pts)
            for pt in pts[:-1] if self._hover else pts:
                p.drawEllipse(pt, 3, 3)
        elif self._pressed and self._start and self._cur and self.tool in DRAG_TOOLS:
            a = v.visual_to_content(pg, *self._start)
            b = v.visual_to_content(pg, *self._cur)
            if self.tool in ("line", "arrow", "distance"):
                p.drawLine(a, b)
                if self.tool == "distance":
                    length = math.dist(self._start, self._cur)
                    p.setPen(QPen(qcolor(style.color)))
                    p.drawText(
                        QPointF((a.x() + b.x()) / 2 + 6, (a.y() + b.y()) / 2 - 6),
                        an.format_distance(length, self.ctx.scale),
                    )
            elif self.tool == "circle":
                p.drawEllipse(QRectF(a, b).normalized())
            else:
                if self.tool == "textbox":
                    p.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
                p.drawRect(QRectF(a, b).normalized())


# ---- Speichern der Werkzeugeinstellungen ----------------------------------------------


def context_to_dict(ctx: ToolContext) -> dict:
    return {
        "styles": {
            k: {
                "color": list(v.color),
                "fill": list(v.fill) if v.fill else None,
                "width": v.width,
                "opacity": v.opacity,
                "fontsize": v.fontsize,
            }
            for k, v in ctx.styles.styles.items()
        },
        "stamps": [
            {"name": s.name, "kind": s.kind, "text": s.text, "color": list(s.color), "path": s.path}
            for s in ctx.stamps
            if not s.builtin
        ],
        "stamp_index": ctx.stamp_index,
        "stamp_with_date": ctx.stamp_with_date,
        "scale": {"paper_mm": ctx.scale.paper_mm, "real": ctx.scale.real, "unit": ctx.scale.unit},
    }


def context_from_dict(data: dict, author: str) -> ToolContext:
    ctx = ToolContext(author=author)
    try:
        for k, v in (data.get("styles") or {}).items():
            st = an.default_style(k)
            st.color = tuple(v.get("color", st.color))[:3]
            st.fill = tuple(v["fill"])[:3] if v.get("fill") else st.fill
            st.width = float(v.get("width", st.width))
            st.opacity = float(v.get("opacity", st.opacity))
            st.fontsize = float(v.get("fontsize", st.fontsize))
            ctx.styles.styles[k] = st
        for s in data.get("stamps") or []:
            ctx.stamps.append(
                StampChoice(
                    s["name"],
                    s.get("kind", "text"),
                    s.get("text", ""),
                    tuple(s.get("color", (0.78, 0.12, 0.12)))[:3],
                    s.get("path", ""),
                )
            )
        ctx.stamp_index = int(data.get("stamp_index", 0))
        ctx.stamp_with_date = bool(data.get("stamp_with_date", True))
        sc = data.get("scale") or {}
        ctx.scale = an.MeasureScale(
            float(sc.get("paper_mm", 1)), float(sc.get("real", 1)), str(sc.get("unit", "mm"))
        )
    except (KeyError, TypeError, ValueError):
        return ToolContext(author=author)  # beschädigte Einstellungen: Standardwerte
    return ctx
