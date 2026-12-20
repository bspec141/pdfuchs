from __future__ import annotations

import shutil

import pymupdf
import pytest
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog, QPrintPreviewWidget

from pdfuchs.core.printing import Scaling
from pdfuchs.ui import printing
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.printing import PrintOptions, paint_document
from pdfuchs.ui.settings import Settings


@pytest.fixture
def win(qtbot, monkeypatch):
    errors: list[str] = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, exc: errors.append(exc.user_message))
    w = MainWindow(Settings())
    w.errors = errors
    w.resize(1100, 760)
    w.show()
    qtbot.waitExposed(w)
    try:
        yield w
    finally:
        for tab in w.document_tabs():
            tab.session.dirty = False
        w.close()
        w.deleteLater()


def _open(win, fixtures, tmp_path, name):
    p = tmp_path / name
    shutil.copy(fixtures / name, p)
    (t,) = win.open_paths([p])
    return t


def _pdf_printer(path) -> QPrinter:
    pr = QPrinter(QPrinter.PrinterMode.HighResolution)
    pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    pr.setOutputFileName(str(path))
    pr.setResolution(150)
    return pr


def _ink(page) -> float:
    """Anteil nicht-weisser Pixel einer gedruckten Seite."""
    pix = page.get_pixmap(dpi=30)
    s = pix.samples
    dark = sum(1 for i in range(0, len(s), 3) if s[i] < 200)
    return dark / (pix.width * pix.height)


def test_print_action_in_file_menu_and_toolbar(win, fixtures, tmp_path):
    assert not win.act_print.isEnabled()
    file_menu = win.menuBar().actions()[0].menu()
    assert win.act_print in file_menu.actions()
    assert win.act_print_preview in file_menu.actions()
    assert win.act_print in win.toolbar.actions()
    assert win.act_print.shortcut().toString() == "Ctrl+P"
    _open(win, fixtures, tmp_path, "text.pdf")
    assert win.act_print.isEnabled() and win.act_print_preview.isEnabled()


def test_paint_document_prints_every_page_with_content(win, fixtures, tmp_path):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    out = tmp_path / "gedruckt.pdf"
    n = paint_document(_pdf_printer(out), tab.session, [0, 2], PrintOptions())
    assert n == 2
    with pymupdf.open(out) as doc:
        assert len(doc) == 2
        assert all(_ink(p) > 0.002 for p in doc)


def test_print_includes_filled_values_and_unsaved_changes(win, fixtures, tmp_path, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    # ungespeicherte Änderung: dicker schwarzer Balken über die halbe Seite
    tab.apply(
        "Balken",
        lambda doc: doc[0].draw_rect(pymupdf.Rect(0, 0, 595, 421), color=(0, 0, 0), fill=(0, 0, 0)),
    )
    assert tab.session.dirty
    out = tmp_path / "balken.pdf"
    paint_document(_pdf_printer(out), tab.session, [0], PrintOptions())
    with pymupdf.open(out) as doc:
        assert _ink(doc[0]) > 0.35


def test_print_without_annotations(win, fixtures, tmp_path):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    tab.apply(
        "Kasten",
        lambda doc: (
            doc[0].add_rect_annot(pymupdf.Rect(0, 0, 595, 842)).set_colors(fill=(0, 0, 0))
            or [a.update() for a in doc[0].annots()]
        ),
    )
    with_a, without = tmp_path / "mit.pdf", tmp_path / "ohne.pdf"
    paint_document(_pdf_printer(with_a), tab.session, [0], PrintOptions(annots=True))
    paint_document(_pdf_printer(without), tab.session, [0], PrintOptions(annots=False))
    with pymupdf.open(with_a) as a, pymupdf.open(without) as b:
        assert _ink(a[0]) > 0.8
        assert _ink(b[0]) < 0.2


def test_print_dialog_flow_page_range(win, fixtures, tmp_path, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "large.pdf")
    out = tmp_path / "bereich.pdf"

    def fake_exec(dlg):
        pr = dlg.printer()
        pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pr.setOutputFileName(str(out))
        pr.setResolution(100)
        pr.setPrintRange(QPrinter.PrintRange.PageRange)
        pr.setFromTo(3, 5)
        return QPrintDialog.DialogCode.Accepted

    monkeypatch.setattr(QPrintDialog, "exec", fake_exec)
    win.print_document()
    assert win.errors == []
    with pymupdf.open(out) as doc:
        assert len(doc) == 3
    assert "3 Seiten" in win.statusBar().currentMessage()
    assert tab.session.page_count == 600


def test_print_dialog_current_page_and_cancel(win, fixtures, tmp_path, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    tab.view.go_to_page(1)
    out = tmp_path / "aktuell.pdf"

    def fake_exec(dlg):
        pr = dlg.printer()
        pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pr.setOutputFileName(str(out))
        pr.setPrintRange(QPrinter.PrintRange.CurrentPage)
        return QPrintDialog.DialogCode.Accepted

    monkeypatch.setattr(QPrintDialog, "exec", fake_exec)
    win.print_document()
    with pymupdf.open(out) as doc:
        assert len(doc) == 1

    out.unlink()
    monkeypatch.setattr(QPrintDialog, "exec", lambda dlg: QPrintDialog.DialogCode.Rejected)
    win.print_document()
    assert not out.exists()


def test_print_commits_open_field_editor(win, fixtures, tmp_path, monkeypatch, qtbot):
    tab = _open(win, fixtures, tmp_path, "fill_form.pdf")
    win.set_tool("fill")
    ctl = tab.tools
    slot = ctl.page_slots(0)[0]
    ctl.open_slot(slot)
    ctl.field_editor.setText("Gedruckt")
    out = tmp_path / "feld.pdf"

    def fake_exec(dlg):
        pr = dlg.printer()
        pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pr.setOutputFileName(str(out))
        return QPrintDialog.DialogCode.Accepted

    monkeypatch.setattr(QPrintDialog, "exec", fake_exec)
    win.print_document()
    with tab.session.lock:
        values = [w.field_value for w in tab.session.doc[0].widgets()]
    assert "Gedruckt" in values


def test_preview_renders_all_pages(win, fixtures, tmp_path, qtbot, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    counted: list[int] = []

    def fake_exec(dlg):
        widget = dlg.findChild(QPrintPreviewWidget)
        widget.updatePreview()
        counted.append(widget.pageCount())
        return 0

    monkeypatch.setattr(QPrintPreviewDialog, "exec", fake_exec)
    win.print_preview()
    assert counted == [tab.session.page_count]
    assert win.errors == []


def test_settings_control_scaling(win, fixtures, tmp_path):
    win.settings.print_scaling = "actual"
    win.settings.print_annots = False
    win.settings.print_auto_rotate = False
    opts = win._print_options()
    assert opts == PrintOptions(Scaling.ACTUAL, False, False)


def test_printer_failure_is_reported(win, fixtures, tmp_path, monkeypatch):
    _open(win, fixtures, tmp_path, "text.pdf")

    def broken(*a, **k):
        raise RuntimeError("Treiber kaputt")

    monkeypatch.setattr(printing, "paint_document", broken)
    monkeypatch.setattr(QPrintDialog, "exec", lambda dlg: QPrintDialog.DialogCode.Accepted)
    win.print_document()
    assert win.errors == ["Drucken ist fehlgeschlagen."]
