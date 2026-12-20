from __future__ import annotations

import shutil

import pytest

from pdfuchs.ui import settings_dialog as sdlg
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.settings import Settings


@pytest.fixture
def win(qtbot):
    w = MainWindow(Settings())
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


def test_settings_dialog_applies_values(win, monkeypatch, fixtures, tmp_path):
    def fake(self):
        self.theme.setCurrentIndex(self.theme.findData("light"))
        self.zoom.setCurrentIndex(self.zoom.findData("100"))
        self.two_page.setChecked(True)
        self.props.setChecked(False)
        self.author.setText("Erika Muster")
        self.auto_update.setChecked(False)
        return True

    monkeypatch.setattr(sdlg.SettingsDialog, "exec", fake)
    win.act_settings.trigger()
    s = win.settings
    assert win.theme.name == "light" and s.theme == "light"
    assert s.default_zoom == "100" and s.two_page and not s.show_properties
    assert s.author == "Erika Muster" and win.tool_ctx.author == "Erika Muster"
    assert not s.auto_update and not win.act_auto_update.isChecked()
    assert win.act_double.isChecked()
    # Standard-Zoom wirkt beim Öffnen
    p = tmp_path / "t.pdf"
    shutil.copy(fixtures / "text.pdf", p)
    (tab,) = win.open_paths([p])
    assert tab.view.zoom == pytest.approx(1.0) and tab.view.fit_mode is None
    assert not tab.right.isVisible()


def test_settings_dialog_cancel_changes_nothing(win, monkeypatch):
    before = win.settings.theme

    def fake(self):
        self.theme.setCurrentIndex(self.theme.findData("light" if before == "dark" else "dark"))
        return False

    monkeypatch.setattr(sdlg.SettingsDialog, "exec", fake)
    win.show_settings()
    assert win.settings.theme == before


def test_settings_dialog_clear_recent(qtbot, fixtures):
    s = Settings()
    s.add_recent(fixtures / "text.pdf")
    dlg = sdlg.SettingsDialog(s)
    qtbot.addWidget(dlg)
    assert dlg.clear_recent.isEnabled()
    dlg.clear_recent.click()
    assert s.recent_files == [] and not dlg.clear_recent.isEnabled()
    assert dlg.values()["ocr_language"]


def test_settings_persist_new_keys():
    s = Settings()
    s.default_zoom = "page"
    s.ocr_language = "deu"
    s.default_zoom = "unsinn"
    again = Settings()
    assert again.default_zoom == "width" and again.ocr_language == "deu"
