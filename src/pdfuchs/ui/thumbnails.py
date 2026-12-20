"""Seiten-Thumbnails links: lazy im Hintergrund gerendert, per Drag verschiebbar."""

from __future__ import annotations

import json
from collections import OrderedDict

from PySide6.QtCore import (
    QAbstractListModel,
    QMimeData,
    QModelIndex,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QImage, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QMenu, QStyle, QStyledItemDelegate

from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.render_service import RenderService
from pdfuchs.ui.theme import Theme

MIME = "application/x-pdfuchs-pages"
THUMB_W = 118
THUMB_H = 150
CELL = QSize(THUMB_W + 34, THUMB_H + 36)
CACHE = 300


class ThumbnailModel(QAbstractListModel):
    moveRequested = Signal(list, int)  # Seiten, Ziel (vor dieser Position)
    insertFilesRequested = Signal(list, int)  # Pfade, Position

    def __init__(self, session: DocumentSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.service = RenderService(session, self)
        self.service.rendered.connect(self._on_rendered)
        self._sizes: list[tuple[float, float]] = []
        self._cache: OrderedDict[int, QImage] = OrderedDict()
        self.dpr = 1.0
        self.reload()

    def reload(self) -> None:
        self.beginResetModel()
        with self.session.lock:
            doc = self.session.doc
            self._sizes = [(doc[i].rect.width, doc[i].rect.height) for i in range(doc.page_count)]
        self._cache.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._sizes)

    def _scale(self, row: int) -> float:
        w, h = self._sizes[row]
        return min(THUMB_W / w, THUMB_H / h) * self.dpr

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if role == Qt.ItemDataRole.DisplayRole:
            return str(row + 1)
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"Seite {row + 1}"
        if role == Qt.ItemDataRole.DecorationRole:
            img = self._cache.get(row)
            if img is None:
                self.service.request(row, self._scale(row))
            return img
        if role == Qt.ItemDataRole.SizeHintRole:
            return CELL
        if role == Qt.ItemDataRole.UserRole:
            return self._sizes[row]
        return None

    def _on_rendered(self, page: int, scale: float, rotation: int, revision: int, img: QImage):
        if revision != self.session.revision or page >= len(self._sizes):
            return
        img.setDevicePixelRatio(self.dpr)
        self._cache[page] = img
        self._cache.move_to_end(page)
        while len(self._cache) > CACHE:
            self._cache.popitem(last=False)
        idx = self.index(page)
        self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])

    # ---- Drag & Drop ----------------------------------------------------------

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        base = Qt.ItemFlag.ItemIsDropEnabled
        if index.isValid():
            return (
                base
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | (Qt.ItemFlag.ItemIsDragEnabled)
            )
        return base

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.MoveAction | Qt.DropAction.CopyAction

    def mimeTypes(self) -> list[str]:
        return [MIME, "text/uri-list"]

    def mimeData(self, indexes) -> QMimeData:
        rows = sorted({i.row() for i in indexes})
        md = QMimeData()
        md.setData(MIME, json.dumps(rows).encode())
        return md

    def canDropMimeData(self, data, action, row, column, parent) -> bool:
        if data.hasFormat(MIME):
            return True
        return any(u.toLocalFile().lower().endswith(".pdf") for u in data.urls())

    def dropMimeData(self, data: QMimeData, action, row: int, column: int, parent) -> bool:
        if row < 0:
            row = parent.row() if parent.isValid() else self.rowCount()
        if data.hasFormat(MIME):
            rows = json.loads(bytes(data.data(MIME)).decode())
            # Signal verzögert senden: das Modell wird dabei neu aufgebaut, und das darf
            # nicht mitten in der Drop-Verarbeitung der Ansicht passieren.
            QTimer.singleShot(0, lambda: self.moveRequested.emit(rows, row))
            return False
        files = [u.toLocalFile() for u in data.urls() if u.toLocalFile().lower().endswith(".pdf")]
        if files:
            QTimer.singleShot(0, lambda: self.insertFilesRequested.emit(files, row))
        return False

    def shutdown(self) -> None:
        self.service.shutdown()


