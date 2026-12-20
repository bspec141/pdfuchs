from __future__ import annotations

import subprocess
import sys
import uuid

from pdfuchs import app

CLIENT = """
import sys
from PySide6.QtCore import QCoreApplication
from pdfuchs import app
qapp = QCoreApplication([])
app._server_name = lambda: sys.argv[1]
ok = app.send_to_running_instance(sys.argv[2:])
sys.exit(0 if ok else 3)
"""


def test_pdf_args_ignores_flags(tmp_path):
    p = tmp_path / "x.pdf"
    assert app.pdf_args(["pdfuchs.exe", "--foo", str(p)]) == [str(p.resolve())]


def test_single_instance_handoff_from_second_process(qtbot, monkeypatch):
    """Eine zweite PDFuchs-Instanz (echter zweiter Prozess) übergibt ihre Dateien."""
    name = f"pdfuchs-test-{uuid.uuid4().hex}"
    monkeypatch.setattr(app, "_server_name", lambda: name)
    received: list[list[str]] = []
    server = app.start_server(received.append)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", CLIENT, name, "C:/a.pdf", "C:/b.pdf"],
        )
        qtbot.waitUntil(lambda: proc.poll() is not None, timeout=15000)
        assert proc.returncode == 0
        qtbot.waitUntil(lambda: bool(received), timeout=3000)
        assert received[0] == ["C:/a.pdf", "C:/b.pdf"]
    finally:
        server.close()


def test_no_running_instance(qtbot, monkeypatch):
    monkeypatch.setattr(app, "_server_name", lambda: f"pdfuchs-none-{uuid.uuid4().hex}")
    assert not app.send_to_running_instance(["C:/a.pdf"], timeout_ms=200)
