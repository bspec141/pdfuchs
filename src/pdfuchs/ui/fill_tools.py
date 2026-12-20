"""Werkzeug „Ausfüllen“: erkannte Kästchen, Linien und Ankreuzfelder anklicken und direkt
hineinschreiben. Tab springt zum nächsten Feld, Shift+Tab zurück. Klick auf eine freie
Stelle schreibt Text genau dort hin. Als Mixin für ToolController."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit

from pdfuchs.core import annotations as an
from pdfuchs.core import fill, forms
from pdfuchs.core import text_edit as te

if TYPE_CHECKING:
    from pdfuchs.ui.tools import ToolContext

EDITOR_FONT = "Arial"  # entspricht Helvetica, mit der die Felder geschrieben werden
FIELD_PAD_PT = 2.0  # MuPDF schreibt den Feldtext 2 pt nach dem linken Rand


def accent_css(accent: str, px: float, comb_spacing: float = 0.0) -> str:
    spacing = f"letter-spacing: {comb_spacing:.2f}px;" if comb_spacing else ""
    return (
        "background: rgba(255,255,255,240); color: #111;"
        f" border: 1.5px solid {accent}; border-radius: 3px;"
        f" font-family: '{EDITOR_FONT}'; font-size: {max(6, round(px))}px; {spacing}"
    )


class _TabMixin:
    """Tab/Shift+Tab übernehmen den Wert und springen zum nächsten/vorigen Feld."""

    _on_tab = None

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            step = (
                -1
                if e.key() == Qt.Key.Key_Backtab
                or (e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                else 1
            )
            on_tab = self._on_tab
            self.finish()
            if on_tab is not None:
                QTimer.singleShot(0, lambda: on_tab(step))
            return True
        return super().event(e)


class BoxLineEdit(_TabMixin, QLineEdit):
    """Einzeiliger Editor genau über einem Kästchen bzw. einer Linie."""

    def __init__(self, parent, on_commit, on_tab=None) -> None:
        super().__init__(parent)
        self.setObjectName("boxEditor")
        self._on_commit = on_commit
        self._on_tab = on_tab
        self._done = False
        self.returnPressed.connect(self._enter)

    def _enter(self) -> None:
        # Enter = übernehmen und weiter zum nächsten Feld (wie in Formular-Programmen üblich)
        on_tab = self._on_tab
        self.finish()
        if on_tab is not None:
            QTimer.singleShot(0, lambda: on_tab(1))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finish(cancel=True)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.finish()

    def finish(self, cancel: bool = False) -> None:
        if self._done:
            return
        self._done = True
        self._on_tab = None if cancel else self._on_tab
        text = self.text()
        self.hide()
        self.deleteLater()
        if not cancel:
            self._on_commit(text)


class BoxTextEdit(_TabMixin, QPlainTextEdit):
    """Mehrzeiliger Editor für grosse Kästchen. Ctrl+Enter oder Klick daneben übernimmt."""

    def __init__(self, parent, on_commit, on_tab=None) -> None:
        super().__init__(parent)
        self.setObjectName("boxEditor")
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self._on_commit = on_commit
        self._on_tab = on_tab
        self._done = False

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

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.finish()

    def finish(self, cancel: bool = False) -> None:
        if self._done:
            return
        self._done = True
        text = self.toPlainText()
        self.hide()
        self.deleteLater()
        if not cancel:
            self._on_commit(text)


@dataclass(frozen=True)
class Slot:
    """Eine Stelle zum Ausfüllen: erkannter Bereich oder vorhandenes Formularfeld."""

    page: int
    visual: tuple[float, float, float, float]
    area: fill.FillArea | None = None
    field: forms.FieldInfo | None = None

    @property
    def key(self) -> tuple[int, int, float]:
        return (self.page, round(self.visual[1] / 6), self.visual[0])


class FillToolsMixin:
    """Wird in ToolController gemischt; nutzt dessen view/session/_apply/_cached."""

    ctx: ToolContext

    def _init_fill_tools(self) -> None:
        self._hover_slot: Slot | None = None
        self._active_slot: Slot | None = None

    # ---- Erkennung (je Seite und Revision zwischengespeichert) ---------------------

    def page_fill_areas(self, page: int) -> list[tuple[fill.FillArea, tuple]]:
        def load(pg):
            return [(a, an.page_to_visual(pg, a.rect)) for a in fill.detect_fill_areas(pg)]

        return self._cached("fill", page, load)

    def page_slots(self, page: int) -> list[Slot]:
        slots = [Slot(page, vis, area=a) for a, vis in self.page_fill_areas(page)]
        slots += [
            Slot(page, vis, field=f)
            for f, vis in self.page_field_rects(page)
            if f.kind in ("text", "checkbox", "radio", "combobox", "listbox") and not f.readonly
        ]
        return sorted(slots, key=lambda s: s.key)

    def slot_at(self, page: int, pt) -> Slot | None:
        hits = [s for s in self.page_slots(page) if self._contains(s.visual, pt, 1.5)]
        if not hits:
            return None
        return min(hits, key=lambda s: (s.visual[2] - s.visual[0]) * (s.visual[3] - s.visual[1]))

    def count_fill_areas(self, pages: int = 3) -> int:
        """Anzahl erkannter Stellen auf den ersten Seiten (für den Hinweis beim Öffnen)."""
        n = 0
        for i in range(min(pages, self.session.page_count)):
            n += len(self.page_fill_areas(i))
        return n

    # ---- Bedienung -----------------------------------------------------------------

    def _fill_click(self, page: int, pt) -> None:
        slot = self.slot_at(page, pt)
        if slot is not None:
            self.open_slot(slot)
            return
        self._free_text_at(page, pt)

    def open_slot(self, slot: Slot) -> None:
        self.finish_editing()
        self._active_slot = slot
        self.view.ensure_rect_visible(slot.page, slot.visual)
        if slot.field is not None:
            self._fill_field(slot.field, slot.visual)
            return
        area = slot.area
        if area.kind == "checkbox":
            page = slot.page
            self._apply("Ankreuzen", lambda d: fill.fill_checkbox(d[page], area))
            return
        self._open_area_editor(slot)

    def _open_area_editor(self, slot: Slot) -> None:
        area, page = slot.area, slot.page
        v = self.view
        scale = v.scale_px()
        px = fill.font_size_for(area) * scale
        r = self._vp_rect(page, slot.visual)

        def commit(text: str) -> None:
            self.field_editor = None
            self.view.setFocus()
            if text.strip():
                self._apply("Formular ausfüllen", lambda d: fill.fill_text(d[page], area, text))

        on_tab = self.fill_next
        accent = v.theme.accent
        if area.kind == "multiline":
            ed = BoxTextEdit(v.viewport(), commit, on_tab)
            ed.setStyleSheet(f"QPlainTextEdit#boxEditor {{ {accent_css(accent, px)} }}")
            ed.document().setDocumentMargin(max(1.0, FIELD_PAD_PT * scale - 2))
        else:
            ed = BoxLineEdit(v.viewport(), commit, on_tab)
            spacing = 0.0
            pad = max(0.0, FIELD_PAD_PT * scale + 1.5 * scale - 2)
            if area.kind == "comb":
                ed.setMaxLength(area.cells)
                cell = r.width() / area.cells
                f = QFont(EDITOR_FONT)
                f.setPixelSize(max(6, round(px)))
                cw = QFontMetricsF(f).horizontalAdvance("0")
                spacing = max(0.0, cell - cw)
                pad = max(0.0, (cell - cw) / 2 - 2)
            ed.setStyleSheet(
                f"QLineEdit#boxEditor {{ {accent_css(accent, px, spacing)}"
                f" padding: 0 0 0 {pad:.1f}px; }}"
            )
        extra = r.width() / area.cells if area.kind == "comb" else 0  # Platz, damit nichts scrollt
        ed.setGeometry(r.adjusted(-1, -1, 1 + extra, 1).toRect())
        ed.setMinimumHeight(max(12, int(r.height()) + 2))
        self.field_editor = ed
        self._track_editor(ed, page)
        ed.show()
        ed.setFocus()

    def fill_next(self, step: int = 1) -> None:
        """Zum nächsten (oder vorigen) Feld springen, auch über Seitengrenzen."""
        cur = self._active_slot
        if cur is None:
            return
        n = self.session.page_count
        pages = range(cur.page, n) if step > 0 else range(cur.page, -1, -1)
        for page in pages:
            slots = self.page_slots(page)
            if step < 0:
                slots = list(reversed(slots))
            for s in slots:
                ahead = s.key > cur.key if step > 0 else s.key < cur.key
                if ahead and not self._same_place(s, cur):
                    self.view.ensure_rect_visible(page, s.visual)
                    QTimer.singleShot(0, lambda s=s: self._reopen(s))
                    return
        self._active_slot = None

    @staticmethod
    def _same_place(a: Slot, b: Slot) -> bool:
        return a.page == b.page and an_iou(a.visual, b.visual) > 0.6

    def _reopen(self, slot: Slot) -> None:
        # Nach dem Scrollen: Stelle neu bestimmen (das Ausfüllen kann sie verändert haben)
        cx = (slot.visual[0] + slot.visual[2]) / 2
        cy = (slot.visual[1] + slot.visual[3]) / 2
        fresh = self.slot_at(slot.page, (cx, cy)) or slot
        if fresh.area is not None and fresh.area.kind == "checkbox":
            # Ankreuzfelder beim Durchtabben nicht automatisch ankreuzen
            self._active_slot = fresh
            self.view.viewport().update()
            return
        self.open_slot(fresh)

    def _free_text_at(self, page: int, pt) -> None:
        """Freier Text genau an der Klickstelle: der Klickpunkt ist links die Schreibmarke,
        senkrecht die Mitte der Grossbuchstaben."""
        st = self.ctx.text
        font = te.new_text_font(st.family, st.bold, st.italic)
        self._edittext_new(page, pt, None, font, st.size, st.color)

    # ---- Maus & Zeichnen -------------------------------------------------------------

    def _fill_hover(self, page: int, pt) -> Qt.CursorShape | None:
        slot = self.slot_at(page, pt)
        old, self._hover_slot = self._hover_slot, slot
        if old != slot:
            self.view.viewport().update()
        if slot is None:
            return None
        if slot.area is not None and slot.area.kind == "checkbox":
            return Qt.CursorShape.PointingHandCursor
        if slot.field is not None and slot.field.kind not in ("text",):
            return Qt.CursorShape.PointingHandCursor
        return Qt.CursorShape.IBeamCursor

    def paint_fill_overlay(self, p: QPainter) -> None:
        v = self.view
        accent = QColor(v.theme.accent)
        visible = sorted(set(v.visible_pages()))
        show_all = self.tool == "fill"
        soft = QColor(accent)
        soft.setAlpha(20)
        edge = QColor(accent)
        edge.setAlpha(110)
        strong = QColor(accent)
        strong.setAlpha(45)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if show_all:
            for page in visible:
                for a, vis in self.page_fill_areas(page):
                    rr = v.visual_rect_to_content(page, vis)
                    p.fillRect(rr, soft)
                    if a.kind in ("line", "text") and a.source in ("line", "underscore"):
                        p.setPen(QPen(edge, 1))
                        p.drawLine(rr.bottomLeft(), rr.bottomRight())
                    else:
                        p.setPen(QPen(edge, 1, Qt.PenStyle.DotLine))
                        p.drawRoundedRect(rr, 2, 2)
        h = self._hover_slot
        idle = self.field_editor is None
        if h is not None and h.page in visible and idle and (show_all or h.area is not None):
            rr = v.visual_rect_to_content(h.page, h.visual)
            p.fillRect(rr, strong)
            p.setPen(QPen(accent, 1.5))
            p.drawRoundedRect(rr.adjusted(-1, -1, 1, 1), 3, 3)
        a = self._active_slot
        on_box = a is not None and a.area is not None and a.area.kind == "checkbox"
        if on_box and idle and show_all and a.page in visible:
            rr = v.visual_rect_to_content(a.page, a.visual)
            p.setPen(QPen(accent, 2))
            p.drawRoundedRect(rr.adjusted(-2, -2, 2, 2), 3, 3)

    def fill_key(self, event: QKeyEvent) -> bool:
        """Tasten im Ausfüll-Modus ohne offenen Editor (Tab/Leertaste auf Ankreuzfeldern)."""
        a = self._active_slot
        k = event.key()
        if a is None:
            return False
        if k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.fill_next(-1 if k == Qt.Key.Key_Backtab else 1)
            return True
        if k == Qt.Key.Key_Space and a.area is not None and a.area.kind == "checkbox":
            page, area = a.page, a.area
            self._apply("Ankreuzen", lambda d: fill.fill_checkbox(d[page], area))
            return True
        return False


def an_iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area
