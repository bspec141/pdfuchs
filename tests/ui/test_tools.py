from __future__ import annotations

import shutil

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog

from pdfuchs.core import annotations as an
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


@pytest.fixture
def tab(win, fixtures, tmp_path):
    p = tmp_path / "text.pdf"
    shutil.copy(fixtures / "text.pdf", p)
    (t,) = win.open_paths([p])
    t.view.set_zoom(1.0)
    t.view.go_to_page(0)
    return t


def vp(tab, x, y, page=0) -> QPoint:
    """Sichtbare Seitenkoordinate (Punkt) → Viewport-Pixel."""
    c = tab.view.visual_to_content(page, x, y)
    return QPoint(
        round(c.x() - tab.view.horizontalScrollBar().value()),
        round(c.y() - tab.view.verticalScrollBar().value()),
    )


def drag(tab, a, b, steps=6):
    w = tab.view.viewport()
    pa, pb = vp(tab, *a), vp(tab, *b)
    QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pa)
    for i in range(1, steps + 1):
        pt = pa + (pb - pa) * (i / steps)
        QTest.mouseMove(w, pt)
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pb)


def click(tab, a):
    QTest.mouseClick(
        tab.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(tab, *a)
    )


def kinds(tab):
    with tab.session.lock:
        return [i.kind for i in an.list_annotations(tab.session.doc)]


def test_highlight_by_dragging_over_text(win, tab):
    win.set_tool("highlight")
    assert tab.tools.tool == "highlight"
    drag(tab, (75, 125), (250, 125))
    assert kinds(tab) == ["Highlight"]
    with tab.session.lock:
        (info,) = an.list_annotations(tab.session.doc)
    assert info.content.startswith("PDFuchs Testdokument")
    assert info.author == win.settings.author
    assert tab.comments.count == 1
    win.act_undo.trigger()
    assert kinds(tab) == []


def test_underline_and_strikeout(win, tab):
    win.set_tool("underline")
    drag(tab, (75, 125), (200, 125))
    win.set_tool("strikeout")
    drag(tab, (75, 90), (150, 90))
    assert kinds(tab) == ["Underline", "StrikeOut"]


def test_shapes_lines_ink(win, tab):
    for tool, a, b in [
        ("rect", (100, 300), (200, 360)),
        ("circle", (250, 300), (350, 360)),
        ("line", (100, 400), (300, 420)),
        ("arrow", (100, 450), (300, 470)),
        ("ink", (100, 500), (300, 560)),
    ]:
        win.set_tool(tool)
        drag(tab, a, b)
    assert kinds(tab) == ["Square", "Circle", "Line", "Line", "Ink"]


def test_note(win, tab, monkeypatch):
    monkeypatch.setattr(
        QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("Bitte prüfen", True))
    )
    win.set_tool("note")
    click(tab, (400, 200))
    with tab.session.lock:
        (info,) = an.list_annotations(tab.session.doc)
    assert info.kind == "Text" and info.content == "Bitte prüfen"


def test_textbox_inline_editor(win, tab, qtbot):
    win.set_tool("textbox")
    drag(tab, (100, 300), (300, 340))
    editor = tab.tools.editor
    assert editor is not None and editor.isVisible()
    QTest.keyClicks(editor, "Hallo PDFuchs")
    QTest.keyClick(editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: kinds(tab) == ["FreeText"])
    with tab.session.lock:
        (info,) = an.list_annotations(tab.session.doc)
    assert info.content == "Hallo PDFuchs"


def test_textbox_escape_cancels(win, tab, qtbot):
    win.set_tool("textbox")
    click(tab, (100, 300))
    editor = tab.tools.editor
    QTest.keyClicks(editor, "weg")
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    qtbot.wait(50)
    assert kinds(tab) == []


def test_stamp(win, tab):
    win.set_tool("stamp")
    win.tool_ctx.stamp_index = 3  # Abgelehnt
    click(tab, (300, 400))
    with tab.session.lock:
        (info,) = an.list_annotations(tab.session.doc)
    assert info.kind == "Stamp" and info.content == "Abgelehnt"


def test_distance_and_area(win, tab):
    win.set_tool("distance")
    drag(tab, (72, 600), (72 + 144, 600))
    with tab.session.lock:
        infos = an.list_annotations(tab.session.doc)
    assert sorted(i.kind for i in infos) == ["FreeText", "Line"]
    line = next(i for i in infos if i.kind == "Line")
    assert "50,8 mm" in line.content
    assert tab.comments.count == 1  # Messung erscheint einmal
    win.set_tool("area")
    for pt in [(100, 650), (200, 650), (200, 750)]:
        click(tab, pt)
    QTest.mouseDClick(
        tab.view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        vp(tab, 100, 750),
    )
    assert "Polygon" in kinds(tab)


def test_select_move_delete(win, tab):
    win.set_tool("rect")
    drag(tab, (100, 300), (200, 360))
    win.set_tool("select")
    click(tab, (150, 330))
    sel = tab.tools.selected
    assert sel is not None and sel.kind == "Square"
    assert tab.right.currentWidget() is tab.annot_panel
    drag(tab, (150, 330), (250, 380))
    moved = tab.tools.selected
    assert moved.rect[0] == pytest.approx(sel.rect[0] + 100, abs=3)
    QTest.keyClick(tab.view, Qt.Key.Key_Delete)
    assert kinds(tab) == []
    win.act_undo.trigger()
    assert kinds(tab) == ["Square"]


def test_style_change_from_panel(win, tab):
    win.set_tool("rect")
    drag(tab, (100, 300), (200, 360))
    win.set_tool("select")
    click(tab, (150, 330))
    tab.annot_panel._color((0.0, 0.0, 1.0))
    with tab.session.lock:
        (info,) = an.list_annotations(tab.session.doc)
    assert info.color == pytest.approx((0, 0, 1))


def test_tool_style_persists(win, tab, qtbot):
    win.set_tool("ink")
    tab.annot_panel._color((0.0, 1.0, 0.0))
    win.save_tool_context()
    w2 = MainWindow(Settings())
    qtbot.addWidget(w2)
    assert w2.tool_ctx.style("ink").color == pytest.approx((0, 1, 0))


def test_copy_selected_text(win, tab):
    win.set_tool("select")
    drag(tab, (75, 125), (250, 125))
    assert tab.tools.selected_text.startswith("PDFuchs")
    assert win.act_copy.isEnabled()
    win.act_copy.trigger()
    assert QGuiApplication.clipboard().text().startswith("PDFuchs Testdokument")


def test_comment_list_click_selects(win, tab):
    win.set_tool("rect")
    drag(tab, (100, 300), (200, 360))
    item = tab.comments.tree.topLevelItem(0).child(0)
    tab.comments._clicked(item)
    assert tab.tools.tool == "select"
    assert tab.tools.selected is not None


def test_escape_returns_to_select(win, tab):
    win.set_tool("ink")
    QTest.keyClick(tab.view, Qt.Key.Key_Escape)
    assert tab.tools.tool == "select"
    assert win.tool_actions["select"].isChecked()


def test_rotated_page_annotation_lands_where_clicked(win, tab):
    tab.rotate_pages([0], 90)
    tab.view.go_to_page(0)
    win.set_tool("rect")
    drag(tab, (100, 100), (200, 160))  # sichtbare Koordinaten der gedrehten Seite
    with tab.session.lock:
        page = tab.session.doc[0]
        (info,) = an.page_annotations(page)
        vis = an.page_to_visual(page, info.rect)
    assert vis[0] == pytest.approx(100, abs=3) and vis[1] == pytest.approx(100, abs=3)
