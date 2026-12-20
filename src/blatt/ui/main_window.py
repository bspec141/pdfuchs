from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from blatt import APP_NAME, __version__
from blatt.ui.about_dialog import AboutDialog
from blatt.ui.icons import icon, render_svg
from blatt.ui.settings import Settings
from blatt.ui.theme import Theme, apply_theme, get_theme


class StartPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("startPage")
        self.logo = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        wordmark = QLabel(APP_NAME, objectName="wordmark", alignment=Qt.AlignmentFlag.AlignCenter)
        tagline = QLabel(
            "Freier PDF-Editor – ohne Paywall, ohne Wasserzeichen, ohne Telemetrie",
            objectName="tagline",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        version = QLabel(
            f"Version {__version__}", objectName="version", alignment=Qt.AlignmentFlag.AlignCenter
        )
        layout = QVBoxLayout(self)
        layout.addStretch(3)
        layout.addWidget(self.logo)
        layout.addSpacing(10)
        layout.addWidget(wordmark)
        layout.addWidget(tagline)
        layout.addSpacing(6)
        layout.addWidget(version)
        layout.addStretch(4)

    def apply_theme(self, theme: Theme) -> None:
        self.logo.setPixmap(render_svg("logo", 112, theme.text, theme.accent))


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or Settings()
        self.theme = get_theme(self.settings.theme)
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(720, 480)

        self.tabs = QTabWidget(documentMode=True)
        self.tabs.setMovable(True)
        self.start_page = StartPage()
        self.tabs.addTab(self.start_page, "Start")
        self.setCentralWidget(self.tabs)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self.statusBar().showMessage("Bereit")

        geometry = self.settings.window_geometry()
        if geometry:
            self.restoreGeometry(geometry)
        self.set_theme(self.theme.name)

    # ---- Aufbau ---------------------------------------------------------------

    def _build_actions(self) -> None:
        self.act_quit = QAction("&Beenden", self)
        self.act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_quit.triggered.connect(self.close)

        self.act_theme_dark = QAction("&Dunkles Theme", self, checkable=True)
        self.act_theme_light = QAction("&Helles Theme", self, checkable=True)
        group = QActionGroup(self)
        group.setExclusive(True)
        for act in (self.act_theme_dark, self.act_theme_light):
            group.addAction(act)
        self.act_theme_dark.triggered.connect(lambda: self.set_theme("dark"))
        self.act_theme_light.triggered.connect(lambda: self.set_theme("light"))

        self.act_toggle_theme = QAction("Theme wechseln", self)
        self.act_toggle_theme.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.act_toggle_theme.triggered.connect(self.toggle_theme)

        self.act_about = QAction("Ü&ber Blatt", self)
        self.act_about.triggered.connect(self.show_about)

    def _build_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&Datei")
        file_menu.addAction(self.act_quit)

        view_menu = bar.addMenu("&Ansicht")
        view_menu.addAction(self.act_theme_dark)
        view_menu.addAction(self.act_theme_light)
        view_menu.addSeparator()
        view_menu.addAction(self.act_toggle_theme)

        help_menu = bar.addMenu("&Hilfe")
        help_menu.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Werkzeuge", objectName="mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(self.act_toggle_theme)
        tb.addAction(self.act_about)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.toolbar = tb

    # ---- Theme ----------------------------------------------------------------

    def set_theme(self, name: str) -> None:
        self.theme = get_theme(name)
        self.settings.theme = self.theme.name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self.theme)
        t = self.theme
        # Der Knopf zeigt jeweils das Ziel-Theme.
        target = "theme-light" if t.name == "dark" else "theme-dark"
        self.act_toggle_theme.setIcon(icon(target, t.text))
        self.act_toggle_theme.setToolTip(
            "Helles Theme (Ctrl+Shift+T)" if t.name == "dark" else "Dunkles Theme (Ctrl+Shift+T)"
        )
        self.act_about.setIcon(icon("info", t.text))
        self.act_about.setToolTip("Über Blatt")
        self.act_theme_dark.setChecked(t.name == "dark")
        self.act_theme_light.setChecked(t.name == "light")
        self.setWindowIcon(icon("logo", t.text, accent=t.accent))
        self.start_page.apply_theme(t)

    def toggle_theme(self) -> None:
        self.set_theme("light" if self.theme.name == "dark" else "dark")

    def show_about(self) -> None:
        AboutDialog(self.theme, self).exec()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings.set_window_geometry(bytes(self.saveGeometry()))
        super().closeEvent(event)
