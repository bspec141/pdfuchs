"""Einstiegspunkt der Anwendung (mit Einzelinstanz: weitere PDFs öffnen im laufenden Fenster)."""

from __future__ import annotations

import getpass
import json
import sys
import traceback
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QByteArray
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfuchs import APP_NAME, __version__
from pdfuchs.core.errors import FuchsError


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except OSError:
        user = "user"
    return f"pdfuchs-{user}"


def _install_excepthook() -> None:
    """Unerwartete Fehler anzeigen statt die Anwendung abstürzen zu lassen."""

    def hook(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc, tb))
        if sys.stderr:
            sys.stderr.write(details)
        if QApplication.instance() is None:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "")
        if isinstance(exc, FuchsError):
            box.setText(exc.user_message)
            if exc.detail:
                box.setDetailedText(exc.detail)
        else:
            box.setText("Es ist ein unerwarteter Fehler aufgetreten. PDFuchs läuft weiter.")
            box.setDetailedText(details)
        box.exec()

    sys.excepthook = hook


def pdf_args(argv: list[str]) -> list[str]:
    return [str(Path(a).resolve()) for a in argv[1:] if not a.startswith("-")]


def send_to_running_instance(files: list[str], timeout_ms: int = 5000) -> bool:
    """True, wenn bereits eine Instanz läuft und den Empfang der Dateien bestätigt hat.

    Protokoll: eine Zeile JSON (Liste von Pfaden) + ``\\n``, Antwort ``ok\\n``.
    """
    sock = QLocalSocket()
    sock.connectToServer(_server_name())
    if not sock.waitForConnected(min(timeout_ms, 500)):
        return False
    sock.write(QByteArray(json.dumps(files).encode("utf-8") + b"\n"))
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    reply = b""
    while b"\n" not in reply and sock.waitForReadyRead(timeout_ms):
        reply += bytes(sock.readAll())
    sock.disconnectFromServer()
    return reply.startswith(b"ok")


def start_server(on_files) -> QLocalServer:
    server = QLocalServer()
    QLocalServer.removeServer(_server_name())  # Reste einer abgestürzten Instanz
    server.listen(_server_name())

    def handle() -> None:
        while (conn := server.nextPendingConnection()) is not None:
            _serve(conn)

    def _serve(conn: QLocalSocket) -> None:
        buf = bytearray()

        def read() -> None:
            buf.extend(bytes(conn.readAll()))
            if b"\n" not in buf:
                return
            line = bytes(buf).split(b"\n", 1)[0]
            try:
                files = json.loads(line.decode("utf-8"))
            except ValueError:
                files = []
            conn.write(QByteArray(b"ok\n"))
            conn.flush()
            conn.disconnectFromServer()
            on_files([f for f in files if isinstance(f, str)] if isinstance(files, list) else [])

        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)
        read()

    server.newConnection.connect(handle)
    return server


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv
    if len(argv) >= 3 and argv[1] == "--selftest":
        from pdfuchs.selftest import run

        return run(Path(argv[2]))
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    _install_excepthook()

    files = pdf_args(argv)
    if send_to_running_instance(files):
        return 0

    from pdfuchs.ui.main_window import MainWindow

    window = MainWindow()

    def receive(paths: list[str]) -> None:
        window.raise_window()
        if paths:
            window.open_paths(paths)

    server = start_server(receive)
    window.show()
    if files:
        window.open_paths(files)
    code = app.exec()
    server.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
