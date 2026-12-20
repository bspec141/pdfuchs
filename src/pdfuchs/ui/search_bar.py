"""Suchleiste über der Seitenansicht; gesucht wird im Hintergrund, Seite für Seite."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton, QWidget

from pdfuchs.core.search import search_page
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.icons import icon
from pdfuchs.ui.theme import Theme


class _SearchSignals(QObject):
    pageHits = Signal(int, int, list)  # job, page, [rect, ...]
    finished = Signal(int)  # job


class _SearchTask(QRunnable):
    def __init__(
        self,
        session: DocumentSession,
        query: str,
        job: int,
        start: int,
        signals: _SearchSignals,
        cancel: threading.Event,
    ) -> None:
        super().__init__()
        self.session, self.query, self.job, self.start = session, query, job, start
        self.signals, self.cancel = signals, cancel

    def run(self) -> None:
        try:
            n = self.session.page_count
            for k in range(n):
                if self.cancel.is_set():
                    return
                p = (self.start + k) % n
                with self.session.lock:
                    if p >= self.session.doc.page_count:
                        continue
                    hits = search_page(self.session.doc[p], self.query)
                if hits:
                    self.signals.pageHits.emit(self.job, p, [h.rect for h in hits])
        finally:
            if not self.cancel.is_set():
                self.signals.finished.emit(self.job)


class SearchBar(QWidget):
    """Sendet ``highlightsChanged`` mit allen Treffern und dem aktiven Treffer."""

    highlightsChanged = Signal(object, object)
    closed = Signal()

    def __init__(self, session: DocumentSession, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("searchBar")
        self.session = session
        self.current_page_fn = lambda: 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.signals = _SearchSignals(self)
        self.signals.pageHits.connect(self._on_hits)
        self.signals.finished.connect(self._on_finished)
        self._job = 0
        self._cancel = threading.Event()
        self._hits: dict[int, list[tuple[float, float, float, float]]] = {}
        self._order: list[tuple[int, int]] = []  # (Seite, Index im Seiten-Array), sortiert
        self._active = -1
        self._running = False

        self.field = QLineEdit(placeholderText="Im Dokument suchen …")
        self.field.setClearButtonEnabled(True)
        self.field.setMinimumWidth(260)
        self.count = QLabel("")
        self.count.setObjectName("searchCount")
        self.btn_prev = QToolButton(toolTip="Vorheriger Treffer (Shift+Enter)")
        self.btn_next = QToolButton(toolTip="Nächster Treffer (Enter)")
        self.btn_close = QToolButton(toolTip="Suche schliessen (Esc)")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        layout.addWidget(self.field)
        layout.addWidget(self.btn_prev)
        layout.addWidget(self.btn_next)
        layout.addWidget(self.count)
        layout.addStretch(1)
        layout.addWidget(self.btn_close)

        self._debounce = QTimer(self, singleShot=True, interval=300)
        self._debounce.timeout.connect(self.start_search)
        self.field.textEdited.connect(lambda _t: self._debounce.start())
        self.field.returnPressed.connect(self._enter)
        self.btn_next.clicked.connect(self.next_hit)
        self.btn_prev.clicked.connect(self.prev_hit)
        self.btn_close.clicked.connect(self.close_bar)
        QShortcut(QKeySequence("Shift+Return"), self.field, self.prev_hit)
        QShortcut(QKeySequence("Escape"), self, self.close_bar)
        self.set_theme(theme)

    def set_theme(self, theme: Theme) -> None:
        self.btn_prev.setIcon(icon("chevron-up", theme.text))
        self.btn_next.setIcon(icon("chevron-down", theme.text))
        self.btn_close.setIcon(icon("close", theme.text))

    def open_bar(self) -> None:
        self.show()
        self.field.setFocus()
        self.field.selectAll()

    def close_bar(self) -> None:
        self.cancel()
        self._hits.clear()
        self._order.clear()
        self._active = -1
        self.count.setText("")
        self.highlightsChanged.emit({}, None)
        self.hide()
        self.closed.emit()

    def cancel(self) -> None:
        self._cancel.set()
        self._running = False

    def _enter(self) -> None:
        if self._debounce.isActive() or (not self._order and not self._running):
            self._debounce.stop()
            self.start_search()
        else:
            self.next_hit()

    def start_search(self) -> None:
        self.cancel()
        self._job += 1
        self._cancel = threading.Event()
        self._hits = {}
        self._order = []
        self._active = -1
        query = self.field.text().strip()
        if not query:
            self.count.setText("")
            self.highlightsChanged.emit({}, None)
            return
        self._running = True
        self.count.setText("Suche …")
        self.pool.start(
            _SearchTask(
                self.session, query, self._job, self.current_page_fn(), self.signals, self._cancel
            )
        )

    def wait_until_done(self, msecs: int = 10000) -> bool:
        return self.pool.waitForDone(msecs)

    def _rebuild_order(self) -> None:
        self._order = [(p, i) for p in sorted(self._hits) for i in range(len(self._hits[p]))]

    def _on_hits(self, job: int, page: int, rects: list) -> None:
        if job != self._job:
            return
        active_key = self._order[self._active] if self._active >= 0 else None
        self._hits[page] = [tuple(r) for r in rects]
        self._rebuild_order()
        if active_key is None:
            # Erster Treffer ab der aktuellen Seite wird sofort angesprungen
            self._active = self._order.index((page, 0))
        else:
            self._active = self._order.index(active_key)
        self._emit()

    def _on_finished(self, job: int) -> None:
        if job != self._job:
            return
        self._running = False
        if not self._order:
            self.count.setText("Keine Treffer")
        self._emit()

    @property
    def hit_count(self) -> int:
        return len(self._order)

    @property
    def active_hit(self) -> tuple[int, tuple[float, float, float, float]] | None:
        if self._active < 0 or self._active >= len(self._order):
            return None
        page, i = self._order[self._active]
        return page, self._hits[page][i]

    def _emit(self) -> None:
        if self._order:
            suffix = " …" if self._running else ""
            self.count.setText(f"{self._active + 1} von {len(self._order)}{suffix}")
        self.highlightsChanged.emit(dict(self._hits), self.active_hit)

    def next_hit(self) -> None:
        if self._order:
            self._active = (self._active + 1) % len(self._order)
            self._emit()

    def prev_hit(self) -> None:
        if self._order:
            self._active = (self._active - 1) % len(self._order)
            self._emit()

    def shutdown(self) -> None:
        self.cancel()
        self.pool.clear()
        self.pool.waitForDone(5000)
