"""Sucht beim Start im Hintergrund nach Updates und lädt sie herunter."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from pdfuchs import __version__
from pdfuchs.core.errors import FuchsError
from pdfuchs.core.update import (
    API_URL,
    UpdateInfo,
    check_for_update,
    cleanup_old_installers,
    download_update,
)


def is_installed_build() -> bool:
    """Nur die per Installer installierte Version aktualisiert sich selbst."""
    return bool(getattr(sys, "frozen", False))


def updates_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PDFuchs" / "updates"
    return base


class _Signals(QObject):
    checked = Signal(object)  # UpdateInfo | None
    progress = Signal(int, int)
    downloaded = Signal(object, str)  # UpdateInfo, Pfad
    failed = Signal(str, str)  # Meldung, Details


class _Job(QRunnable):
    def __init__(self, ctl: UpdateController, download: bool) -> None:
        super().__init__()
        self.ctl = ctl
        self.download = download

    def run(self) -> None:
        sig = self.ctl.signals
        try:
            info = check_for_update(__version__, self.ctl.api_url)
            sig.checked.emit(info)
            if info is None or not self.download:
                return
            path = download_update(
                info,
                self.ctl.target_dir,
                progress=lambda d, t: sig.progress.emit(d, t),
                cancelled=lambda: self.ctl.cancelled,
            )
            cleanup_old_installers(self.ctl.target_dir, keep=path.name)
            sig.downloaded.emit(info, str(path))
        except FuchsError as exc:
            sig.failed.emit(exc.user_message, exc.detail)
        except Exception as exc:  # Update-Probleme dürfen PDFuchs nie stören
            sig.failed.emit("Die Update-Suche ist fehlgeschlagen.", str(exc))


class UpdateController(QObject):
    def __init__(self, parent=None, api_url: str = API_URL, target_dir: Path | None = None):
        super().__init__(parent)
        self.api_url = api_url
        self.target_dir = target_dir or updates_dir()
        self.signals = _Signals(self)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.cancelled = False
        self.busy = False
        self.signals.checked.connect(self._done_if_none)
        self.signals.downloaded.connect(lambda *_: self._set_idle())
        self.signals.failed.connect(lambda *_: self._set_idle())

    def _set_idle(self) -> None:
        self.busy = False

    def _done_if_none(self, info: UpdateInfo | None) -> None:
        if info is None:
            self.busy = False

    def start(self, download: bool = True) -> bool:
        if self.busy:
            return False
        self.busy = True
        self.cancelled = False
        self.pool.start(_Job(self, download))
        return True

    def shutdown(self) -> None:
        self.cancelled = True
        self.pool.clear()
        self.pool.waitForDone(3000)


def launch_installer(path: Path) -> None:
    """Startet den Installer still; er startet PDFuchs danach selbst neu (/UPDATE=1)."""
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [
            str(path),
            "/SILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            "/UPDATE=1",
        ],
        creationflags=flags if sys.platform == "win32" else 0,
        close_fds=True,
    )
