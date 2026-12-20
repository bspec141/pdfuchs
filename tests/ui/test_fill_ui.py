"""Werkzeug „Ausfüllen“: Felder erkennen, genau platziert hineinschreiben, Tab weiter."""

from __future__ import annotations

import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from pdfuchs.ui.fill_tools import BoxLineEdit
from pdfuchs.ui.main_window import MainWindow, greeting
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


@pytest.fixture
def form_tab(win, fixtures, tmp_path, qtbot):
    p = tmp_path / "anmeldung.pdf"
    shutil.copy(fixtures / "fill_form.pdf", p)
    (t,) = win.open_paths([p])
    t.view.set_zoom(1.25)
    t.view.go_to_page(0)
    qtbot.wait(50)
    return t


def vp_rect(tab, slot):
    v = tab.view
    r = v.visual_rect_to_content(slot.page, slot.visual)
    r.translate(-v.horizontalScrollBar().value(), -v.verticalScrollBar().value())
    return r


def widgets(tab):
    with tab.session.lock:
        return {w.field_name: w.field_value for w in tab.session.doc[0].widgets()}


def test_offer_bar_appears_for_flat_forms(form_tab, qtbot, win):
    qtbot.waitUntil(form_tab.info_bar.isVisible, timeout=2000)
    assert "Ausfüllen" in form_tab.info_bar.label.text()
    form_tab.info_bar.button.click()
    assert form_tab.tools.tool == "fill"
    assert win.tool_actions["fill"].isChecked()


def test_no_offer_bar_for_normal_documents(win, fixtures, tmp_path, qtbot):
    p = tmp_path / "text.pdf"
    shutil.copy(fixtures / "text.pdf", p)
    (t,) = win.open_paths([p])
    qtbot.wait(300)
    assert not t.info_bar.isVisible()


def test_editor_sits_exactly_on_the_box(win, form_tab, qtbot):
    win.set_tool("fill")
    ctl = form_tab.tools
    slot = ctl.page_slots(0)[0]
    ctl.open_slot(slot)
    ed = ctl.field_editor
    assert isinstance(ed, BoxLineEdit)
    r = vp_rect(form_tab, slot)
    g = ed.geometry()
    assert abs(g.left() - r.left()) <= 2 and abs(g.top() - r.top()) <= 2
    assert abs(g.width() - r.width()) <= 3 and abs(g.height() - r.height()) <= 3
    ed.setText("Müller")
    ed.finish()
    assert widgets(form_tab) == {"Text1": "Müller"}
    assert form_tab.session.dirty


def test_click_opens_editor_and_tab_moves_on(win, form_tab, qtbot):
    win.set_tool("fill")
    ctl = form_tab.tools
    first = ctl.page_slots(0)[0]
    r = vp_rect(form_tab, first)
    QTest.mouseClick(
        form_tab.view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        r.center().toPoint(),
    )
    ed = ctl.field_editor
    assert ed is not None
    QTest.keyClicks(ed, "Meier")
    QTest.keyClick(ed, Qt.Key.Key_Tab)
    qtbot.waitUntil(lambda: ctl.field_editor is not None and ctl.field_editor is not ed)
    second = ctl.field_editor
    QTest.keyClicks(second, "Hans")
    QTest.keyClick(second, Qt.Key.Key_Return)  # Enter springt ebenfalls weiter
    qtbot.waitUntil(lambda: ctl.field_editor is not None and ctl.field_editor is not second)
    QTest.keyClick(ctl.field_editor, Qt.Key.Key_Escape)  # verwerfen
    assert widgets(form_tab) == {"Text1": "Meier", "Text2": "Hans"}
    # Shift+Tab nach dem Ausfüllen: zurück zum vorigen Feld (jetzt ein Formularfeld)
    ctl.open_slot(ctl.slot_at(0, (300, 142)))
    QTest.keyClick(ctl.field_editor, Qt.Key.Key_Backtab)
    qtbot.waitUntil(lambda: ctl.field_editor is not None and ctl.field_editor.text() == "Meier")


