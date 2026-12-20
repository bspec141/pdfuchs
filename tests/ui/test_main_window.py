from __future__ import annotations

import shutil

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.command_palette import CommandPalette, matches
from pdfuchs.ui.document_tab import DocumentTab
from pdfuchs.ui.icons import available_icons, render_svg
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.settings import Settings
from pdfuchs.ui.theme import DARK, LIGHT


@pytest.fixture
def win(qtbot, monkeypatch):
    errors: list[str] = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, exc: errors.append(exc.user_message))
    w = MainWindow(Settings())
    w.errors = errors
    # Bewusst nicht qtbot.addWidget: pytest-qt würde das Fenster schliessen, bevor wir die
    # Dirty-Flags zurücksetzen, und die Speichern-Rückfrage würde den Testlauf blockieren.
    w.resize(1200, 800)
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
def copy_pdf(fixtures, tmp_path):
    def _copy(name: str):
        target = tmp_path / name
        shutil.copy(fixtures / name, target)
        return target

    return _copy


def test_window_starts_dark_with_start_page(win):
    assert win.theme is DARK
    assert win.act_theme_dark.isChecked()
    assert DARK.bg in QApplication.instance().styleSheet()
    assert win.tabs.count() == 1 and win.tabs.tabText(0) == "Start"
    assert not win.act_save_as.isEnabled()
    assert not win.act_delete_pages.isEnabled()


def test_toggle_theme_persists(win, qtbot):
    win.toggle_theme()
    assert win.theme is LIGHT
    assert win.act_theme_light.isChecked()
    assert LIGHT.bg in QApplication.instance().styleSheet()
    assert Settings().theme == "light"
    win2 = MainWindow(Settings())
    qtbot.addWidget(win2)
    assert win2.theme is LIGHT


def test_invalid_theme_setting_falls_back_to_dark():
    s = Settings()
    s.theme = "neon"
    assert Settings().theme == "dark"


def test_all_icons_render(qtbot):
    names = available_icons()
    assert {"logo", "info", "open", "save", "search", "merge"} <= set(names)
    for name in names:
        pix = render_svg(name, 32, "#ffffff", "#E0823D")
        img = pix.toImage()
        opaque = sum(1 for x in range(32) for y in range(32) if img.pixelColor(x, y).alpha() > 0)
        assert opaque > 10, f"Icon {name} ist leer"


def test_open_file_creates_tab_and_recent(win, copy_pdf):
    p = copy_pdf("text.pdf")
    (tab,) = win.open_paths([p])
    assert isinstance(tab, DocumentTab)
    assert win.tabs.count() == 1  # Startseite verschwindet
    assert win.tabs.tabText(0) == "text.pdf"
    assert win.page_total.text() == " / 3"
    assert win.act_delete_pages.isEnabled()
    assert Settings().recent_files[0] == str(p.resolve())
    # Zweimal öffnen = derselbe Tab
    assert win.open_paths([p]) == [tab]
    assert win.tabs.count() == 1


def test_open_broken_file_shows_error_not_crash(win, fixtures):
    assert win.open_paths([fixtures / "broken.pdf", fixtures / "not_a_pdf.pdf"]) == []
    assert len(win.errors) == 2
    assert "Start" in win.tabs.tabText(0)


def test_open_missing_file_removed_from_recent(win, tmp_path):
    missing = tmp_path / "weg.pdf"
    win.settings.add_recent(missing)
    win.open_paths([missing])
    assert win.errors and "nicht gefunden" in win.errors[0]
    assert str(missing.resolve()) not in win.settings.recent_files


def test_open_encrypted_asks_password(win, copy_pdf, monkeypatch):
    answers = iter(["falsch", "geheim"])
    calls = []

    def fake_ask(parent, name, wrong=False):
        calls.append(wrong)
        return next(answers)

    monkeypatch.setattr("pdfuchs.ui.main_window.ask_password", fake_ask)
    (tab,) = win.open_paths([copy_pdf("encrypted.pdf")])
    assert calls == [False, True]
    assert tab.session.page_count == 1


def test_open_encrypted_cancel(win, copy_pdf, monkeypatch):
    monkeypatch.setattr("pdfuchs.ui.main_window.ask_password", lambda *a, **k: None)
    assert win.open_paths([copy_pdf("encrypted.pdf")]) == []


