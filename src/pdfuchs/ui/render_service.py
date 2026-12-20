"""Rendert Seiten in einem Hintergrund-Thread und meldet fertige Bilder per Signal."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from pdfuchs.core.render import render_page
from pdfuchs.core.session import DocumentSession


class _Task(QRunnable):
    def __init__(self, service: RenderService, key: tuple[int, float, int, int]) -> None:
        super().__init__()
        self.service = service
        self.key = key
        self.setAutoDelete(True)

    def run(self) -> None:
        svc = self.service
        page, scale, rotation, revision = self.key
        try:
            if svc.closed or page not in svc.wanted:
                return
            with svc.session.lock:
                if svc.closed or revision != svc.session.revision:
                    return
                if page >= svc.session.doc.page_count:
                    return
                result = render_page(svc.session.doc, page, scale, rotation)
            img = QImage(
                result.samples,
                result.width,
                result.height,
                result.stride,
                QImage.Format.Format_RGB888,
            ).copy()
            if not svc.closed:
                svc.rendered.emit(page, scale, rotation, revision, img)
        except Exception as exc:  # Eine kaputte Seite darf die Anzeige nicht abstürzen lassen
            if not svc.closed:
                svc.failed.emit(page, revision, str(exc))
        finally:
            with svc.pending_lock:
                svc.pending.discard(self.key)


class RenderService(QObject):
    """Ein Dienst pro Ansicht (Hauptansicht, Thumbnails), je ein eigener Thread."""

    rendered = Signal(int, float, int, int, QImage)  # page, scale, rotation, revision, image
    failed = Signal(int, int, str)  # page, revision, message

    def __init__(self, session: DocumentSession, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.pending: set[tuple[int, float, int, int]] = set()
        self.pending_lock = threading.Lock()
        self.wanted: frozenset[int] = frozenset()
        self.closed = False

    def set_wanted(self, pages: set[int]) -> None:
        self.wanted = frozenset(pages)

    def request(self, page: int, scale: float, rotation: int = 0) -> None:
        key = (page, round(scale, 4), rotation % 360, self.session.revision)
        with self.pending_lock:
            if key in self.pending:
                return
            self.pending.add(key)
        self.pool.start(_Task(self, key))

    def shutdown(self) -> None:
        self.closed = True
        self.pool.clear()
        self.pool.waitForDone(5000)
