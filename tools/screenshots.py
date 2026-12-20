"""Erzeugt die README-Screenshots in docs/screenshots (dunkles und helles Theme)."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"


def settle(app: QApplication, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def main() -> None:
    os.environ["BLATT_CONFIG_DIR"] = tempfile.mkdtemp(prefix="blatt-shot-")
    app = QApplication(sys.argv)
    from blatt.ui.main_window import MainWindow

    OUT.mkdir(parents=True, exist_ok=True)
    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    for name in ("dark", "light"):
        win.set_theme(name)
        settle(app, 0.3)
        win.grab().save(str(OUT / f"start-{name}.png"))
    win.open_paths([ROOT / "tests" / "fixtures" / "large.pdf"])
    tab = win.current_tab()
    tab.outline  # noqa: B018
    for name in ("dark", "light"):
        win.set_theme(name)
        settle(app, 1.5)
        win.grab().save(str(OUT / f"document-{name}.png"))
    tab.search.open_bar()
    tab.search.field.setText("Zeile 7")
    tab.search.start_search()
    win.set_theme("dark")
    settle(app, 1.5)
    win.grab().save(str(OUT / "search-dark.png"))
    for f in sorted(OUT.glob("*.png")):
        print(f)
    for t in win.document_tabs():
        t.session.dirty = False
    win.close()


if __name__ == "__main__":
    main()
