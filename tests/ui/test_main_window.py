from __future__ import annotations

from PySide6.QtWidgets import QApplication

from blatt.ui.icons import available_icons, render_svg
from blatt.ui.main_window import MainWindow
from blatt.ui.settings import Settings
from blatt.ui.theme import DARK, LIGHT


def test_window_starts_dark_by_default(qtbot):
    win = MainWindow(Settings())
    qtbot.addWidget(win)
    assert win.theme is DARK
    assert win.act_theme_dark.isChecked()
    assert DARK.bg in QApplication.instance().styleSheet()


def test_toggle_theme_persists(qtbot):
    win = MainWindow(Settings())
    qtbot.addWidget(win)
    win.toggle_theme()
    assert win.theme is LIGHT
    assert win.act_theme_light.isChecked()
    assert LIGHT.bg in QApplication.instance().styleSheet()
    assert Settings().theme == "light"

    win2 = MainWindow(Settings())
    qtbot.addWidget(win2)
    assert win2.theme is LIGHT


def test_invalid_theme_setting_falls_back_to_dark(qtbot):
    s = Settings()
    s.theme = "neon"
    assert Settings().theme == "dark"


def test_all_icons_render(qtbot):
    names = available_icons()
    assert {"logo", "info", "theme-dark", "theme-light"} <= set(names)
    for name in names:
        pix = render_svg(name, 32, "#ffffff", "#E0823D")
        assert not pix.isNull()
        img = pix.toImage()
        opaque = sum(1 for x in range(32) for y in range(32) if img.pixelColor(x, y).alpha() > 0)
        assert opaque > 10, f"Icon {name} ist leer"


def test_start_tab_present(qtbot):
    win = MainWindow(Settings())
    qtbot.addWidget(win)
    assert win.tabs.count() == 1
    assert win.tabs.tabText(0) == "Start"