def test_delete_undo_redo_and_save(win, copy_pdf, monkeypatch):
    p = copy_pdf("text.pdf")
    (tab,) = win.open_paths([p])
    tab.thumbs.select_pages([0])
    win.act_delete_pages.trigger()
    assert tab.session.page_count == 2
    assert tab.thumbs.thumb_model.rowCount() == 2
    assert win.tabs.tabText(0).startswith("●")
    assert win.act_undo.isEnabled() and "löschen" in win.act_undo.text()
    win.act_undo.trigger()
    assert tab.session.page_count == 3
    win.act_redo.trigger()
    assert tab.session.page_count == 2
    win.act_save.trigger()
    assert not tab.session.dirty
    assert win.tabs.tabText(0) == "text.pdf"
    from pdfuchs.core.document import open_document

    d = open_document(p)
    assert d.page_count == 2
    d.close()


def test_delete_all_pages_shows_error(win, copy_pdf, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    tab.thumbs.select_pages([0, 1, 2])
    win.act_delete_pages.trigger()
    assert tab.session.page_count == 3
    assert win.errors and "mindestens eine Seite" in win.errors[0]


def test_rotate_pages_action(win, copy_pdf):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    tab.thumbs.select_pages([1])
    win.act_rotate_right.trigger()
    with tab.session.lock:
        assert tab.session.doc[1].rotation == 90
    assert tab.thumbs.selected_pages() == [1]


def test_thumbnail_drag_move(win, copy_pdf, qtbot):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    model = tab.thumbs.thumb_model
    md = model.mimeData([model.index(2)])
    model.dropMimeData(md, Qt.DropAction.MoveAction, 0, 0, model.index(-1))
    qtbot.waitUntil(lambda: tab.session.dirty)
    with tab.session.lock:
        first = tab.session.doc[0].get_text().splitlines()[0]
    assert first == "Seite 3"
    assert tab.thumbs.selected_pages() == [0]


def test_drop_pdf_on_thumbnails_inserts(win, copy_pdf, fixtures, qtbot):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    model = tab.thumbs.thumb_model
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(fixtures / "other.pdf"))])
    assert model.canDropMimeData(md, Qt.DropAction.CopyAction, 1, 0, model.index(-1))
    model.dropMimeData(md, Qt.DropAction.CopyAction, 1, 0, model.index(-1))
    qtbot.waitUntil(lambda: tab.session.page_count == 5)


def test_drop_pdf_on_window_opens(win, copy_pdf, qtbot):
    p = copy_pdf("other.pdf")
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(p))])
    ev = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        md,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    win.dropEvent(ev)
    qtbot.waitUntil(lambda: len(win.document_tabs()) == 1)


def test_multiple_tabs_and_close(win, copy_pdf):
    win.open_paths([copy_pdf("text.pdf"), copy_pdf("other.pdf")])
    assert len(win.document_tabs()) == 2
    win.close_current_tab()
    assert len(win.document_tabs()) == 1
    win.close_current_tab()
    assert win.tabs.tabText(0) == "Start"


def test_close_dirty_tab_cancel_keeps_it(win, copy_pdf, monkeypatch):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    tab.rotate_pages([0], 90)
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self, t: False)
    assert not win.close_tab(win.tabs.indexOf(tab))
    assert len(win.document_tabs()) == 1


def test_zoom_and_modes(win, copy_pdf):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    view = tab.view
    view.set_zoom(1.0)
    assert win.zoom_box.currentText() == "100 %"
    win.act_zoom_in.trigger()
    assert view.zoom == pytest.approx(1.1)
    win.act_fit_page.trigger()
    assert view.fit_mode == "page"
    r = view.page_rect(0)
    assert r.height() <= view.viewport().height()
    win.act_double.trigger()
    assert view.two_page
    assert view.page_rect(0).y() == view.page_rect(1).y()
    assert Settings().two_page
    win.act_single.trigger()
    assert not view.two_page


def test_view_rotation_swaps_page_shape(win, copy_pdf):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    tab.view.set_zoom(1.0)
    r0 = tab.view.page_rect(0)
    win.act_rotate_view_cw.trigger()
    r1 = tab.view.page_rect(0)
    assert (r1.width(), r1.height()) == (r0.height(), r0.width())
    assert not tab.session.dirty  # Ansicht drehen ändert das Dokument nicht


