from __future__ import annotations

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from pdfuchs.core import content as ct
from pdfuchs.core import forms
from pdfuchs.ui import document_dialogs
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.settings import Settings


@pytest.fixture
def win(qtbot, monkeypatch):
    errors: list[str] = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, exc: errors.append(exc.user_message))
    w = MainWindow(Settings())
    w.errors = errors
    w.resize(1300, 900)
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
    t.view.set_zoom(1.0)
    t.view.go_to_page(0)
    return t


@pytest.fixture
def tab(win, fixtures, tmp_path):
    return _open(win, fixtures, tmp_path, "edit.pdf")


def vp(tab, x, y, page=0) -> QPoint:
    c = tab.view.visual_to_content(page, x, y)
    return QPoint(
        round(c.x() - tab.view.horizontalScrollBar().value()),
        round(c.y() - tab.view.verticalScrollBar().value()),
    )


def click(tab, a, page=0):
    QTest.mouseClick(
        tab.view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        vp(tab, *a, page),
    )


def drag(tab, a, b):
    w = tab.view.viewport()
    pa, pb = vp(tab, *a), vp(tab, *b)
    QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pa)
    for i in range(1, 7):
        QTest.mouseMove(w, pa + (pb - pa) * (i / 6))
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pb)


def page_text(tab, page=0) -> str:
    with tab.session.lock:
        return tab.session.doc[page].get_text().replace("\xa0", " ")


def test_edit_existing_heading(win, tab):
    win.set_tool("edittext")
    assert tab.right.currentWidget() is tab.annot_panel
    click(tab, (100, 82))
    box = tab.tools.text_box
    assert box is not None and box.toPlainText() == "Angebot Nr. 42"
    assert tab.annot_panel.text_panel.isVisible()
    assert "Arial" in tab.annot_panel.text_panel.font_note.text()
    box.selectAll()
    QTest.keyClicks(box, "Offerte Nr. 43")
    QTest.keyClick(box, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    text = page_text(tab)
    assert "Offerte Nr. 43" in text and "Angebot Nr. 42" not in text
    assert tab.session.fonts_added
    win.act_undo.trigger()
    assert "Angebot Nr. 42" in page_text(tab)


def test_edit_paragraph_with_panel_size(win, tab):
    win.set_tool("edittext")
    click(tab, (100, 140))
    box = tab.tools.text_box
    assert box.toPlainText().startswith("Wir danken")
    panel = tab.annot_panel.text_panel
    panel.size.setValue(13)
    panel._size_changed()
    assert tab.tools.text_edit.size == 13
    assert tab.tools.text_box is box  # Panel-Änderung schliesst den Editor nicht
    panel.commit_btn.click()
    with tab.session.lock:
        from pdfuchs.core.text_edit import text_blocks

        blk = next(b for b in text_blocks(tab.session.doc[0]) if b.text.startswith("Wir"))
    assert blk.size == pytest.approx(13)


def test_new_text_click_outside_commits(win, tab):
    win.set_tool("edittext")
    click(tab, (300, 600))
    box = tab.tools.text_box
    assert box is not None and box.toPlainText() == ""
    QTest.keyClicks(box, "Neuer Hinweis")
    click(tab, (100, 760))  # Klick daneben übernimmt
    assert tab.tools.text_box is None
    assert "Neuer Hinweis" in page_text(tab)
    words = [w for w in tab.session.doc[0].get_text("words") if w[4] == "Neuer"]
    assert words and abs(words[0][0] - 300) < 3


def test_escape_cancels_text(win, tab):
    win.set_tool("edittext")
    click(tab, (100, 82))
    box = tab.tools.text_box
    QTest.keyClicks(box, "weg")
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert tab.tools.text_box is None
    assert "Angebot Nr. 42" in page_text(tab)
    assert not tab.session.can_undo


def test_save_commits_open_editor(win, tab, tmp_path):
    win.set_tool("edittext")
    click(tab, (300, 600))
    QTest.keyClicks(tab.tools.text_box, "Vor dem Speichern")
    assert win.save()
    with pymupdf.open(tab.session.path) as d:
        assert "Vor dem Speichern" in d[0].get_text()


def test_insert_image(win, tab, tmp_path, monkeypatch):
    img = tmp_path / "bild.png"
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, (0, 120, 255))
    pix.save(str(img))
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(img), ""))
    )
    win.set_tool("image")
    drag(tab, (100, 500), (200, 600))
    with tab.session.lock:
        imgs = ct.page_images(tab.session.doc[0])
    assert len(imgs) == 2


def test_replace_image_via_context_menu(win, tab, tmp_path, monkeypatch):
    img = tmp_path / "neu.png"
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 80), False)
    pix.set_rect(pix.irect, (0, 200, 0))
    pix.save(str(img))
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(img), ""))
    )
    win.set_tool("select")
    menu = tab.tools.build_context_menu(vp(tab, 340, 420).toPointF())
    labels = [a.text() for a in menu.actions() if a.text()]
    assert "Bild löschen" in labels
    next(a for a in menu.actions() if a.text().startswith("Bild ersetzen")).trigger()
    with tab.session.lock:
        (info,) = ct.page_images(tab.session.doc[0])
    assert info.width == 80


