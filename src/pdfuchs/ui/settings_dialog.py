"""Einstellungsdialog."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from pdfuchs.core import ocr
from pdfuchs.ui.settings import Settings

ZOOM_NAMES = {"width": "Seitenbreite", "page": "Ganze Seite", "100": "100 %"}
LANG_NAMES = {"deu+eng": "Deutsch + Englisch", "deu": "Deutsch", "eng": "Englisch"}


class SettingsDialog(QDialog):
    """Ändert Einstellungen erst beim Klick auf „Übernehmen“/„OK“."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Einstellungen")
        self.settings = settings

        # Darstellung
        self.theme = QComboBox()
        self.theme.addItem("Dunkel", "dark")
        self.theme.addItem("Hell", "light")
        self.theme.setCurrentIndex(self.theme.findData(settings.theme))
        self.zoom = QComboBox()
        for key, label in ZOOM_NAMES.items():
            self.zoom.addItem(label, key)
        self.zoom.setCurrentIndex(self.zoom.findData(settings.default_zoom))
        self.two_page = QCheckBox("Doppelseiten-Ansicht")
        self.two_page.setChecked(settings.two_page)
        self.sidebar = QCheckBox("Seitenleiste (Thumbnails) anzeigen")
        self.sidebar.setChecked(settings.show_sidebar)
        self.props = QCheckBox("Eigenschaften-Panel anzeigen")
        self.props.setChecked(settings.show_properties)
        view = QGroupBox("Darstellung")
        vf = QFormLayout(view)
        vf.addRow("Theme", self.theme)
        vf.addRow("Zoom beim Öffnen", self.zoom)
        vf.addRow("", self.two_page)
        vf.addRow("", self.sidebar)
        vf.addRow("", self.props)

        # Kommentare
        self.author = QLineEdit(settings.author)
        self.author.setPlaceholderText("Name für Kommentare und Stempel")
        comments = QGroupBox("Kommentare")
        cf = QFormLayout(comments)
        cf.addRow("Autor", self.author)

        # Texterkennung
        self.ocr_lang = QComboBox()
        langs = ocr.available_languages()
        options = []
        if {"deu", "eng"} <= set(langs):
            options.append("deu+eng")
        options += langs
        for code in options:
            self.ocr_lang.addItem(LANG_NAMES.get(code, code), code)
        idx = self.ocr_lang.findData(settings.ocr_language)
        self.ocr_lang.setCurrentIndex(max(0, idx))
        ocr_box = QGroupBox("Texterkennung")
        of = QFormLayout(ocr_box)
        of.addRow("Standardsprache", self.ocr_lang)
        if not options:
            self.ocr_lang.setEnabled(False)
            of.addRow(QLabel("Sprachdaten fehlen – bitte PDFuchs neu installieren."))

        # Drucken
        self.print_scaling = QComboBox()
        self.print_scaling.addItem("An Papier anpassen", "fit")
        self.print_scaling.addItem("Nur zu grosse Seiten verkleinern", "shrink")
        self.print_scaling.addItem("Originalgrösse", "actual")
        self.print_scaling.setCurrentIndex(self.print_scaling.findData(settings.print_scaling))
        self.print_annots = QCheckBox("Kommentare, Stempel und Formularwerte mitdrucken")
        self.print_annots.setChecked(settings.print_annots)
        self.print_rotate = QCheckBox("Querformat-Seiten automatisch drehen")
        self.print_rotate.setChecked(settings.print_auto_rotate)
        print_box = QGroupBox("Drucken")
        pf = QFormLayout(print_box)
        pf.addRow("Seitengrösse", self.print_scaling)
        pf.addRow("", self.print_annots)
        pf.addRow("", self.print_rotate)

        # Updates & Dateien
        self.auto_update = QCheckBox("Beim Start automatisch nach Updates suchen und laden")
        self.auto_update.setChecked(settings.auto_update)
        self.check_now = QPushButton("Jetzt nach Updates suchen")
        self.default_app = QPushButton("Als Standard-PDF-App festlegen …")
        self.clear_recent = QPushButton("„Zuletzt geöffnet“ leeren")
        self.clear_recent.setEnabled(bool(settings.recent_files))
        self.clear_recent.clicked.connect(self._clear_recent)
        misc = QGroupBox("Updates und Dateien")
        ml = QVBoxLayout(misc)
        ml.addWidget(self.auto_update)
        row = QHBoxLayout()
        row.addWidget(self.check_now)
        row.addWidget(self.default_app)
        row.addWidget(self.clear_recent)
        row.addStretch(1)
        ml.addLayout(row)
        privacy = QLabel(
            "PDFuchs sendet keine Nutzungsdaten. Die Update-Suche fragt nur die Release-Liste "
            "auf GitHub ab."
        )
        privacy.setWordWrap(True)
        privacy.setObjectName("hint")
        ml.addWidget(privacy)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        box.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(view)
        lay.addWidget(comments)
        lay.addWidget(ocr_box)
        lay.addWidget(print_box)
        lay.addWidget(misc)
        lay.addWidget(box)
        self.resize(560, self.sizeHint().height())

    def _clear_recent(self) -> None:
        self.settings.clear_recent()
        self.clear_recent.setEnabled(False)

    def values(self) -> dict:
        return {
            "theme": self.theme.currentData(),
            "default_zoom": self.zoom.currentData(),
            "two_page": self.two_page.isChecked(),
            "show_sidebar": self.sidebar.isChecked(),
            "show_properties": self.props.isChecked(),
            "author": self.author.text().strip(),
            "ocr_language": self.ocr_lang.currentData() or self.settings.ocr_language,
            "auto_update": self.auto_update.isChecked(),
            "print_scaling": self.print_scaling.currentData(),
            "print_annots": self.print_annots.isChecked(),
            "print_auto_rotate": self.print_rotate.isChecked(),
        }
