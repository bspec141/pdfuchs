"""Erzeugt die README-Screenshots in docs/screenshots (dunkles und helles Theme)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def main() -> None:
    os.environ["BLATT_CONFIG_DIR"] = tempfile.mkdtemp(prefix="blatt-shot-")
    app = QApplication(sys.argv)
    from blatt.ui.main_window import MainWindow

    OUT.mkdir(parents=True, exist_ok=True)
    win = MainWindow()
    win.resize(1200, 760)
    win.show()
    for name in ("dark", "light"):
        win.set_theme(name)
        app.processEvents()
        win.grab().save(str(OUT / f"start-{name}.png"))
        print(OUT / f"start-{name}.png")
    win.close()


if __name__ == "__main__":
    main()
