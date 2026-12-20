"""Einstiegspunkt der Anwendung."""

from __future__ import annotations

import sys
import traceback
from types import TracebackType

from PySide6.QtWidgets import QApplication, QMessageBox

from blatt import APP_NAME, __version__
from blatt.core.errors import BlattError


def _install_excepthook() -> None:
    """Unerwartete Fehler anzeigen statt die Anwendung abstürzen zu lassen."""

    def hook(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc, tb))
        sys.stderr.write(details)
        if QApplication.instance() is None:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "")
        if isinstance(exc, BlattError):
            box.setText(exc.user_message)
            if exc.detail:
                box.setDetailedText(exc.detail)
        else:
            box.setText("Es ist ein unerwarteter Fehler aufgetreten. Blatt läuft weiter.")
            box.setDetailedText(details)
        box.exec()

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    _install_excepthook()

    from blatt.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