def test_checkbox_click_and_space(win, form_tab, qtbot):
    win.set_tool("fill")
    ctl = form_tab.tools
    ja = ctl.slot_at(0, (165, 267))
    assert ja.area.kind == "checkbox"
    ctl.open_slot(ja)
    assert any(v not in ("Off", False, "") for v in widgets(form_tab).values())
    # Tab auf „Nein“, Leertaste kreuzt an
    form_tab.view.setFocus()
    QTest.keyClick(form_tab.view, Qt.Key.Key_Tab)
    qtbot.waitUntil(lambda: ctl._active_slot is not None and ctl._active_slot.visual[0] > 230)
    QTest.keyClick(form_tab.view, Qt.Key.Key_Space)
    assert len(widgets(form_tab)) == 2


def test_comb_editor_limits_length(win, form_tab):
    win.set_tool("fill")
    ctl = form_tab.tools
    comb = next(s for s in ctl.page_slots(0) if s.area is not None and s.area.kind == "comb")
    ctl.open_slot(comb)
    ed = ctl.field_editor
    assert ed.maxLength() == 8
    ed.setText("0102199012")
    assert ed.text() == "01021990"
    ed.finish()
    assert "01021990" in widgets(form_tab).values()


def test_free_click_writes_text_where_clicked(win, form_tab, qtbot):
    win.set_tool("fill")
    ctl = form_tab.tools
    ctl._fill_click(0, (320.0, 560.0))
    box = ctl.text_box
    assert box is not None
    box.setPlainText("Hier")
    box.finish()
    with form_tab.session.lock:
        words = [w for w in form_tab.session.doc[0].get_text("words") if w[4] == "Hier"]
    (w,) = words
    assert w[0] == pytest.approx(320, abs=1.0)
    assert (w[1] + w[3]) / 2 == pytest.approx(560, abs=2.0)


def test_select_tool_click_on_box_fills(win, form_tab):
    ctl = form_tab.tools
    assert ctl.tool == "select"
    assert ctl._select_press_extra(0, (300, 142)) is True
    assert isinstance(ctl.field_editor, BoxLineEdit)
    ctl.field_editor.finish(cancel=True)


def test_editor_follows_scrolling(win, form_tab, qtbot):
    win.set_tool("fill")
    ctl = form_tab.tools
    ctl.open_slot(ctl.slot_at(0, (150, 590)))
    ed = ctl.field_editor
    before = ed.pos()
    bar = form_tab.view.verticalScrollBar()
    bar.setValue(bar.value() + 40)
    assert ed.pos().y() == before.y() - 40
    assert ctl.field_editor is ed  # bleibt offen


def test_closing_with_open_editor_keeps_text(win, form_tab, monkeypatch):
    win.set_tool("fill")
    ctl = form_tab.tools
    ctl.open_slot(ctl.slot_at(0, (300, 110)))
    ctl.field_editor.setText("Noch offen")
    form_tab.session.dirty = False
    from PySide6.QtWidgets import QMessageBox

    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(1) or 0)
    win._confirm_discard(form_tab)
    assert asked  # offene Eingabe zählt als Änderung: PDFuchs fragt nach dem Speichern
    assert widgets(form_tab) == {"Text1": "Noch offen"}


def test_edittext_ignores_empty_space_inside_text_blocks(win, form_tab):
    """Ein Klick ins leere Kästchen zwischen Beschriftungen öffnet keinen fremden Absatz."""
    ctl = form_tab.tools
    multi = [(b, r, lines) for b, r, lines in ctl.page_blocks(0) if len(lines) > 1]
    assert multi
    for b, r, lines in multi:
        for x in range(int(r[0]) + 1, int(r[2]), 4):
            for y in range(int(r[1]) + 1, int(r[3]), 2):
                on_line = any(
                    lr[0] - 2 <= x <= lr[2] + 2 and lr[1] - 2 <= y <= lr[3] + 2 for lr in lines
                )
                hit = ctl.block_at_visual(0, (x, y))
                assert (hit is not None) == on_line or hit[0] is not b


def test_greeting_by_time_of_day():
    assert greeting(8) == "Guten Morgen."
    assert greeting(12) == "Mahlzeit."
    assert greeting(15) == "Schönen Nachmittag."
    assert greeting(20) == "Guten Abend."
    assert greeting(2).startswith("Noch wach")


def test_start_page_wordmark_uses_accent(win):
    text = win.start_page.wordmark.text()
    assert text.startswith("PD") and "Fuchs</span>" in text and win.theme.accent in text
