"""Längere Arbeiten (Export, Komprimieren, Vergleich, Stapel) im Hintergrund mit Fortschritt."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QProgressDialog, QWidget

from pdfuchs.core.errors import FuchsError


class BackgroundTask(QObject):
    """Führt ``work(progress, cancelled)`` in einem Thread aus. ``progress(i, n, text="")``
    darf aus dem Thread aufgerufen werden; Ergebnisse kommen im Hauptthread an."""

    progressed = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, work: Callable, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._work = work
        self._cancel = threading.Event()
        self.thread: threading.Thread | None = None
        self.running = False

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        self._cancel.set()

    def start(self) -> None:
        self.running = True
        self.thread = threading.Thread(target=self._run, name="pdfuchs-task", daemon=True)
        self.thread.start()

    def wait(self, timeout: float | None = None) -> None:
        if self.thread is not None:
            self.thread.join(timeout)

    def _run(self) -> None:
        def progress(i: int, n: int, text: str = "") -> None:
            self.progressed.emit(i, n, text)

        try:
            result = self._work(progress, self._cancel.is_set)
        except FuchsError as exc:
            self.running = False
            self.failed.emit(exc)
            return
        except Exception as exc:  # nie die App abstürzen lassen
            self.running = False
            self.failed.emit(FuchsError("Die Verarbeitung ist fehlgeschlagen.", detail=str(exc)))
            return
        self.running = False
        self.succeeded.emit(result)


def run_with_progress(
    parent: QWidget,
    title: str,
    label: str,
    work: Callable,
    on_done: Callable[[object, bool], None],
    on_error: Callable[[FuchsError], None],
) -> BackgroundTask:
    """Startet ``work`` mit einem Fortschrittsdialog. ``on_done(result, cancelled)``."""
    task = BackgroundTask(work, parent)
    dlg = QProgressDialog(label, "Abbrechen", 0, 0, parent)
    dlg.setWindowTitle(title)
    dlg.setWindowModality(Qt.WindowModality.WindowModal)
    dlg.setMinimumDuration(300)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.canceled.connect(task.cancel)

    def progressed(i: int, n: int, text: str) -> None:
        dlg.setMaximum(max(n, 1))
        dlg.setValue(min(i, max(n, 1)))
        if text:
            dlg.setLabelText(text)

    def finish() -> bool:
        # Achtung: QProgressDialog.close() sendet "canceled" – vorher trennen
        was_cancelled = task.cancelled
        dlg.canceled.disconnect(task.cancel)
        dlg.close()
        dlg.deleteLater()
        return was_cancelled

    def done(result) -> None:
        on_done(result, finish())

    def failed(exc: FuchsError) -> None:
        finish()
        on_error(exc)

    task.progressed.connect(progressed)
    task.succeeded.connect(done)
    task.failed.connect(failed)
    parent._tasks = [t for t in getattr(parent, "_tasks", []) if t.running] + [task]
    task.start()
    return task
