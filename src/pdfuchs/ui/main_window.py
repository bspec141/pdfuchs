from __future__ import annotations

import random
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QIntValidator,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfuchs import APP_NAME, __version__
from pdfuchs.core import content as content_ops
from pdfuchs.core import convert as convert_ops
from pdfuchs.core import forms as form_ops
from pdfuchs.core import pages as page_ops
from pdfuchs.core.errors import FuchsError, PasswordRequiredError, WrongPasswordError
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.about_dialog import AboutDialog
from pdfuchs.ui.command_palette import CommandPalette
from pdfuchs.ui.convert_actions import ConvertActionsMixin
from pdfuchs.ui.default_app import open_default_app_settings
from pdfuchs.ui.dialogs import (
    PDF_FILTER,
    CropDialog,
    MergeDialog,
    PageRangeDialog,
    SplitDialog,
    ask_insert_position,
    ask_password,
)
from pdfuchs.ui.document_dialogs import FlattenDialog, HeaderFooterDialog, WatermarkDialog
from pdfuchs.ui.document_tab import DocumentTab
from pdfuchs.ui.icons import icon, render_svg
from pdfuchs.ui.page_view import ZOOM_STEPS
from pdfuchs.ui.printing import PrintActionsMixin
from pdfuchs.ui.security_actions import SecurityActionsMixin
from pdfuchs.ui.settings import Settings, take_migration_notice
from pdfuchs.ui.theme import Theme, apply_theme, get_theme
from pdfuchs.ui.tools import TOOLS, context_from_dict, context_to_dict
from pdfuchs.ui.updater import UpdateController, is_installed_build, launch_installer

TIPS = [
    "Schlau wie ein Fuchs: Ctrl+K findet jeden Befehl, ohne Menüs zu durchsuchen.",
    "Fuchs-Trick: Taste F, und PDFuchs zeigt dir alle Stellen zum Ausfüllen.",
    "Tipp: Formular bekommen? Werkzeug „Ausfüllen“ (F), in ein Kästchen klicken, tippen – "
    "Tab springt zum nächsten.",
    "Tipp: Mit „Text bearbeiten“ (T) auf einen Absatz klicken und einfach drauflos ändern.",
    "Tipp: Ctrl+K öffnet die Befehlspalette – Befehl antippen, Enter, fertig.",
    "Tipp: Fotos ins Fenster ziehen – PDFuchs macht ein PDF daraus.",
    "Tipp: Schwärzen entfernt Inhalte wirklich, nicht nur mit einem schwarzen Balken.",
    "Tipp: Seiten in der Seitenleiste per Drag & Drop umsortieren.",
    "Tipp: Gescanntes PDF? Ctrl+Shift+O macht den Text durchsuchbar.",
    "Tipp: Ctrl+Z nimmt alles zurück – bis zum Schliessen des Dokuments.",
]


def greeting(hour: int | None = None) -> str:
    """Kleine Begrüssung je nach Tageszeit."""
    h = datetime.now().hour if hour is None else hour
    if 5 <= h < 11:
        return "Guten Morgen."
    if 11 <= h < 14:
        return "Mahlzeit."
    if 14 <= h < 18:
        return "Schönen Nachmittag."
    if 18 <= h < 23:
        return "Guten Abend."
    return "Noch wach? Dann los."


class StartPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("startPage")
        self.logo = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.greeting = QLabel(greeting(), objectName="greeting")
        self.greeting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wordmark = QLabel(objectName="wordmark", alignment=Qt.AlignmentFlag.AlignCenter)
        self.wordmark.setTextFormat(Qt.TextFormat.RichText)
        tagline = QLabel(
            "PDFs lesen, ausfüllen, bearbeiten. Frei – ohne Abo, ohne Wasserzeichen, "
            "ohne Datensammelei.",
            objectName="tagline",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.tip = QLabel(random.choice(TIPS), objectName="tip")
        self.tip.setWordWrap(True)
        self.tip.setFixedWidth(540)
        self.open_button = QPushButton("PDF öffnen …")
        self.open_button.setObjectName("primaryButton")
        self.open_button.setDefault(True)
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        hint = QLabel(
            "oder Dateien hierher ziehen",
            objectName="tagline",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.recent_title = QLabel("Zuletzt geöffnet", objectName="sectionTitle")
        self.recent = QListWidget()
        self.recent.setObjectName("recentList")
        self.recent.setMaximumWidth(560)
        self.recent.setMinimumHeight(120)
        self.recent.setCursor(Qt.CursorShape.PointingHandCursor)
        version = QLabel(
            f"Version {__version__}", objectName="version", alignment=Qt.AlignmentFlag.AlignCenter
        )

        center = QVBoxLayout()
        center.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        center.addWidget(self.logo)
        center.addSpacing(4)
        center.addWidget(self.greeting)
        center.addWidget(self.wordmark)
        center.addWidget(tagline)
        center.addSpacing(18)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(self.open_button)
        btn_row.addStretch(1)
        center.addLayout(btn_row)
        center.addWidget(hint)
        center.addSpacing(22)
        center.addWidget(self.recent_title, alignment=Qt.AlignmentFlag.AlignHCenter)
        center.addWidget(self.recent, alignment=Qt.AlignmentFlag.AlignHCenter)
        center.addSpacing(18)
        center.addWidget(self.tip, alignment=Qt.AlignmentFlag.AlignHCenter)

        layout = QVBoxLayout(self)
        layout.addStretch(2)
        layout.addLayout(center)
        layout.addStretch(3)
        layout.addWidget(version)

    def set_recent(self, files: list[str]) -> None:
        self.recent.clear()
        for f in files:
            p = Path(f)
            item = QListWidgetItem(f"{p.name}    —    {p.parent}")
            item.setToolTip(f)
            item.setData(Qt.ItemDataRole.UserRole, f)
            self.recent.addItem(item)
        has = bool(files)
        self.recent_title.setVisible(has)
        self.recent.setVisible(has)
        self.recent.setFixedHeight(min(8, max(1, len(files))) * 30 + 8)

    def apply_theme(self, theme: Theme) -> None:
        self.logo.setPixmap(render_svg("logo", 96, theme.text, theme.accent))
        # Markenzeichen: „PD“ schlicht, der „Fuchs“ in Rot
        self.wordmark.setText(f'PD<span style="color:{theme.accent}">Fuchs</span>')

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.greeting.setText(greeting())


class MainWindow(SecurityActionsMixin, ConvertActionsMixin, PrintActionsMixin, QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or Settings()
        self.theme = get_theme(self.settings.theme)
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)
        self.setMinimumSize(800, 520)
        self.setAcceptDrops(True)

        self.tabs = QTabWidget(documentMode=True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.start_page = StartPage()
        self.start_page.open_button.clicked.connect(self.open_dialog)
        self.start_page.recent.itemActivated.connect(
            lambda it: self.open_paths([it.data(Qt.ItemDataRole.UserRole)])
        )
        self.start_page.recent.itemClicked.connect(
            lambda it: self.open_paths([it.data(Qt.ItemDataRole.UserRole)])
        )
        self.setCentralWidget(self.tabs)

        self.tool_ctx = context_from_dict(
            self.settings.get_json("tools/context"), self.settings.author
        )
        self._icon_actions: list[tuple[QAction, str]] = []
        self._palette_actions: list[tuple[str, QAction]] = []
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self.page_status = QLabel()
        self.statusBar().addPermanentWidget(self.page_status)
        self.statusBar().showMessage("Bereit, wenn du es bist.", 4000)

        self._show_start_page()
        geometry = self.settings.window_geometry()
        if geometry:
            self.restoreGeometry(geometry)
        self.set_theme(self.theme.name)
        self._update_actions()

        self.updater = UpdateController(self)
        self.updater.signals.checked.connect(self._on_update_checked)
        self.updater.signals.progress.connect(self._on_update_progress)
        self.updater.signals.downloaded.connect(self._on_update_downloaded)
        self.updater.signals.failed.connect(self._on_update_failed)
        self._manual_update = False
        if self.settings.auto_update and is_installed_build():
            QTimer.singleShot(4000, lambda: self.updater.start(download=True))
        if take_migration_notice():
            QTimer.singleShot(600, self, self._show_rename_notice)

    # ---- Aktionen -------------------------------------------------------------

    def _action(
        self,
        group: str,
        text: str,
        slot: Callable,
        shortcut: str | QKeySequence.StandardKey | None = None,
        icon_name: str | None = None,
        tip: str | None = None,
        checkable: bool = False,
    ) -> QAction:
        act = QAction(text, self, checkable=checkable)
        if shortcut is not None:
            act.setShortcut(QKeySequence(shortcut))
        if checkable:
            act.toggled.connect(slot)
        else:
            act.triggered.connect(lambda _checked=False: slot())
        tip = tip or text.replace("&", "").replace("…", "").strip()
        sc = act.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        act.setToolTip(f"{tip} ({sc})" if sc else tip)
        if icon_name:
            self._icon_actions.append((act, icon_name))
        self._palette_actions.append((group, act))
        self.addAction(act)  # Tastenkürzel auch ohne sichtbares Menü
        return act

    def _build_actions(self) -> None:
        A = self._action
        # Datei
        self.act_open = A(
            "Datei", "Ö&ffnen …", self.open_dialog, QKeySequence.StandardKey.Open, "open"
        )
        self.act_save = A("Datei", "&Speichern", self.save, QKeySequence.StandardKey.Save, "save")
        self.act_save_as = A("Datei", "Speichern &unter …", self.save_as, "Ctrl+Shift+S")
        self.act_close_tab = A("Datei", "Tab s&chliessen", self.close_current_tab, "Ctrl+W")
        self.act_print = A(
            "Datei", "&Drucken …", self.print_document, QKeySequence.StandardKey.Print, "print"
        )
        self.act_print_preview = A("Datei", "Druck&vorschau …", self.print_preview, "Ctrl+Shift+P")
        self.act_default_app = A(
            "Datei", "Als Standard-PDF-App festlegen …", self.make_default_app, None, "default-app"
        )
        self.act_clear_recent = A("Datei", "Liste leeren", self.clear_recent)
        self.act_quit = A("Datei", "&Beenden", self.close, "Ctrl+Q")
        self.act_settings = A("Datei", "&Einstellungen …", self.show_settings, "Ctrl+,", "settings")
        # Bearbeiten
        self.act_undo = A(
            "Bearbeiten", "&Rückgängig", self.undo, QKeySequence.StandardKey.Undo, "undo"
        )
        self.act_redo = A("Bearbeiten", "&Wiederholen", self.redo, "Ctrl+Y", "redo")
        self.act_find = A(
            "Bearbeiten", "&Suchen …", self.find, QKeySequence.StandardKey.Find, "search"
        )
        self.act_palette = A(
            "Bearbeiten", "&Befehlspalette …", self.show_palette, "Ctrl+K", "command"
        )
        # Ansicht
        self.act_zoom_in = A(
            "Ansicht",
            "Ver&grössern",
            lambda: self._view_do("zoom_in"),
            QKeySequence.StandardKey.ZoomIn,
            "zoom-in",
        )
        self.act_zoom_out = A(
            "Ansicht",
            "Ver&kleinern",
            lambda: self._view_do("zoom_out"),
            QKeySequence.StandardKey.ZoomOut,
            "zoom-out",
        )
        self.act_zoom_100 = A(
            "Ansicht", "Originalgrösse (100 %)", lambda: self._view_do("set_zoom", 1.0), "Ctrl+0"
        )
        self.act_fit_width = A(
            "Ansicht",
            "Seiten&breite",
            lambda: self._view_do("set_fit", "width"),
            "Ctrl+2",
            "fit-width",
        )
        self.act_fit_page = A(
            "Ansicht",
            "&Ganze Seite",
            lambda: self._view_do("set_fit", "page"),
            "Ctrl+1",
            "fit-page",
        )
        self.act_single = A(
            "Ansicht",
            "&Einzelseite",
            lambda on: on and self._set_two_page(False),
            None,
            "single-page",
            checkable=True,
        )
        self.act_double = A(
            "Ansicht",
            "&Doppelseite",
            lambda on: on and self._set_two_page(True),
            None,
            "two-page",
            checkable=True,
        )
        mode = QActionGroup(self)
        mode.addAction(self.act_single)
        mode.addAction(self.act_double)
        (self.act_double if self.settings.two_page else self.act_single).setChecked(True)
        self.act_rotate_view_cw = A(
            "Ansicht",
            "Ansicht nach rechts drehen",
            lambda: self._view_do("rotate_view", 90),
            "Ctrl+Alt+Right",
            "rotate-cw",
        )
        self.act_rotate_view_ccw = A(
            "Ansicht",
            "Ansicht nach links drehen",
            lambda: self._view_do("rotate_view", -90),
            "Ctrl+Alt+Left",
        )
        self.act_sidebar = A(
            "Ansicht", "Seiten&leiste", self._toggle_sidebar, "F4", "sidebar-left", checkable=True
        )
        self.act_props = A(
            "Ansicht", "&Eigenschaften", self._toggle_props, "F6", "sidebar-right", checkable=True
        )
        self.act_sidebar.setChecked(self.settings.show_sidebar)
        self.act_props.setChecked(self.settings.show_properties)
        self.act_theme_dark = A(
            "Ansicht", "&Dunkles Theme", lambda on: on and self.set_theme("dark"), checkable=True
        )
        self.act_theme_light = A(
            "Ansicht", "&Helles Theme", lambda on: on and self.set_theme("light"), checkable=True
        )
        tg = QActionGroup(self)
        tg.addAction(self.act_theme_dark)
        tg.addAction(self.act_theme_light)
        self.act_toggle_theme = A("Ansicht", "Theme wechseln", self.toggle_theme, "Ctrl+Shift+T")
        # Seiten
        self.act_goto = A("Seiten", "Gehe zu Seite …", self.goto_page, "Ctrl+G", "goto")
        self.act_first = A("Seiten", "Erste Seite", lambda: self._view_do("go_to_page", 0))
        self.act_last = A("Seiten", "Letzte Seite", lambda: self._view_do("go_to_page", 10**9))
        self.act_insert_blank = A(
            "Seiten", "&Leere Seite einfügen", self.insert_blank, None, "page-add"
        )
        self.act_insert_file = A(
            "Seiten",
            "Seiten aus &Datei einfügen …",
            self.insert_from_file,
            "Ctrl+Shift+I",
            "page-import",
        )
        self.act_delete_pages = A("Seiten", "Seiten l&öschen", self.delete_pages, None, "delete")
        self.act_rotate_left = A(
            "Seiten",
            "Seiten nach &links drehen",
            lambda: self.rotate_pages(-90),
            "Ctrl+Shift+L",
            "rotate-ccw",
        )
        self.act_rotate_right = A(
            "Seiten",
            "Seiten nach &rechts drehen",
            lambda: self.rotate_pages(90),
            "Ctrl+Shift+R",
            "rotate-cw",
        )
        self.act_extract = A("Seiten", "Seiten e&xtrahieren …", self.extract_pages, None, "extract")
        self.act_crop = A("Seiten", "Seiten &zuschneiden …", self.crop_pages, None, "crop")
        # Werkzeuge
        self.act_merge = A("Werkzeuge", "PDFs &zusammenführen …", self.merge_pdfs, None, "merge")
        self.act_split = A("Werkzeuge", "PDF &teilen …", self.split_pdf, None, "split")
        self.act_export_images = A(
            "Werkzeuge",
            "Als &Bilder exportieren (PNG/JPG/TIFF) …",
            self.export_images,
            None,
            "export-image",
        )
        self.act_export_text = A("Werkzeuge", "Als &Text exportieren …", self.export_text)
        self.act_images_to_pdf = A(
            "Werkzeuge", "Bilder zu &PDF …", lambda: self.images_to_pdf(), None, "image-to-pdf"
        )
        self.act_compress = A(
            "Werkzeuge", "PDF &komprimieren …", self.compress_pdf, None, "compress"
        )
        self.act_compare = A("Werkzeuge", "PDFs &vergleichen …", self.compare_pdfs, None, "compare")
        self.act_batch = A("Werkzeuge", "&Stapelverarbeitung …", self.batch_process, None, "batch")
        # Hilfe
        self.act_check_update = A("Hilfe", "Nach &Updates suchen …", self.check_updates_manual)
        self.act_auto_update = A(
            "Hilfe",
            "Beim Start automatisch nach Updates suchen",
            self._toggle_auto_update,
            checkable=True,
        )
        self.act_auto_update.setChecked(self.settings.auto_update)
        self.act_about = A("Hilfe", "Ü&ber PDFuchs", self.show_about, None, "info")
        # Dokument
        self.act_header = A(
            "Dokument",
            "&Kopf- und Fusszeile …",
            lambda: self.header_footer("header"),
            None,
            "header",
        )
        self.act_numbers = A(
            "Dokument",
            "&Seitenzahlen …",
            lambda: self.header_footer("numbers"),
            None,
            "page-numbers",
        )
        self.act_bates = A("Dokument", "&Bates-Nummerierung …", lambda: self.header_footer("bates"))
        self.act_watermark = A(
            "Dokument", "&Wasserzeichen …", self.add_watermark, None, "watermark"
        )
        self.act_flatten = A("Dokument", "Formular &reduzieren (einbrennen) …", self.flatten_form)
        # Sicherheit
        self.act_redact_search = A("Sicherheit", "Text suchen und &schwärzen …", self.redact_search)
        self.act_apply_redactions = A(
            "Sicherheit", "Schwärzungen &anwenden …", self.apply_redactions
        )
        self.act_scrub = A(
            "Sicherheit", "&Metadaten entfernen …", self.scrub_metadata, None, "scrub"
        )
        self.act_password = A(
            "Sicherheit", "&Passwortschutz …", self.password_protect, None, "lock"
        )
        self.act_sign = A("Sicherheit", "Digital s&ignieren …", lambda: self.sign_document())
        self.act_verify = A(
            "Sicherheit", "Signaturen &prüfen …", self.verify_signatures, None, "verify"
        )
        self.act_ocr = A(
            "Sicherheit", "Texterkennung (&OCR) …", self.run_ocr, "Ctrl+Shift+O", "ocr"
        )
        # Kommentar-Werkzeuge
        self.tool_actions: dict[str, QAction] = {}
        shortcuts = {
            "select": "V",
            "hand": "H",
            "highlight": "Ctrl+Shift+H",
            "note": "N",
            "edittext": "T",
            "fill": "F",
            "textbox": "B",
            "image": "I",
            "ink": "P",
            "rect": "R",
            "circle": "E",
            "line": "L",
            "arrow": "A",
            "stamp": "S",
            "distance": "M",
        }
        group = QActionGroup(self)
        group.setExclusive(True)
        tool_groups = {
            "fill": "Formular",
            "edittext": "Bearbeiten",
            "image": "Bearbeiten",
            "link": "Bearbeiten",
            "redact": "Sicherheit",
            "sign": "Sicherheit",
        }
        for key, label in TOOLS.items():
            act = A(
                tool_groups.get(key, "Formular" if key.startswith("field_") else "Kommentare"),
                label,
                lambda on, k=key: on and self.set_tool(k),
                shortcuts.get(key),
                f"tool-{key}",
                checkable=True,
            )
            act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            group.addAction(act)
            self.tool_actions[key] = act
        self.tool_actions["select"].setChecked(True)
        self.act_copy = A(
            "Bearbeiten", "Text &kopieren", self.copy_text, QKeySequence.StandardKey.Copy, "copy"
        )
        self.act_delete_annot = A(
            "Kommentare", "Ausgewählten Kommentar löschen", self.delete_annotation
        )

    def _build_menus(self) -> None:
        bar = self.menuBar()
        m = bar.addMenu("&Datei")
        m.addAction(self.act_open)
        self.recent_menu = m.addMenu("&Zuletzt geöffnet")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        m.addSeparator()
        m.addActions([self.act_save, self.act_save_as])
        m.addSeparator()
        m.addActions([self.act_print, self.act_print_preview])
        m.addSeparator()
        m.addAction(self.act_close_tab)
        m.addSeparator()
        em = m.addMenu("&Exportieren")
        em.addActions([self.act_export_images, self.act_export_text])
        m.addAction(self.act_images_to_pdf)
        m.addSeparator()
        m.addAction(self.act_default_app)
        m.addAction(self.act_settings)
        m.addSeparator()
        m.addAction(self.act_quit)

        m = bar.addMenu("&Bearbeiten")
        m.addActions([self.act_undo, self.act_redo])
        m.addSeparator()
        m.addAction(self.act_copy)
        m.addSeparator()
        for key in ("edittext", "image", "link"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        m.addActions([self.act_find, self.act_palette])

        m = bar.addMenu("&Ansicht")
        m.addActions(
            [
                self.act_zoom_in,
                self.act_zoom_out,
                self.act_zoom_100,
                self.act_fit_width,
                self.act_fit_page,
            ]
        )
        m.addSeparator()
        m.addActions([self.act_single, self.act_double])
        m.addSeparator()
        m.addActions([self.act_rotate_view_cw, self.act_rotate_view_ccw])
        m.addSeparator()
        m.addActions([self.act_sidebar, self.act_props])
        m.addSeparator()
        m.addActions([self.act_theme_dark, self.act_theme_light, self.act_toggle_theme])

        m = bar.addMenu("&Seiten")
        m.addActions([self.act_goto, self.act_first, self.act_last])
        m.addSeparator()
        m.addActions([self.act_insert_blank, self.act_insert_file, self.act_delete_pages])
        m.addSeparator()
        m.addActions([self.act_rotate_left, self.act_rotate_right])
        m.addSeparator()
        m.addActions([self.act_extract, self.act_crop])

        m = bar.addMenu("&Kommentare")
        for key in ("select", "hand"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        for key in ("highlight", "underline", "strikeout"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        for key in ("note", "textbox", "ink", "stamp"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        for key in ("rect", "circle", "line", "arrow"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        for key in ("distance", "area"):
            m.addAction(self.tool_actions[key])
        m.addSeparator()
        m.addAction(self.act_delete_annot)

        m = bar.addMenu("&Dokument")
        m.addActions([self.act_header, self.act_numbers, self.act_bates, self.act_watermark])
        m.addSeparator()
        m.addAction(self.tool_actions["fill"])
        fm = m.addMenu("&Formularfeld anlegen")
        for key in (
            "field_text",
            "field_checkbox",
            "field_radio",
            "field_combobox",
            "field_signature",
        ):
            fm.addAction(self.tool_actions[key])
        m.addAction(self.act_flatten)
        self.document_menu = m

        m = bar.addMenu("&Sicherheit")
        m.addAction(self.tool_actions["redact"])
        m.addActions([self.act_redact_search, self.act_apply_redactions])
        m.addSeparator()
        m.addActions([self.act_scrub, self.act_password])
        m.addSeparator()
        m.addAction(self.act_sign)
        m.addAction(self.act_verify)
        m.addSeparator()
        m.addAction(self.act_ocr)
        self.security_menu = m

        m = bar.addMenu("&Werkzeuge")
        m.addActions([self.act_merge, self.act_split])
        m.addSeparator()
        m.addActions([self.act_export_images, self.act_export_text, self.act_images_to_pdf])
        m.addSeparator()
        m.addActions([self.act_compress, self.act_compare])
        m.addSeparator()
        m.addAction(self.act_batch)
        self.tools_menu = m

        m = bar.addMenu("&Hilfe")
        m.addActions([self.act_check_update, self.act_auto_update])
        m.addSeparator()
        m.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Werkzeuge", objectName="mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        tb.addActions([self.act_open, self.act_save, self.act_print])
        tb.addSeparator()
        tb.addActions([self.act_undo, self.act_redo])
        tb.addSeparator()

        self.page_field = QLineEdit()
        self.page_field.setObjectName("pageField")
        self.page_field.setFixedWidth(52)
        self.page_field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_field.setValidator(QIntValidator(1, 10**6, self))
        self.page_field.setToolTip("Seite (Ctrl+G)")
        self.page_field.returnPressed.connect(self._page_field_entered)
        self.page_total = QLabel(" / –")
        self.page_total.setObjectName("pageTotal")
        tb.addWidget(self.page_field)
        tb.addWidget(self.page_total)
        tb.addSeparator()

        tb.addAction(self.act_zoom_out)
        self.zoom_box = QComboBox()
        self.zoom_box.setObjectName("zoomBox")
        self.zoom_box.setEditable(True)
        self.zoom_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zoom_box.setFixedWidth(96)
        self.zoom_box.setToolTip("Zoom")
        for z in ZOOM_STEPS:
            self.zoom_box.addItem(f"{round(z * 100)} %", z)
        self.zoom_box.addItem("Seitenbreite", "width")
        self.zoom_box.addItem("Ganze Seite", "page")
        self.zoom_box.activated.connect(self._zoom_box_activated)
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_box_entered)
        tb.addWidget(self.zoom_box)
        tb.addAction(self.act_zoom_in)
        tb.addSeparator()
        for key in ("select", "hand", "fill", "edittext", "highlight", "note", "textbox", "ink"):
            tb.addAction(self.tool_actions[key])
        tb.addWidget(
            self._tool_menu_button("tool-shapes", "Formen", ["rect", "circle", "line", "arrow"])
        )
        tb.addAction(self.tool_actions["stamp"])
        tb.addWidget(self._tool_menu_button("tool-measure", "Messen", ["distance", "area"]))
        tb.addSeparator()
        tb.addAction(self.tool_actions["image"])
        tb.addAction(self.tool_actions["link"])
        tb.addWidget(
            self._tool_menu_button(
                "tool-field_text",
                "Formularfelder",
                [
                    "field_text",
                    "field_checkbox",
                    "field_radio",
                    "field_combobox",
                    "field_signature",
                ],
            )
        )
        tb.addAction(self.tool_actions["redact"])
        tb.addSeparator()
        tb.addAction(self.act_find)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.act_theme_button = QAction(self)
        self.act_theme_button.triggered.connect(self.toggle_theme)
        tb.addActions([self.act_palette, self.act_sidebar, self.act_props, self.act_theme_button])
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.toolbar = tb

    def _tool_menu_button(self, icon_name: str, tip: str, keys: list[str]) -> QToolButton:
        """Knopf, der das zuletzt gewählte Werkzeug der Gruppe zeigt; Pfeil öffnet die Auswahl."""
        btn = QToolButton()
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        btn.setToolTip(tip)
        menu = QMenu(btn)
        for k in keys:
            menu.addAction(self.tool_actions[k])
        btn.setMenu(menu)
        btn.setDefaultAction(self.tool_actions[keys[0]])

        def follow(act: QAction) -> None:
            if act in menu.actions():
                btn.setDefaultAction(act)

        menu.triggered.connect(follow)
        btn.setObjectName("toolMenuButton")
        return btn

    # ---- Tabs -----------------------------------------------------------------

    def current_tab(self) -> DocumentTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocumentTab) else None

    def document_tabs(self) -> list[DocumentTab]:
        return [
            w for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), DocumentTab)
        ]

    def _show_start_page(self) -> None:
        self.start_page.set_recent(self.settings.recent_files)
        if self.tabs.indexOf(self.start_page) < 0:
            self.tabs.addTab(self.start_page, "Start")
        idx = self.tabs.indexOf(self.start_page)
        self.tabs.tabBar().setTabButton(idx, self.tabs.tabBar().ButtonPosition.RightSide, None)
        self.tabs.setCurrentIndex(idx)

    def _hide_start_page(self) -> None:
        idx = self.tabs.indexOf(self.start_page)
        if idx >= 0:
            self.tabs.removeTab(idx)

    def _on_tab_changed(self, _index: int) -> None:
        tab = self.current_tab()
        if tab:
            tab.view.set_two_page(self.act_double.isChecked())
            tab.sidebar.setVisible(self.act_sidebar.isChecked())
            tab.right.setVisible(self.act_props.isChecked())
            current = next(k for k, a in self.tool_actions.items() if a.isChecked())
            if tab.tools.tool != current:
                tab.tools.set_tool(current)
            self.setWindowTitle(f"{tab.session.display_name} – {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)
        self._update_actions()

    def _tab_state_changed(self, tab: DocumentTab) -> None:
        idx = self.tabs.indexOf(tab)
        if idx >= 0:
            self.tabs.setTabText(idx, tab.title)
            self.tabs.setTabToolTip(idx, str(tab.session.path or tab.session.display_name))
        if tab is self.current_tab():
            self.setWindowTitle(f"{tab.session.display_name} – {APP_NAME}")
            self._update_actions()

    def _update_actions(self) -> None:
        tab = self.current_tab()
        has = tab is not None
        for act in (
            self.act_save_as,
            self.act_print,
            self.act_print_preview,
            self.act_close_tab,
            self.act_find,
            self.act_zoom_in,
            self.act_zoom_out,
            self.act_zoom_100,
            self.act_fit_width,
            self.act_fit_page,
            self.act_rotate_view_cw,
            self.act_rotate_view_ccw,
            self.act_goto,
            self.act_first,
            self.act_last,
            self.act_insert_blank,
            self.act_insert_file,
            self.act_delete_pages,
            self.act_rotate_left,
            self.act_rotate_right,
            self.act_extract,
            self.act_crop,
            self.act_split,
            self.act_redact_search,
            self.act_apply_redactions,
            self.act_scrub,
            self.act_password,
            self.act_sign,
            self.act_verify,
            self.act_ocr,
            self.act_export_images,
            self.act_export_text,
            self.act_compress,
        ):
            act.setEnabled(has)
        self.act_save.setEnabled(has and (tab.session.dirty or tab.session.path is None))
        self.act_copy.setEnabled(has and bool(tab.tools.selected_text))
        self.act_delete_annot.setEnabled(has and tab.tools.selected is not None)
        for act in self.tool_actions.values():
            act.setEnabled(has)
        self.act_undo.setEnabled(has and tab.session.can_undo)
        self.act_redo.setEnabled(has and tab.session.can_redo)
        self.act_undo.setText(
            f"&Rückgängig: {tab.session.undo_label}"
            if has and tab.session.can_undo
            else "&Rückgängig"
        )
        self.act_redo.setText(
            f"&Wiederholen: {tab.session.redo_label}"
            if has and tab.session.can_redo
            else "&Wiederholen"
        )
        self.page_field.setEnabled(has)
        self.zoom_box.setEnabled(has)
        if has:
            self._on_page_changed(tab.current_page)
            self._on_zoom_changed(tab.view.zoom)
        else:
            self.page_field.clear()
            self.page_total.setText(" / –")
            self.zoom_box.setEditText("")
            self.page_status.setText("")

    def _on_page_changed(self, page: int) -> None:
        tab = self.current_tab()
        if not tab:
            return
        n = tab.view.page_count
        if not self.page_field.hasFocus():
            self.page_field.setText(str(page + 1))
        self.page_total.setText(f" / {n}")
        self.page_status.setText(f"Seite {page + 1} von {n}")

    def _on_zoom_changed(self, zoom: float) -> None:
        if not self.zoom_box.lineEdit().hasFocus():
            self.zoom_box.setEditText(f"{round(zoom * 100)} %")

    # ---- Öffnen ---------------------------------------------------------------

    def open_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "PDF öffnen", self.settings.last_dir, PDF_FILTER
        )
        if files:
            self.settings.last_dir = str(Path(files[0]).parent)
            self.open_paths(files)

    def open_paths(self, paths: list[str | Path]) -> list[DocumentTab]:
        opened = []
        for p in paths:
            tab = self.open_file(Path(p))
            if tab:
                opened.append(tab)
        return opened

    def _find_tab(self, path: Path) -> DocumentTab | None:
        target = path.resolve()
        for tab in self.document_tabs():
            if tab.session.path and tab.session.path == target:
                return tab
        return None

    def open_file(self, path: Path, password: str | None = None) -> DocumentTab | None:
        existing = self._find_tab(path)
        if existing:
            self.tabs.setCurrentWidget(existing)
            return existing
        session = self._open_session(path, password)
        if session is None:
            return None
        return self.add_session(session)

    def _open_session(self, path: Path, password: str | None) -> DocumentSession | None:
        wrong = False
        while True:
            try:
                return DocumentSession.open(path, password)
            except PasswordRequiredError:
                pass
            except WrongPasswordError:
                wrong = True
            except FuchsError as exc:
                self.show_error(exc)
                if not path.exists():
                    self.settings.remove_recent(path)
                    self.start_page.set_recent(self.settings.recent_files)
                return None
            password = ask_password(self, path.name, wrong)
            if password is None:
                return None

    def add_session(self, session: DocumentSession) -> DocumentTab:
        tab = DocumentTab(session, self.theme, self.tool_ctx)
        tab.tools.on_error = self.show_error
        tab.annot_panel.stampsChanged.connect(self.save_tool_context)
        tab.tools.textSelectionChanged.connect(lambda _t: self._update_actions())
        tab.tools.selectionChanged.connect(lambda _i: self._update_actions())
        tab.tools.toolChanged.connect(self._tool_changed_in_tab)
        self._connect_security_signals(tab)
        tab.stateChanged.connect(lambda t=tab: self._tab_state_changed(t))
        tab.currentPageChanged.connect(
            lambda p, t=tab: t is self.current_tab() and self._on_page_changed(p)
        )
        tab.zoomChanged.connect(
            lambda z, t=tab: t is self.current_tab() and self._on_zoom_changed(z)
        )
        tab.insertFilesRequested.connect(lambda files, at, t=tab: self._insert_files(t, files, at))
        tab.thumbs.deleteRequested.connect(self.delete_pages)
        tab.thumbs.context_actions = [
            self.act_rotate_left,
            self.act_rotate_right,
            None,
            self.act_insert_blank,
            self.act_insert_file,
            None,
            self.act_extract,
            self.act_crop,
            None,
            self.act_delete_pages,
        ]
        tab.view.set_two_page(self.act_double.isChecked())
        zoom = self.settings.default_zoom
        if zoom == "100":
            tab.view.set_zoom(1.0)
        else:
            tab.view.set_fit(zoom)
        self._hide_start_page()
        idx = self.tabs.addTab(tab, tab.title)
        self.tabs.setTabToolTip(idx, str(session.path or session.display_name))
        self.tabs.setCurrentIndex(idx)
        if session.path:
            self.settings.add_recent(session.path)
        if session.doc.is_repaired:
            self.statusBar().showMessage(
                f"„{session.display_name}“ war beschädigt und wurde beim Öffnen repariert.", 8000
            )
        else:
            self._announce_signatures(tab)
        tab.fillRequested.connect(lambda: self.set_tool("fill"))
        tab.offer_fill()
        tab.view.setFocus()
        return tab

    # ---- Schliessen -----------------------------------------------------------

    def _confirm_discard(self, tab: DocumentTab) -> bool:
        """True, wenn der Tab geschlossen werden darf."""
        tab.tools.finish_editing()  # offenes Eingabefeld zählt als Änderung
        if not tab.session.dirty:
            return True
        self.tabs.setCurrentWidget(tab)
        box = QMessageBox(
            QMessageBox.Icon.Question,
            APP_NAME,
            f"„{tab.session.display_name}“ wurde geändert. Änderungen speichern?",
            parent=self,
        )
        save = box.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Nicht speichern", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel:
            return False
        if clicked is save:
            return self.save()
        return True

    def close_tab(self, index: int) -> bool:
        tab = self.tabs.widget(index)
        if not isinstance(tab, DocumentTab):
            return False
        if not self._confirm_discard(tab):
            return False
        self.stop_ocr_for(tab)
        self.tabs.removeTab(self.tabs.indexOf(tab))
        tab.shutdown()
        tab.deleteLater()
        if not self.document_tabs():
            self._show_start_page()
        return True

    def close_current_tab(self) -> None:
        tab = self.current_tab()
        if tab:
            self.close_tab(self.tabs.indexOf(tab))

    def closeEvent(self, event: QCloseEvent) -> None:
        for tab in self.document_tabs():
            if not self._confirm_discard(tab):
                event.ignore()
                return
        for tab in self.document_tabs():
            self.stop_ocr_for(tab)
            tab.shutdown()
        self.updater.shutdown()
        self.save_tool_context()
        self.settings.set_window_geometry(bytes(self.saveGeometry()))
        super().closeEvent(event)

    # ---- Speichern ------------------------------------------------------------

    def save(self) -> bool:
        tab = self.current_tab()
        if not tab:
            return False
        tab.tools.finish_editing()
        if tab.session.path is None:
            return self.save_as()
        self._signed_copy_requested = False
        if not self.confirm_save_signed(tab):
            return self.save_as() if self._signed_copy_requested else False
        return self._save_to(tab, None)

    def save_as(self) -> bool:
        tab = self.current_tab()
        if not tab:
            return False
        tab.tools.finish_editing()
        start = str(tab.session.path or Path(self.settings.last_dir) / tab.session.display_name)
        target, _ = QFileDialog.getSaveFileName(self, "Speichern unter", start, PDF_FILTER)
        if not target:
            return False
        if not target.lower().endswith(".pdf"):
            target += ".pdf"
        other = self._find_tab(Path(target))
        if other and other is not tab:
            QMessageBox.warning(
                self,
                APP_NAME,
                "Diese Datei ist in einem anderen Tab geöffnet. "
                "Bitte zuerst diesen Tab schliessen.",
            )
            return False
        return self._save_to(tab, Path(target))

    def _save_to(self, tab: DocumentTab, path: Path | None) -> bool:
        try:
            saved = tab.save(path)
        except FuchsError as exc:
            self.show_error(exc)
            return False
        self.settings.add_recent(saved)
        self.statusBar().showMessage(f"Gespeichert: {saved}", 5000)
        return True

    # ---- Bearbeiten -----------------------------------------------------------

    def _run(self, fn: Callable, *args) -> object | None:
        """Führt eine Dokumentänderung aus und zeigt Fehler verständlich an."""
        try:
            return fn(*args)
        except FuchsError as exc:
            self.show_error(exc)
            return None

    def undo(self) -> None:
        tab = self.current_tab()
        if tab and (label := tab.undo()):
            self.statusBar().showMessage(f"Rückgängig: {label}", 3000)

    def redo(self) -> None:
        tab = self.current_tab()
        if tab and (label := tab.redo()):
            self.statusBar().showMessage(f"Wiederholt: {label}", 3000)

    def find(self) -> None:
        tab = self.current_tab()
        if tab:
            tab.search.open_bar()

    def show_palette(self) -> None:
        palette = CommandPalette(self._palette_actions, self)
        geo = self.geometry()
        palette.move(geo.x() + (geo.width() - palette.width()) // 2, geo.y() + 90)
        palette.field.setFocus()
        palette.exec()

    # ---- Dokument -------------------------------------------------------------

    def header_footer(self, mode: str) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = HeaderFooterDialog(tab.session.page_count, tab.current_page, mode, self)
        if not dlg.exec():
            return
        spec = dlg.spec()
        pages = dlg.range.pages()
        name = tab.session.display_name
        labels = {
            "header": "Kopf-/Fusszeile",
            "numbers": "Seitenzahlen",
            "bates": "Bates-Nummerierung",
        }
        try:
            n = tab.apply(
                labels[mode], lambda d: content_ops.apply_header_footer(d, spec, pages, name)
            )
        except FuchsError as exc:
            self.show_error(exc)
            return
        tab.session.fonts_added = True
        self.statusBar().showMessage(f"{labels[mode]} auf {n} Seiten eingefügt", 4000)

    def add_watermark(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = WatermarkDialog(tab.session.page_count, tab.current_page, self)
        if not dlg.exec():
            return
        wm = dlg.watermark()
        pages = dlg.range.pages()
        try:
            n = tab.apply("Wasserzeichen", lambda d: content_ops.apply_watermark(d, wm, pages))
        except FuchsError as exc:
            self.show_error(exc)
            return
        tab.session.fonts_added = True
        self.statusBar().showMessage(f"Wasserzeichen auf {n} Seiten eingefügt", 4000)

    def flatten_form(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        tab.tools.finish_editing()
        with tab.session.lock:
            count = len(form_ops.list_fields(tab.session.doc))
        dlg = FlattenDialog(count, self)
        if not dlg.exec():
            return
        include = dlg.comments.isChecked()
        try:
            tab.apply("Formular reduzieren", lambda d: form_ops.flatten(d, include))
        except FuchsError as exc:
            self.show_error(exc)

    # ---- Kommentare -----------------------------------------------------------

    def set_tool(self, key: str) -> None:
        act = self.tool_actions[key]
        if not act.isChecked():
            act.setChecked(True)  # löst set_tool erneut aus
            return
        if tab := self.current_tab():
            tab.tools.set_tool(key)
            tab.view.setFocus()

    def _tool_changed_in_tab(self, key: str) -> None:
        act = self.tool_actions.get(key)
        if act and not act.isChecked():
            act.blockSignals(True)
            act.setChecked(True)
            act.blockSignals(False)

    def copy_text(self) -> None:
        tab = self.current_tab()
        if tab and tab.tools.copy_text():
            self.statusBar().showMessage("Text kopiert", 2000)

    def delete_annotation(self) -> None:
        if tab := self.current_tab():
            tab.tools.delete_selected()

    def save_tool_context(self) -> None:
        self.settings.set_json("tools/context", context_to_dict(self.tool_ctx))

    # ---- Ansicht --------------------------------------------------------------

    def _view_do(self, method: str, *args) -> None:
        tab = self.current_tab()
        if tab:
            getattr(tab.view, method)(*args)

    def _set_two_page(self, enabled: bool) -> None:
        self.settings.two_page = enabled
        self._view_do("set_two_page", enabled)

    def _toggle_sidebar(self, on: bool) -> None:
        self.settings.show_sidebar = on
        if tab := self.current_tab():
            tab.sidebar.setVisible(on)

    def _toggle_props(self, on: bool) -> None:
        self.settings.show_properties = on
        if tab := self.current_tab():
            tab.right.setVisible(on)

    def _zoom_box_activated(self, index: int) -> None:
        value = self.zoom_box.itemData(index)
        if isinstance(value, str):
            self._view_do("set_fit", value)
        else:
            self._view_do("set_zoom", float(value))
        if tab := self.current_tab():
            tab.view.setFocus()

    def _zoom_box_entered(self) -> None:
        text = self.zoom_box.currentText().replace("%", "").replace(",", ".").strip()
        try:
            value = float(text) / 100
        except ValueError:
            if tab := self.current_tab():
                self._on_zoom_changed(tab.view.zoom)
            return
        self._view_do("set_zoom", value)
        if tab := self.current_tab():
            tab.view.setFocus()

    def _page_field_entered(self) -> None:
        tab = self.current_tab()
        if tab and self.page_field.text():
            tab.view.go_to_page(int(self.page_field.text()) - 1)
            tab.view.setFocus()

    def goto_page(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        n = tab.view.page_count
        page, ok = QInputDialog.getInt(
            self, "Gehe zu Seite", f"Seite (1–{n}):", tab.current_page + 1, 1, n
        )
        if ok:
            tab.view.go_to_page(page - 1)

    # ---- Seiten ---------------------------------------------------------------

    def delete_pages(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        pages = tab.target_pages()
        if len(pages) > 1:
            answer = QMessageBox.question(self, APP_NAME, f"{len(pages)} Seiten löschen?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._run(tab.delete_pages, pages)

    def rotate_pages(self, delta: int) -> None:
        if tab := self.current_tab():
            self._run(tab.rotate_pages, tab.target_pages(), delta)

    def insert_blank(self) -> None:
        if tab := self.current_tab():
            self._run(tab.insert_blank, tab.current_page + 1)

    def insert_from_file(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Seiten aus PDF einfügen", self.settings.last_dir, PDF_FILTER
        )
        if not files:
            return
        at = ask_insert_position(self, tab.current_page, tab.view.page_count)
        if at is not None:
            self._insert_files(tab, files, at)

    def _insert_files(self, tab: DocumentTab, files: list[str], at: int) -> None:
        total = 0
        for f in files:
            path = Path(f)
            password = None
            wrong = False
            while True:
                try:
                    n = tab.insert_file(path, at, password)
                    at += n
                    total += n
                    break
                except PasswordRequiredError:
                    pass
                except WrongPasswordError:
                    wrong = True
                except FuchsError as exc:
                    self.show_error(exc)
                    break
                password = ask_password(self, path.name, wrong)
                if password is None:
                    break
        if total:
            self.statusBar().showMessage(f"{total} Seite(n) eingefügt", 4000)

    def extract_pages(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = PageRangeDialog(
            "Seiten extrahieren", "Extrahieren …", tab.view.page_count, tab.target_pages(), self
        )
        if not dlg.exec():
            return
        stem = Path(tab.session.display_name).stem
        start = str(Path(self.settings.last_dir) / f"{stem}_Auszug.pdf")
        target, _ = QFileDialog.getSaveFileName(self, "Auszug speichern", start, PDF_FILTER)
        if not target:
            return
        with tab.session.lock:
            result = self._run(page_ops.extract_pages, tab.session.doc, dlg.pages, Path(target))
        if result:
            self._offer_open(Path(result), f"{len(dlg.pages)} Seite(n) gespeichert.")

    def crop_pages(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = CropDialog(tab.view.page_count, tab.target_pages(), self)
        if not dlg.exec():
            return
        if dlg.reset:
            self._run(tab.reset_crop, dlg.pages)
        else:
            self._run(tab.crop_pages, dlg.pages, dlg.margins_pt())

    # ---- Werkzeuge ------------------------------------------------------------

    def merge_pdfs(self) -> None:
        initial = []
        tab = self.current_tab()
        if tab and tab.session.path and not tab.session.dirty:
            initial.append(tab.session.path)
        dlg = MergeDialog(self, initial)
        if not dlg.exec():
            return
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Zusammengeführtes PDF speichern",
            str(Path(self.settings.last_dir) / "Zusammengeführt.pdf"),
            PDF_FILTER,
        )
        if not target:
            return
        passwords: dict[Path, str] = {}
        while True:
            try:
                result = page_ops.merge_pdfs(dlg.files(), Path(target), passwords)
                break
            except (PasswordRequiredError, WrongPasswordError) as exc:
                pw = ask_password(
                    self,
                    exc.path.name if exc.path else "Datei",
                    isinstance(exc, WrongPasswordError),
                )
                if pw is None or exc.path is None:
                    return
                passwords[exc.path] = pw
            except FuchsError as exc:
                self.show_error(exc)
                return
        self._offer_open(result, f"{len(dlg.files())} Dateien zusammengeführt.")

    def split_pdf(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        default_dir = tab.session.path.parent if tab.session.path else Path(self.settings.last_dir)
        dlg = SplitDialog(tab.view.page_count, default_dir, self)
        if not dlg.exec():
            return
        stem = Path(tab.session.display_name).stem
        with tab.session.lock:
            parts = self._run(page_ops.split_pdf, tab.session.doc, dlg.parts, dlg.out_dir(), stem)
        if parts:
            box = QMessageBox(
                QMessageBox.Icon.Information,
                APP_NAME,
                f"{len(parts)} Dateien in „{dlg.out_dir()}“ gespeichert.",
                parent=self,
            )
            folder = box.addButton("Ordner öffnen", QMessageBox.ButtonRole.ActionRole)
            box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() is folder:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(dlg.out_dir())))

    def _offer_open(self, path: Path, message: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, APP_NAME, message, parent=self)
        open_btn = box.addButton("Öffnen", QMessageBox.ButtonRole.ActionRole)
        box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            self.open_paths([path])

    # ---- Zuletzt geöffnet -----------------------------------------------------

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.settings.recent_files
        if not files:
            empty = self.recent_menu.addAction("(keine)")
            empty.setEnabled(False)
            return
        for i, f in enumerate(files, start=1):
            act = self.recent_menu.addAction(f"&{i % 10}  {Path(f).name}")
            act.setToolTip(f)
            act.triggered.connect(lambda _c=False, f=f: self.open_paths([f]))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction(self.act_clear_recent)

    def show_settings(self) -> None:
        from pdfuchs.ui.settings_dialog import SettingsDialog

        dlg = SettingsDialog(self.settings, self)
        dlg.check_now.clicked.connect(self.check_updates_manual)
        dlg.default_app.clicked.connect(self.make_default_app)
        if not dlg.exec():
            self.start_page.set_recent(self.settings.recent_files)
            return
        v = dlg.values()
        if v["theme"] != self.theme.name:
            self.set_theme(v["theme"])
        self.settings.default_zoom = v["default_zoom"]
        (self.act_double if v["two_page"] else self.act_single).setChecked(True)
        self._set_two_page(v["two_page"])
        self.act_sidebar.setChecked(v["show_sidebar"])
        self._toggle_sidebar(v["show_sidebar"])
        self.act_props.setChecked(v["show_properties"])
        self._toggle_props(v["show_properties"])
        self.settings.author = v["author"]
        self.tool_ctx.author = self.settings.author
        self.settings.ocr_language = v["ocr_language"]
        self.act_auto_update.setChecked(v["auto_update"])
        self.settings.auto_update = v["auto_update"]
        self.settings.print_scaling = v["print_scaling"]
        self.settings.print_annots = v["print_annots"]
        self.settings.print_auto_rotate = v["print_auto_rotate"]
        self.start_page.set_recent(self.settings.recent_files)
        self.statusBar().showMessage("Einstellungen gespeichert", 3000)

    def clear_recent(self) -> None:
        self.settings.clear_recent()
        self.start_page.set_recent([])

    # ---- Drag & Drop ----------------------------------------------------------

    @staticmethod
    def _pdf_urls(event) -> list[str]:
        md = event.mimeData()
        if not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.toLocalFile().lower().endswith(".pdf")]

    @staticmethod
    def _image_urls(event) -> list[Path]:
        md = event.mimeData()
        if not md.hasUrls():
            return []
        return [
            Path(u.toLocalFile())
            for u in md.urls()
            if Path(u.toLocalFile()).suffix.lower() in convert_ops.IMAGE_INPUT_EXT
        ]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._pdf_urls(event) or self._image_urls(event):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        files = self._pdf_urls(event)
        images = self._image_urls(event)
        if images and not files:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.images_to_pdf(images))
            return
        if files:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.open_paths(files))

    # ---- Sonstiges ------------------------------------------------------------

    def make_default_app(self) -> None:
        scope = open_default_app_settings()
        if scope is None:
            QMessageBox.information(
                self,
                APP_NAME,
                "PDFuchs ist noch nicht als PDF-App bei Windows registriert. Das erledigt der "
                "Installer (Häkchen „Als PDF-Programm registrieren“). In den geöffneten "
                "Einstellungen kann PDFuchs erst danach ausgewählt werden.",
            )
        else:
            self.statusBar().showMessage(
                "In den Windows-Einstellungen bei „.pdf“ auf PDFuchs umstellen.", 8000
            )

    def show_error(self, exc: FuchsError) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, exc.user_message, parent=self)
        if exc.detail:
            box.setDetailedText(exc.detail)
        box.exec()

    def _show_rename_notice(self) -> None:
        QMessageBox.information(
            self,
            APP_NAME,
            "Blatt heisst jetzt PDFuchs.\n\n"
            "Deine Einstellungen, die zuletzt geöffneten Dateien und eigene Stempel wurden "
            "übernommen. PDFs öffnen per Doppelklick weiterhin hier.",
        )

    def show_about(self) -> None:
        AboutDialog(self.theme, self).exec()

    def raise_window(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---- Updates --------------------------------------------------------------

    def _toggle_auto_update(self, on: bool) -> None:
        self.settings.auto_update = on

    def check_updates_manual(self) -> None:
        self._manual_update = True
        if self.updater.start(download=is_installed_build()):
            self.statusBar().showMessage("Suche nach Updates …", 4000)

    def _on_update_checked(self, info) -> None:
        if info is None and self._manual_update:
            self._manual_update = False
            QMessageBox.information(self, APP_NAME, f"PDFuchs {__version__} ist aktuell.")
        elif info is not None and not is_installed_build() and self._manual_update:
            self._manual_update = False
            QMessageBox.information(
                self,
                APP_NAME,
                f"PDFuchs {info.version} ist verfügbar. Automatische Updates gibt "
                "es nur in der installierten Version; den Installer findest du unter "
                f"{info.page_url}",
            )

    def _on_update_progress(self, done: int, total: int) -> None:
        if total:
            self.statusBar().showMessage(
                f"Update wird heruntergeladen … {done * 100 // total} %", 2000
            )

    def _on_update_failed(self, message: str, detail: str) -> None:
        if self._manual_update:
            self._manual_update = False
            self.show_error(FuchsError(message, detail=detail))
        else:
            self.statusBar().showMessage(message, 5000)

    def _on_update_downloaded(self, info, path: str) -> None:
        self._manual_update = False
        box = QMessageBox(
            QMessageBox.Icon.Information,
            APP_NAME,
            f"PDFuchs {info.version} wurde heruntergeladen.\n\n"
            "Jetzt installieren? PDFuchs wird dafür kurz beendet und startet "
            "danach automatisch neu.",
            parent=self,
        )
        now = box.addButton("Jetzt installieren", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Später", QMessageBox.ButtonRole.RejectRole)
        if info.notes:
            box.setDetailedText(info.notes)
        box.exec()
        if box.clickedButton() is not now:
            self.statusBar().showMessage(
                "Das Update wird beim nächsten Start erneut angeboten.", 6000
            )
            return
        for tab in self.document_tabs():
            if not self._confirm_discard(tab):
                return
        for tab in self.document_tabs():
            tab.session.dirty = False
        launch_installer(Path(path))
        self.close()

    # ---- Theme ----------------------------------------------------------------

    def set_theme(self, name: str) -> None:
        self.theme = get_theme(name)
        self.settings.theme = self.theme.name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self.theme)
        t = self.theme
        for act, name_ in self._icon_actions:
            act.setIcon(icon(name_, t.text, t.accent_text))
        target = "theme-light" if t.name == "dark" else "theme-dark"
        self.act_theme_button.setIcon(icon(target, t.text))
        self.act_theme_button.setToolTip(
            "Helles Theme (Ctrl+Shift+T)" if t.name == "dark" else "Dunkles Theme (Ctrl+Shift+T)"
        )
        self.act_theme_dark.blockSignals(True)
        self.act_theme_light.blockSignals(True)
        self.act_theme_dark.setChecked(t.name == "dark")
        self.act_theme_light.setChecked(t.name == "light")
        self.act_theme_dark.blockSignals(False)
        self.act_theme_light.blockSignals(False)
        self.setWindowIcon(icon("logo", t.text, accent=t.accent))
        self.start_page.apply_theme(t)
        for tab in self.document_tabs():
            tab.set_theme(t)

    def toggle_theme(self) -> None:
        self.set_theme("light" if self.theme.name == "dark" else "dark")