class ThumbnailDelegate(QStyledItemDelegate):
    def __init__(self, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.current_page = 0

    def sizeHint(self, option, index) -> QSize:
        return CELL

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        t = self.theme
        painter.save()
        cell = option.rect
        w, h = index.data(Qt.ItemDataRole.UserRole)
        s = min(THUMB_W / w, THUMB_H / h)
        pw, ph = round(w * s), round(h * s)
        x = cell.x() + (cell.width() - pw) // 2
        y = cell.y() + 6 + (THUMB_H - ph) // 2
        page_rect = QRect(x, y, pw, ph)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            bg = QColor(t.accent)
            bg.setAlpha(45)
            painter.fillRect(cell.adjusted(4, 2, -4, -2), bg)
        painter.fillRect(page_rect.translated(0, 2), QColor(0, 0, 0, 70))
        painter.fillRect(page_rect, QColor("#FFFFFF"))
        img = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(img, QImage):
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(page_rect, img)
        is_current = index.row() == self.current_page
        if selected or is_current:
            painter.setPen(QPen(QColor(t.accent), 2 if selected else 1))
            painter.drawRect(page_rect.adjusted(-2, -2, 1, 1))
        painter.setPen(QColor(t.text if (selected or is_current) else t.muted))
        label = QRect(cell.x(), y + ph + 4, cell.width(), 20)
        painter.drawText(
            label,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            index.data(Qt.ItemDataRole.DisplayRole),
        )
        painter.restore()


class ThumbnailPanel(QListView):
    pageActivated = Signal(int)
    deleteRequested = Signal()

    def __init__(self, session: DocumentSession, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("thumbnails")
        self.thumb_model = ThumbnailModel(session, self)
        self.thumb_model.dpr = self.devicePixelRatioF()
        self.setModel(self.thumb_model)
        self.delegate = ThumbnailDelegate(theme, self)
        self.setItemDelegate(self.delegate)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragDropOverwriteMode(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(30)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self.clicked.connect(lambda idx: self.pageActivated.emit(idx.row()))
        self.verticalScrollBar().valueChanged.connect(self._update_wanted)
        self.context_actions: list = []
        self.setMinimumWidth(CELL.width() + 40)

    def selected_pages(self) -> list[int]:
        return sorted(i.row() for i in self.selectionModel().selectedIndexes())

    def select_pages(self, pages: list[int]) -> None:
        sm = self.selectionModel()
        sm.clearSelection()
        for p in pages:
            if 0 <= p < self.thumb_model.rowCount():
                sm.select(self.thumb_model.index(p), sm.SelectionFlag.Select)
        if pages:
            self.scrollTo(self.thumb_model.index(pages[0]))

    def set_current_page(self, page: int) -> None:
        if self.delegate.current_page == page:
            return
        self.delegate.current_page = page
        self.viewport().update()
        idx = self.thumb_model.index(page)
        if idx.isValid() and not self.viewport().rect().contains(self.visualRect(idx)):
            self.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)

    def reload(self) -> None:
        selected = self.selected_pages()
        self.thumb_model.reload()
        n = self.thumb_model.rowCount()
        self.select_pages([p for p in selected if p < n])

    def _update_wanted(self) -> None:
        top = self.indexAt(self.viewport().rect().topLeft())
        bottom = self.indexAt(self.viewport().rect().bottomLeft())
        first = top.row() if top.isValid() else 0
        last = bottom.row() if bottom.isValid() else self.thumb_model.rowCount() - 1
        self.thumb_model.service.set_wanted(set(range(max(0, first - 3), last + 4)))

    def paintEvent(self, event) -> None:
        self._update_wanted()
        super().paintEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.deleteRequested.emit()
            return
        super().keyPressEvent(event)
        if event.key() in (
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
            Qt.Key.Key_PageUp,
            Qt.Key.Key_PageDown,
        ):
            idx = self.currentIndex()
            if idx.isValid():
                self.pageActivated.emit(idx.row())

    def _context_menu(self, pos) -> None:
        idx = self.indexAt(pos)
        if idx.isValid() and idx.row() not in self.selected_pages():
            self.select_pages([idx.row()])
        menu = QMenu(self)
        for act in self.context_actions:
            if act is None:
                menu.addSeparator()
            else:
                menu.addAction(act)
        menu.exec(self.viewport().mapToGlobal(pos))

    def set_theme(self, theme: Theme) -> None:
        self.delegate.theme = theme
        self.viewport().update()

    def shutdown(self) -> None:
        self.thumb_model.shutdown()
