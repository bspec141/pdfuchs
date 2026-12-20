"""Die Hauptansicht: alle Seiten untereinander (oder paarweise), nur Sichtbares wird gerendert."""

from __future__ import annotations

import bisect
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea

from pdfuchs.core.render import all_page_sizes, rotate_point, rotate_rect, unrotate_point
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.render_service import RenderService
from pdfuchs.ui.theme import Theme

PX_PER_PT = 96 / 72  # 100 % = Originalgrösse auf einem 96-dpi-Bildschirm
MIN_ZOOM, MAX_ZOOM = 0.1, 8.0
ZOOM_STEPS = [
    0.1,
    0.25,
    0.33,
    0.5,
    0.67,
    0.75,
    0.9,
    1.0,
    1.1,
    1.25,
    1.5,
    1.75,
    2.0,
    2.5,
    3.0,
    4.0,
    5.0,
    6.0,
    8.0,
]
GAP = 14
MARGIN = 24
CACHE_PAGES = 40
PRELOAD = 2


@dataclass
class _Cached:
    scale: float
    rotation: int
    revision: int
    image: QImage


class PageView(QAbstractScrollArea):
    currentPageChanged = Signal(int)
    zoomChanged = Signal(float)
    layoutChanged = Signal()

    def __init__(self, session: DocumentSession, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.theme = theme
        self.service = RenderService(session, self)
        self.service.rendered.connect(self._on_rendered)
        self.service.failed.connect(self._on_failed)

        self.zoom = 1.0
        self.fit_mode: str | None = "width"  # "width", "page" oder None
        self.two_page = False
        self.view_rotation = 0
        self._sizes: list[tuple[float, float]] = []  # sichtbare Grösse je Seite in Punkt
        self._rects: list[QRect] = []  # Seitenrechtecke im Inhaltskoordinatensystem (px)
        self._row_tops: list[int] = []
        self._row_pages: list[list[int]] = []
        self._content_w = 0
        self._content_h = 0
        self._cache: OrderedDict[int, _Cached] = OrderedDict()
        self._failed: dict[int, int] = {}  # page -> revision
        self._current = 0
        self._highlights: dict[int, list[tuple[float, float, float, float]]] = {}
        self._active_hit: tuple[int, tuple[float, float, float, float]] | None = None
        self.tool_handler = None  # bekommt Maus-/Tastenereignisse und zeichnet Vorschauen
        self._pan_start: tuple[QPoint, int, int] | None = None
        self.pan_mode = False

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setSingleStep(40)
        self.reload()

    # ---- Layout ---------------------------------------------------------------

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    @property
    def current_page(self) -> int:
        return self._current

    def _px_per_pt(self) -> float:
        return PX_PER_PT * self.zoom

    def _visual_size(self, i: int) -> tuple[float, float]:
        w, h = self._sizes[i]
        return (h, w) if self.view_rotation in (90, 270) else (w, h)

    def reload(self) -> None:
        """Nach Änderungen am Dokument: Grössen neu lesen, Cache leeren."""
        with self.session.lock:
            self._sizes = all_page_sizes(self.session.doc)
        self._cache.clear()
        self._failed.clear()
        self._current = min(self._current, max(0, self.page_count - 1))
        self._relayout(keep_page=True)

    def _rows(self) -> list[list[int]]:
        n = self.page_count
        if self.two_page:
            return [list(range(i, min(i + 2, n))) for i in range(0, n, 2)]
        return [[i] for i in range(n)]

    def _apply_fit(self) -> None:
        if not self.fit_mode or not self._sizes:
            return
        vw = max(50, self.viewport().width() - 2 * MARGIN)
        vh = max(50, self.viewport().height() - 2 * GAP)
        widest = 0.0
        tallest = 0.0
        for row in self._rows():
            ws = [self._visual_size(i)[0] for i in row]
            widest = max(widest, sum(ws) + GAP / PX_PER_PT * (len(row) - 1))
        cur_row = [self._current, self._current + 1] if self.two_page else [self._current]
        for i in cur_row:
            if i < self.page_count:
                tallest = max(tallest, self._visual_size(i)[1])
        z = vw / (widest * PX_PER_PT)
        if self.fit_mode == "page" and tallest:
            z = min(z, vh / (tallest * PX_PER_PT))
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, z))

    def _relayout(self, keep_page: bool = False, anchor: tuple[int, float, float] | None = None):
        """``anchor`` = (Seite, relative x, relative y) im Viewport, bleibt an Ort und Stelle."""
        if keep_page and anchor is None and self._rects:
            anchor = self._anchor_at(QPoint(0, 0))
        self._apply_fit()
        s = self._px_per_pt()
        self._rects = [QRect() for _ in range(self.page_count)]
        self._row_tops = []
        self._row_pages = self._rows()
        widths = []
        for row in self._row_pages:
            widths.append(
                sum(round(self._visual_size(i)[0] * s) for i in row) + GAP * (len(row) - 1)
            )
        self._content_w = (max(widths) if widths else 0) + 2 * MARGIN
        avail_w = max(self._content_w, self.viewport().width())
        y = GAP
        for row, row_w in zip(self._row_pages, widths, strict=True):
            self._row_tops.append(y)
            x = (avail_w - row_w) // 2
            row_h = 0
            for i in row:
                w, h = self._visual_size(i)
                pw, ph = round(w * s), round(h * s)
                self._rects[i] = QRect(x, y, pw, ph)
                x += pw + GAP
                row_h = max(row_h, ph)
            y += row_h + GAP
        self._content_h = y
        self._update_scrollbars()
        if anchor:
            self._restore_anchor(anchor)
        self.viewport().update()
        self.zoomChanged.emit(self.zoom)
        self.layoutChanged.emit()
        self._update_current()

    def _update_scrollbars(self) -> None:
        vp = self.viewport().size()
        hbar, vbar = self.horizontalScrollBar(), self.verticalScrollBar()
        hbar.setRange(0, max(0, self._content_w - vp.width()))
        hbar.setPageStep(vp.width())
        vbar.setRange(0, max(0, self._content_h - vp.height()))
        vbar.setPageStep(vp.height())

    def _offset(self) -> QPoint:
        return QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def _anchor_at(self, vp_pos: QPoint) -> tuple[int, float, float] | None:
        if not self._rects:
            return None
        content = vp_pos + self._offset()
        page = self.page_at_content_y(content.y())
        r = self._rects[page]
        if r.isEmpty():
            return None
        return (page, (content.x() - r.x()) / r.width(), (content.y() - r.y()) / r.height())

    def _restore_anchor(self, anchor: tuple[int, float, float], vp_pos: QPoint | None = None):
        page, fx, fy = anchor
        if page >= len(self._rects):
            return
        vp_pos = vp_pos or QPoint(0, 0)
        r = self._rects[page]
        self.horizontalScrollBar().setValue(round(r.x() + fx * r.width()) - vp_pos.x())
        self.verticalScrollBar().setValue(round(r.y() + fy * r.height()) - vp_pos.y())

    def page_at_content_y(self, y: int) -> int:
        if not self._row_tops:
            return 0
        row = max(0, bisect.bisect_right(self._row_tops, y) - 1)
        return self._row_pages[row][0]

    def page_rect(self, i: int) -> QRect:
        return self._rects[i]

    def visible_pages(self) -> list[int]:
        if not self._row_tops:
            return []
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        first = max(0, bisect.bisect_right(self._row_tops, top) - 1)
        out = []
        for r in range(first, len(self._row_pages)):
            if self._row_tops[r] > bottom:
                break
            out.extend(self._row_pages[r])
        return out

    # ---- Zoom und Modi --------------------------------------------------------

    def set_zoom(self, zoom: float, anchor_vp: QPoint | None = None) -> None:
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        anchor_vp = anchor_vp or QPoint(self.viewport().width() // 2, self.viewport().height() // 2)
        anchor = self._anchor_at(anchor_vp)
        self.fit_mode = None
        self.zoom = zoom
        self._relayout()
        if anchor:
            self._restore_anchor(anchor, anchor_vp)

    def zoom_in(self) -> None:
        nxt = next((z for z in ZOOM_STEPS if z > self.zoom + 1e-3), MAX_ZOOM)
        self.set_zoom(nxt)

    def zoom_out(self) -> None:
        prev = next((z for z in reversed(ZOOM_STEPS) if z < self.zoom - 1e-3), MIN_ZOOM)
        self.set_zoom(prev)

    def set_fit(self, mode: str) -> None:
        self.fit_mode = mode
        self._relayout()
        self.go_to_page(self._current)

    def set_two_page(self, enabled: bool) -> None:
        if enabled != self.two_page:
            self.two_page = enabled
            self._relayout(keep_page=True)

    def rotate_view(self, delta: int) -> None:
        self.view_rotation = (self.view_rotation + delta) % 360
        page = self._current
        self._cache.clear()
        self._relayout()
        self.go_to_page(page)

    # ---- Navigation -----------------------------------------------------------

    def go_to_page(self, i: int, top_pt: float | None = None) -> None:
        if not self._rects:
            return
        i = max(0, min(i, self.page_count - 1))
        r = self._rects[i]
        y = r.y() - GAP
        if top_pt is not None and self.view_rotation == 0:
            y = r.y() + round(top_pt * self._px_per_pt()) - GAP
        self.verticalScrollBar().setValue(y)
        if r.width() > self.viewport().width():
            self.horizontalScrollBar().setValue(r.x() - MARGIN)
        self._current = i
        self.currentPageChanged.emit(i)

    def ensure_rect_visible(self, page: int, rect_pt: tuple[float, float, float, float]) -> None:
        vr = self._map_rect(page, rect_pt)
        vp = self.viewport().rect().translated(self._offset())
        if vp.contains(vr):
            return
        self.verticalScrollBar().setValue(vr.center().y() - vp.height() // 2)
        if vr.left() < vp.left() or vr.right() > vp.right():
            self.horizontalScrollBar().setValue(vr.center().x() - vp.width() // 2)

    def _update_current(self) -> None:
        if not self._rects:
            return
        vbar = self.verticalScrollBar()
        if vbar.value() <= 0:
            page = 0
        elif vbar.value() >= vbar.maximum():
            page = self.page_count - 1
        else:
            page = self.page_at_content_y(vbar.value() + self.viewport().height() // 3)
        if page != self._current:
            self._current = page
            self.currentPageChanged.emit(page)

    # ---- Suchtreffer ----------------------------------------------------------

    def set_highlights(
        self,
        hits: dict[int, list[tuple[float, float, float, float]]],
        active: tuple[int, tuple[float, float, float, float]] | None = None,
    ) -> None:
        self._highlights = hits
        self._active_hit = active
        self.viewport().update()

    def _map_rect(self, page: int, rect_pt: tuple[float, float, float, float]) -> QRect:
        w, h = self._sizes[page]
        x0, y0, x1, y1 = rotate_rect(rect_pt, w, h, self.view_rotation)
        s = self._px_per_pt()
        r = self._rects[page]
        return QRectF(r.x() + x0 * s, r.y() + y0 * s, (x1 - x0) * s, (y1 - y0) * s).toRect()

    # ---- Rendering ------------------------------------------------------------

    def _render_scale(self) -> float:
        return self._px_per_pt() * self.devicePixelRatioF()

    def _on_rendered(self, page: int, scale: float, rotation: int, revision: int, img: QImage):
        if revision != self.session.revision or rotation != self.view_rotation:
            return
        img.setDevicePixelRatio(self.devicePixelRatioF())
        self._cache[page] = _Cached(scale, rotation, revision, img)
        self._cache.move_to_end(page)
        while len(self._cache) > CACHE_PAGES:
            self._cache.popitem(last=False)
        if page < len(self._rects) and self._rects[page].intersects(
            self.viewport().rect().translated(self._offset())
        ):
            self.viewport().update()

    def _on_failed(self, page: int, revision: int, message: str) -> None:
        if revision == self.session.revision:
            self._failed[page] = revision
            self.viewport().update()

    def paintEvent(self, event) -> None:
        t = self.theme
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(t.canvas))
        if not self._rects:
            return
        off = self._offset()
        p.translate(-off)
        visible = self.visible_pages()
        scale = self._render_scale()
        rev = self.session.revision
        wanted = set(visible)
        for i in visible:
            wanted.update(range(max(0, i - PRELOAD), min(self.page_count, i + PRELOAD + 1)))
        self.service.set_wanted(wanted)
        shadow = QColor(0, 0, 0, 90 if t.name == "dark" else 40)
        for i in visible:
            r = self._rects[i]
            p.fillRect(r.translated(0, 3).adjusted(-1, 0, 1, 1), shadow)
            p.fillRect(r, QColor("#FFFFFF"))
            cached = self._cache.get(i)
            fresh = (
                cached is not None
                and cached.revision == rev
                and cached.rotation == self.view_rotation
                and abs(cached.scale - scale) < 1e-3
            )
            if cached is not None and cached.rotation == self.view_rotation:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not fresh)
                p.drawImage(QRectF(r), cached.image, QRectF(cached.image.rect()))
            if self._failed.get(i) == rev:
                p.setPen(QColor("#B00020"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, "Seite kann nicht dargestellt werden")
            elif not fresh:
                self.service.request(i, scale, self.view_rotation)
            self._paint_hits(p, i)
        for i in wanted.difference(visible):
            c = self._cache.get(i)
            if not (c and c.revision == rev and abs(c.scale - scale) < 1e-3):
                self.service.request(i, scale, self.view_rotation)
        if self.tool_handler is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.tool_handler.paint_overlay(p)
        p.end()

    def _paint_hits(self, p: QPainter, page: int) -> None:
        rects = self._highlights.get(page)
        if not rects:
            return
        accent = QColor(self.theme.accent)
        fill = QColor(accent)
        fill.setAlpha(70)
        for rect in rects:
            p.fillRect(self._map_rect(page, rect), fill)
        if self._active_hit and self._active_hit[0] == page:
            strong = QColor(accent)
            strong.setAlpha(130)
            vr = self._map_rect(page, self._active_hit[1]).adjusted(-2, -2, 2, 2)
            p.fillRect(vr, strong)
            p.setPen(QPen(accent, 2))
            p.drawRect(vr)

    # ---- Ereignisse -----------------------------------------------------------

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        # offene Editoren (Text bearbeiten, Formularfeld) mit der Seite mitbewegen
        for child in self.viewport().children():
            if hasattr(child, "finish") and hasattr(child, "move"):
                child.move(child.pos() + QPoint(dx, dy))
        self.viewport().update()
        self._update_current()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._relayout(keep_page=True)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            steps = event.angleDelta().y() / 120
            if steps:
                factor = 1.15**steps
                self.set_zoom(self.zoom * factor, event.position().toPoint())
            event.accept()
            return
        super().wheelEvent(event)

    def focusNextPrevChild(self, next: bool) -> bool:
        # Tab/Shift+Tab gehören im Ausfüll-Modus dem Werkzeug (nächstes Feld)
        h = self.tool_handler
        if h is not None and getattr(h, "tool", "") == "fill" and h._active_slot is not None:
            return False
        return super().focusNextPrevChild(next)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self.tool_handler is not None and self.tool_handler.key(event):
            return
        if key == Qt.Key.Key_Home:
            self.go_to_page(0)
        elif key == Qt.Key.Key_End:
            self.go_to_page(self.page_count - 1)
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self.verticalScrollBar().triggerAction(
                self.verticalScrollBar().SliderAction.SliderPageStepAdd
            )
        elif key == Qt.Key.Key_PageUp:
            self.verticalScrollBar().triggerAction(
                self.verticalScrollBar().SliderAction.SliderPageStepSub
            )
        else:
            super().keyPressEvent(event)

    # ---- Koordinaten für Werkzeuge -------------------------------------------

    def hit(self, vp_pos: QPointF) -> tuple[int, float, float] | None:
        """Viewport-Position → (Seite, x, y) in sichtbaren Seitenkoordinaten (Punkt)."""
        if not self._rects:
            return None
        c = vp_pos + QPointF(self._offset())
        page = self.page_at_content_y(int(c.y()))
        candidates = [page, page + 1] if self.two_page else [page]
        for i in candidates:
            if i < self.page_count and QRectF(self._rects[i]).adjusted(-2, -2, 2, 2).contains(c):
                return (i, *self._content_to_visual(i, c))
        return None

    def hit_clamped(self, page: int, vp_pos: QPointF) -> tuple[float, float]:
        """Wie :meth:`hit`, aber auf eine bestimmte Seite bezogen und auf sie begrenzt."""
        c = vp_pos + QPointF(self._offset())
        r = QRectF(self._rects[page])
        c = QPointF(min(max(c.x(), r.left()), r.right()), min(max(c.y(), r.top()), r.bottom()))
        return self._content_to_visual(page, c)

    def _content_to_visual(self, page: int, c: QPointF) -> tuple[float, float]:
        r = self._rects[page]
        s = self._px_per_pt()
        x, y = (c.x() - r.x()) / s, (c.y() - r.y()) / s
        w, h = self._sizes[page]
        return unrotate_point(x, y, w, h, self.view_rotation)

    def visual_to_content(self, page: int, x: float, y: float) -> QPointF:
        w, h = self._sizes[page]
        vx, vy = rotate_point(x, y, w, h, self.view_rotation)
        r = self._rects[page]
        s = self._px_per_pt()
        return QPointF(r.x() + vx * s, r.y() + vy * s)

    def visual_rect_to_content(self, page: int, rect) -> QRectF:
        return QRectF(self._map_rect(page, tuple(rect)))

    def scale_px(self) -> float:
        """Pixel pro Punkt bei aktuellem Zoom."""
        return self._px_per_pt()

    # ---- Maus -----------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        if self.pan_mode or event.button() == Qt.MouseButton.MiddleButton:
            self._pan_start = (
                event.position().toPoint(),
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
            )
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if self.tool_handler is not None and event.button() == Qt.MouseButton.LeftButton:
            self.tool_handler.press(event)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pan_start is not None:
            start, hx, vy = self._pan_start
            d = event.position().toPoint() - start
            self.horizontalScrollBar().setValue(hx - d.x())
            self.verticalScrollBar().setValue(vy - d.y())
            return
        if self.tool_handler is not None:
            self.tool_handler.move(event)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._pan_start is not None:
            self._pan_start = None
            self.update_cursor()
            return
        if self.tool_handler is not None and event.button() == Qt.MouseButton.LeftButton:
            self.tool_handler.release(event)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self.tool_handler is not None and event.button() == Qt.MouseButton.LeftButton:
            self.tool_handler.double_click(event)
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        if self.tool_handler is not None and hasattr(self.tool_handler, "context_menu"):
            self.tool_handler.context_menu(QPointF(event.pos()), event.globalPos())
            return
        super().contextMenuEvent(event)

    def update_cursor(self) -> None:
        if self.pan_mode:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif self.tool_handler is not None:
            self.viewport().setCursor(self.tool_handler.cursor())
        else:
            self.viewport().unsetCursor()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.viewport().update()

    def shutdown(self) -> None:
        self.service.shutdown()
