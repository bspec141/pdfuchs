"""Erzeugt die README-Screenshots in docs/screenshots (dunkles und helles Theme).

Aufruf: python tools/screenshots.py  (öffnet kurz ein Fenster; braucht echte Schriften)
"""

from __future__ import annotations

import os
import shutil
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


def sample_pdf(target: Path) -> None:
    """Beispieldokument mit Kommentaren, Stempel und Markierungen."""
    import pymupdf

    from pdfuchs.core import annotations as an
    from pdfuchs.core import security as sec

    shutil.copy(ROOT / "tests" / "fixtures" / "edit.pdf", target)
    doc = pymupdf.open(target)
    page = doc[0]
    style = an.Style(color=(1.0, 0.83, 0.25), author="PDFuchs")
    hits = sec.find_text_rects(page, "zuzüglich Mehrwertsteuer")
    an.add_text_markup(page, "Highlight", hits, style)
    an.add_note(
        page,
        (400, 125),
        "Bitte Preise bis Freitag bestätigen.",
        an.Style(color=(0.88, 0.51, 0.24), author="PDFuchs"),
    )
    stamp = an.render_text_stamp(an.TextStamp("GENEHMIGT", (0.1, 0.55, 0.2)))
    an.add_stamp_image(page, (320, 296, 480, 342), stamp, an.Style(author="PDFuchs"), "Genehmigt")
    an.add_shape(page, "Square", (66, 395, 306, 445), an.Style(color=(0.2, 0.5, 0.9), width=2))
    doc.saveIncr()
    doc.close()


def main() -> None:
    os.environ["PDFUCHS_CONFIG_DIR"] = tempfile.mkdtemp(prefix="pdfuchs-shot-")
    app = QApplication(sys.argv)
    from pdfuchs.ui.main_window import MainWindow

    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="pdfuchs-shot-doc-"))
    doc_path = work / "Angebot.pdf"
    sample_pdf(doc_path)

    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    for name in ("dark", "light"):
        win.set_theme(name)
        settle(app, 0.3)
        win.grab().save(str(OUT / f"start-{name}.png"))

    (tab,) = win.open_paths([doc_path])
    tab.view.set_zoom(1.25)
    tab.sidebar.setCurrentIndex(2)  # Kommentarliste
    for name in ("dark", "light"):
        win.set_theme(name)
        settle(app, 0.5)
        tab.view.go_to_page(0)
        settle(app, 1.0)
        win.grab().save(str(OUT / f"document-{name}.png"))

    # Text direkt bearbeiten
    win.set_theme("dark")
    tab.sidebar.setCurrentIndex(0)
    win.set_tool("edittext")
    tab.view.go_to_page(0)
    settle(app, 0.6)
    tab.tools._edittext_click(0, (100, 140), None)
    settle(app, 0.8)
    win.grab().save(str(OUT / "edit-text-dark.png"))
    if tab.tools.text_box is not None:
        tab.tools.text_box.finish(cancel=True)
    win.set_tool("select")

    # Formular ausfüllen: erkannte Kästchen, Editor genau im Feld
    form = work / "Anmeldung.pdf"
    shutil.copy(ROOT / "tests" / "fixtures" / "fill_form.pdf", form)
    (ftab,) = win.open_paths([form])
    ftab.view.set_zoom(1.25)
    settle(app, 0.6)
    win.set_tool("fill")
    ctl = ftab.tools
    for slot, value in zip(
        ctl.page_slots(0), ["Muster", "Anna", "Bahnhofstrasse 12"], strict=False
    ):
        ctl.open_slot(slot)
        ctl.field_editor.setText(value)
        ctl.field_editor.finish()
        settle(app, 0.2)
    ctl.open_slot(ctl.slot_at(0, (300, 236)))
    ctl.field_editor.setText("anna@example.ch")
    ftab.view.go_to_page(0)
    settle(app, 1.0)
    win.grab().save(str(OUT / "fill-dark.png"))
    ctl.field_editor.finish(cancel=True)
    win.set_tool("select")

    # Volltextsuche im grossen Dokument
    win.open_paths([ROOT / "tests" / "fixtures" / "large.pdf"])
    big = win.current_tab()
    big.search.open_bar()
    big.search.field.setText("Zeile 7")
    big.search.start_search()
    settle(app, 1.5)
    win.grab().save(str(OUT / "search-dark.png"))

    for f in sorted(OUT.glob("*.png")):
        print(f)
    for t in win.document_tabs():
        t.session.dirty = False
    win.close()


if __name__ == "__main__":
    main()