def test_insert_and_follow_link(win, tab, monkeypatch):
    monkeypatch.setattr(document_dialogs.LinkDialog, "exec", lambda self: True)
    monkeypatch.setattr(document_dialogs.LinkDialog, "result_target", lambda self: (None, 1))
    win.set_tool("link")
    drag(tab, (72, 600), (250, 620))
    with tab.session.lock:
        (ln,) = ct.page_links(tab.session.doc[0])
    assert ln.kind == "page" and ln.target == 1
    win.set_tool("select")
    click(tab, (150, 610))
    assert tab.view.current_page == 1


def test_external_link_asks_and_blocks_unsafe(win, tab, monkeypatch):
    opened = []
    monkeypatch.setattr(
        "pdfuchs.ui.edit_tools.QDesktopServices.openUrl", lambda url: opened.append(url.toString())
    )
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Open)
    )
    tab.tools.follow_link(ct.LinkInfo(0, 0, (0, 0, 1, 1), "uri", uri="https://pdfuchs.example"))
    assert opened == ["https://pdfuchs.example"]
    tab.tools.follow_link(ct.LinkInfo(0, 0, (0, 0, 1, 1), "uri", uri="file:///C:/x.exe"))
    assert opened == ["https://pdfuchs.example"]
    assert any("Sicherheitsgründen" in e for e in win.errors)


def test_create_and_fill_form_fields(win, tab, monkeypatch):
    win.set_tool("field_text")
    click(tab, (72, 600))
    f = tab.tools.selected_field
    assert f is not None and f.kind == "text" and f.name == "Text1"
    assert tab.annot_panel.field_panel.isVisible()
    tab.annot_panel.field_panel.name.setText("Vorname")
    tab.annot_panel.field_panel.name.editingFinished.emit()
    assert tab.tools.selected_field.name == "Vorname"
    win.set_tool("field_checkbox")
    click(tab, (72, 640))
    monkeypatch.setattr(
        QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("Rot\nBlau", True))
    )
    win.set_tool("field_combobox")
    click(tab, (72, 670))
    with tab.session.lock:
        kinds = [(x.name, x.kind) for x in forms.list_fields(tab.session.doc)]
    assert kinds == [
        ("Vorname", "text"),
        ("Kontrollkaestchen1", "checkbox"),
        ("Auswahl1", "combobox"),
    ]
    # Ausfüllen mit dem Auswahl-Werkzeug
    win.set_tool("select")
    click(tab, (100, 610))
    ed = tab.tools.field_editor
    assert ed is not None
    QTest.keyClicks(ed, "Anna")
    QTest.keyClick(ed, Qt.Key.Key_Return)
    click(tab, (78, 646))  # Checkbox
    monkeypatch.setattr(type(tab.tools), "choose_option", lambda self, f, pos: f.options[1])
    click(tab, (100, 680))  # Auswahlliste → "Blau"
    with tab.session.lock:
        by = {x.name: x for x in forms.list_fields(tab.session.doc)}
    assert by["Vorname"].value == "Anna"
    assert by["Kontrollkaestchen1"].checked
    assert by["Auswahl1"].value == "Blau"
    # Löschen mit Entf im Formular-Werkzeug
    win.set_tool("field_text")
    click(tab, (100, 610))
    QTest.keyClick(tab.view, Qt.Key.Key_Delete)
    with tab.session.lock:
        assert "Vorname" not in {x.name for x in forms.list_fields(tab.session.doc)}


def test_radio_group_via_tool(win, tab, monkeypatch):
    answers = iter([("Farbe", True), ("Farbe", True)])
    values = iter([("Rot", True), ("Grün", True)])
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: next(answers)))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: next(values)))
    win.set_tool("field_radio")
    click(tab, (72, 600))
    click(tab, (120, 600))
    win.set_tool("select")
    click(tab, (127, 607))
    with tab.session.lock:
        radios = [x for x in forms.list_fields(tab.session.doc) if x.kind == "radio"]
    assert [r.checked for r in radios] == [False, True]


def test_header_footer_and_watermark_dialogs(win, tab, monkeypatch):
    monkeypatch.setattr(document_dialogs.HeaderFooterDialog, "exec", lambda self: True)
    win.header_footer("numbers")
    assert "Seite 1 von 2" in page_text(tab) and "Seite 2 von 2" in page_text(tab, 1)
    monkeypatch.setattr(document_dialogs.WatermarkDialog, "exec", lambda self: True)
    win.add_watermark()
    assert "VERTRAULICH" in page_text(tab)
    win.act_undo.trigger()
    assert "VERTRAULICH" not in page_text(tab)


def test_flatten_form(win, tab, monkeypatch):
    win.set_tool("field_text")
    click(tab, (72, 600))
    monkeypatch.setattr(document_dialogs.FlattenDialog, "exec", lambda self: True)
    win.flatten_form()
    with tab.session.lock:
        assert forms.list_fields(tab.session.doc) == []


def test_hover_highlights_block(win, tab):
    win.set_tool("edittext")
    QTest.mouseMove(tab.view.viewport(), vp(tab, 100, 82))
    assert tab.tools._hover_block is not None
    assert tab.view.viewport().cursor().shape() == Qt.CursorShape.IBeamCursor