def test_go_to_page_field(win, copy_pdf, fixtures):
    (tab,) = win.open_paths([fixtures / "large.pdf"])
    win.page_field.setText("300")
    win.page_field.returnPressed.emit()
    assert tab.view.current_page == 299
    assert win.page_status.text() == "Seite 300 von 600"


def test_large_document_renders_lazily(win, fixtures, qtbot):
    (tab,) = win.open_paths([fixtures / "large.pdf"])
    tab.view.viewport().update()
    tab.thumbs.viewport().update()
    qtbot.waitUntil(lambda: len(tab.view._cache) >= 1, timeout=5000)
    qtbot.waitUntil(lambda: len(tab.thumbs.thumb_model._cache) >= 1, timeout=5000)
    qtbot.wait(500)
    assert max(tab.view._cache) < 10  # nur der Anfang, nicht alle 600 Seiten
    assert len(tab.thumbs.thumb_model._cache) < 40
    # Ans Ende springen rendert dort, ohne alles dazwischen
    tab.view.go_to_page(599)
    qtbot.waitUntil(lambda: 599 in tab.view._cache, timeout=5000)
    assert not any(100 < p < 590 for p in tab.view._cache)


def test_page_view_gets_most_of_the_width(win, fixtures):
    """Regression: lange Ordnerpfade im Eigenschaften-Panel dürfen die Ansicht nicht stauchen."""
    (tab,) = win.open_paths([fixtures / "large.pdf"])
    assert tab.view.viewport().width() > win.width() * 0.5
    assert tab.view.current_page == 0


def test_outline_navigation(win, fixtures):
    (tab,) = win.open_paths([fixtures / "large.pdf"])
    tree = tab.outline.tree
    assert tree.topLevelItemCount() == 12
    item = tree.topLevelItem(2)  # Kapitel 3 → Seite 101
    tab.outline._activated(item)
    assert tab.view.current_page == 100


def test_search_finds_and_highlights(win, fixtures, qtbot):
    (tab,) = win.open_paths([fixtures / "large.pdf"])
    win.act_find.trigger()
    assert tab.search.isVisible()
    tab.search.field.setText("Einhorn")
    tab.search.start_search()
    qtbot.waitUntil(lambda: tab.search.hit_count == 1 and not tab.search._running, timeout=10000)
    assert tab.search.active_hit[0] == 599
    assert tab.search.count.text() == "1 von 1"
    assert 599 in tab.view._highlights
    tab.search.close_bar()
    assert tab.view._highlights == {}


def test_search_no_hits(win, copy_pdf, qtbot):
    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    tab.search.open_bar()
    tab.search.field.setText("gibtsnichtxyz")
    tab.search.start_search()
    qtbot.waitUntil(lambda: tab.search.count.text() == "Keine Treffer", timeout=5000)


def test_extract_and_split(win, copy_pdf, tmp_path, monkeypatch):
    from pdfuchs.core import pages as page_ops

    (tab,) = win.open_paths([copy_pdf("text.pdf")])
    with tab.session.lock:
        page_ops.extract_pages(tab.session.doc, [0, 1], tmp_path / "a.pdf")
        parts = page_ops.split_pdf(tab.session.doc, [[0], [1, 2]], tmp_path, "s")
    assert (tmp_path / "a.pdf").exists() and len(parts) == 2


def test_command_palette_filters_and_runs(win, copy_pdf):
    win.open_paths([copy_pdf("text.pdf")])
    palette = CommandPalette(win._palette_actions, win)
    palette.field.setText("dreh rechts")
    labels = palette.visible_labels()
    assert any("Seiten nach rechts drehen" in label for label in labels)
    assert all("Theme" not in label for label in labels)
    palette.field.setText("Seiten nach rechts drehen")
    palette._run(palette.list.item(0))
    tab = win.current_tab()
    with tab.session.lock:
        assert tab.session.doc[0].rotation == 90


def test_palette_matches():
    assert matches("zoom gr", "Ansicht: Vergrössern Zoom")
    assert not matches("speichern", "Ansicht: Zoom")


def test_unexpected_error_is_fuchs_error():
    assert issubclass(FuchsError, Exception)
