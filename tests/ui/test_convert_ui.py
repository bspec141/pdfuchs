from __future__ import annotations

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QFileDialog, QMessageBox

from pdfuchs.ui import convert_dialogs as cd
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.settings import Settings


@pytest.fixture
def win(qtbot, monkeypatch):
    errors: list[str] = []
    infos: list[str] = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, exc: errors.append(exc.user_message))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: infos.append(a[2]))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: infos.append(self.text()) or 0)
    w = MainWindow(Settings())
    w.errors, w.infos = errors, infos
    w.resize(1200, 800)
    w.show()
    qtbot.waitExposed(w)
    try:
        yield w
    finally:
        for t in w._tasks if hasattr(w, "_tasks") else []:
            t.cancel()
            t.wait(30)
        for tab in w.document_tabs():
            tab.session.dirty = False
        w.close()
        w.deleteLater()


def _open(win, fixtures, tmp_path, name):
    p = tmp_path / name
    shutil.copy(fixtures / name, p)
    (t,) = win.open_paths([p])
    return t


def _wait(qtbot, win):
    qtbot.waitUntil(lambda: not any(t.running for t in getattr(win, "_tasks", [])), timeout=60000)
    qtbot.wait(50)  # Ergebnis-Signal verarbeiten


def test_export_images(win, fixtures, tmp_path, monkeypatch, qtbot):
    _open(win, fixtures, tmp_path, "edit.pdf")
    out = tmp_path / "bilder"

    def fake(self):
        self.fmt.setCurrentIndex(self.fmt.findData("jpg"))
        self.dpi.setValue(50)
        self.folder.edit.setText(str(out))
        return True

    monkeypatch.setattr(cd.ExportImagesDialog, "exec", fake)
    win.act_export_images.trigger()
    _wait(qtbot, win)
    assert not win.errors, win.errors
    assert sorted(p.name for p in out.iterdir()) == ["edit_1.jpg", "edit_2.jpg"]
    assert any("2 Bilder gespeichert" in m for m in win.infos)


def test_export_images_validation_reprompts(win, fixtures, tmp_path, monkeypatch, qtbot):
    _open(win, fixtures, tmp_path, "edit.pdf")
    calls = []
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    def fake(self):
        calls.append(1)
        if len(calls) == 1:
            self.base.setText("ungültig?")
            return True
        return False

    monkeypatch.setattr(cd.ExportImagesDialog, "exec", fake)
    win.act_export_images.trigger()
    assert len(calls) == 2 and "Dateinamen" in warnings[0]


def test_images_to_pdf_opens_new_tab(win, tmp_path, monkeypatch, qtbot):
    imgs = []
    for i, color in enumerate((40, 200)):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 80), False)
        pix.clear_with(color)
        p = tmp_path / f"bild{i}.png"
        pix.save(p)
        imgs.append(p)
    monkeypatch.setattr(cd.ImagesToPdfDialog, "exec", lambda self: True)
    win.images_to_pdf(imgs)
    _wait(qtbot, win)
    assert not win.errors, win.errors
    tab = win.current_tab()
    assert tab.session.page_count == 2 and tab.session.dirty and tab.session.path is None
    assert tab.session.display_name == "Bilder.pdf"


def test_drop_images_starts_conversion(win, tmp_path, monkeypatch):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    p = tmp_path / "foto.jpg"
    pix.save(p)
    got = []
    monkeypatch.setattr(type(win), "images_to_pdf", lambda self, files=None: got.append(files))
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(p))])
    ev = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        md,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    win.dropEvent(ev)
    from PySide6.QtWidgets import QApplication

    for _ in range(5):
        QApplication.processEvents()
    assert got and got[0][0].name == "foto.jpg"


def test_export_text(win, fixtures, tmp_path, monkeypatch, qtbot):
    _open(win, fixtures, tmp_path, "edit.pdf")
    target = tmp_path / "text.txt"
    monkeypatch.setattr(cd.ExportTextDialog, "exec", lambda self: True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    win.act_export_text.trigger()
    _wait(qtbot, win)
    assert not win.errors, win.errors
    assert "Angebot Nr. 42" in target.read_text(encoding="utf-8-sig")


def test_compress_current_document(win, fixtures, tmp_path, monkeypatch, qtbot):
    tab = _open(win, fixtures, tmp_path, "edit.pdf")
    target = tmp_path / "klein.pdf"

    def fake(self):
        self.radios["low"].setChecked(True)
        return True

    monkeypatch.setattr(cd.CompressDialog, "exec", fake)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    win.act_compress.trigger()
    _wait(qtbot, win)
    assert not win.errors, win.errors
    assert target.exists() and pymupdf.open(target).page_count == 2
    assert any("Gespeichert:" in m for m in win.infos)
    # gleiche Datei wie das Original wird abgelehnt
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tab.session.path), ""))
    win.act_compress.trigger()
    assert any("anderen Dateinamen" in e for e in win.errors)


def test_compare_creates_report_tab(win, fixtures, tmp_path, monkeypatch, qtbot):
    a = tmp_path / "alt.pdf"
    b = tmp_path / "neu.pdf"
    shutil.copy(fixtures / "compare_a.pdf", a)
    shutil.copy(fixtures / "compare_b.pdf", b)

    def fake(self):
        self.a.edit.setText(str(a))
        self.b.edit.setText(str(b))
        return True

    monkeypatch.setattr(cd.CompareDialog, "exec", fake)
    win.act_compare.trigger()
    _wait(qtbot, win)
    assert not win.errors, win.errors
    tab = win.current_tab()
    assert tab.session.display_name.startswith("Vergleich alt")
    assert tab.session.page_count == 3
    with tab.session.lock:
        assert "1950" in tab.session.doc[0].get_text()


def test_batch_from_dialog(win, fixtures, tmp_path, monkeypatch, qtbot):
    src = tmp_path / "ein"
    src.mkdir()
    shutil.copy(fixtures / "text.pdf", src / "a.pdf")
    shutil.copy(fixtures / "broken.pdf", src / "b.pdf")
    out = tmp_path / "aus"

    def fake(self):
        self.source.edit.setText(str(src))
        self.target.edit.setText(str(out))
        self.do_wm.setChecked(True)
        self.wm_text.setText("KOPIE")
        return True

    shown = {}
    monkeypatch.setattr(cd.BatchDialog, "exec", fake)
    monkeypatch.setattr(
        cd.BatchReportDialog,
        "exec",
        lambda self: shown.setdefault("rows", self.tree.topLevelItemCount()),
    )
    win.act_batch.trigger()
    _wait(qtbot, win)
    assert not win.errors, win.errors
    assert "KOPIE" in pymupdf.open(out / "a.pdf")[0].get_text()
    assert shown["rows"] == 2


def test_batch_dialog_validation(qtbot, tmp_path, monkeypatch):
    dlg = cd.BatchDialog(str(tmp_path))
    qtbot.addWidget(dlg)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    dlg.accept()  # kein Arbeitsschritt
    assert "Arbeitsschritt" in warnings[-1]
    dlg.do_compress.setChecked(True)
    dlg.target.edit.setText(str(tmp_path))
    dlg.accept()
    assert "Namenszusatz" in warnings[-1]


def test_tools_menu_complete(win):
    labels = [a.text() for a in win.tools_menu.actions() if a.text()]
    for expected in (
        "PDF &komprimieren …",
        "PDFs &vergleichen …",
        "&Stapelverarbeitung …",
        "Bilder zu &PDF …",
    ):
        assert expected in labels
