"""Dialoge für Konvertieren & Werkzeuge (Phase 5)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core import batch, content, convert, ocr
from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.document_dialogs import PageRangeBox

PDF_FILTER = "PDF-Dateien (*.pdf);;Alle Dateien (*)"
IMAGE_FILTER = (
    "Bilder (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp *.pnm *.psd);;Alle Dateien (*)"
)


def _buttons(dlg: QDialog, ok_text: str) -> QDialogButtonBox:
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    box.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    return box


def _hint(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setObjectName("hint")
    return lbl


class FolderField(QWidget):
    def __init__(self, path: str, title: str = "Ordner wählen", parent=None) -> None:
        super().__init__(parent)
        self.title = title
        self.edit = QLineEdit(path)
        btn = QPushButton("…")
        btn.setFixedWidth(36)
        btn.clicked.connect(self._browse)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, self.title, self.edit.text())
        if d:
            self.edit.setText(d)

    def path(self) -> Path:
        return Path(self.edit.text().strip())


class FileField(QWidget):
    def __init__(self, path: str = "", title: str = "PDF wählen", parent=None) -> None:
        super().__init__(parent)
        self.title = title
        self.edit = QLineEdit(path)
        btn = QPushButton("…")
        btn.setFixedWidth(36)
        btn.clicked.connect(self._browse)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)

    def _browse(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, self.title, self.edit.text(), PDF_FILTER)
        if f:
            self.edit.setText(f)

    def path(self) -> Path:
        return Path(self.edit.text().strip())


# ---- PDF → Bilder -----------------------------------------------------------------------


class ExportImagesDialog(QDialog):
    def __init__(self, page_count: int, current: int, folder: str, base: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Als Bilder exportieren")
        self.fmt = QComboBox()
        for key, label in (
            ("png", "PNG (verlustfrei)"),
            ("jpg", "JPG (klein)"),
            ("tiff", "TIFF (Archiv, verlustfrei)"),
        ):
            self.fmt.addItem(label, key)
        self.dpi = QSpinBox(minimum=36, maximum=1200, singleStep=50, value=150)
        self.dpi.setSuffix(" dpi")
        self.quality = QSpinBox(minimum=10, maximum=100, value=90)
        self.quality.setSuffix(" %")
        self.gray = QCheckBox("Graustufen")
        self.multi = QCheckBox("Alle Seiten in eine TIFF-Datei")
        self.multi.setChecked(True)
        self.folder = FolderField(folder)
        self.base = QLineEdit(base)
        self.range = PageRangeBox(page_count, current)
        form = QFormLayout()
        form.addRow("Format", self.fmt)
        form.addRow("Auflösung", self.dpi)
        form.addRow("JPG-Qualität", self.quality)
        form.addRow("", self.gray)
        form.addRow("", self.multi)
        form.addRow("Zielordner", self.folder)
        form.addRow("Dateiname", self.base)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.range)
        lay.addWidget(_buttons(self, "Exportieren"))
        self.fmt.currentIndexChanged.connect(self._sync)
        self._sync()
        self.resize(480, self.sizeHint().height())

    def _sync(self) -> None:
        f = self.fmt.currentData()
        self.quality.setEnabled(f == "jpg")
        self.multi.setEnabled(f == "tiff")

    def options(self) -> convert.ImageExport:
        return convert.ImageExport(
            fmt=self.fmt.currentData(),
            dpi=self.dpi.value(),
            jpg_quality=self.quality.value(),
            gray=self.gray.isChecked(),
            multipage_tiff=self.multi.isChecked(),
        )

    def target(self) -> tuple[Path, str]:
        folder = self.folder.path()
        base = self.base.text().strip()
        if not str(folder) or str(folder) == ".":
            raise FuchsError("Bitte einen Zielordner wählen.")
        if not base or any(c in base for c in '\\/:*?"<>|'):
            raise FuchsError("Bitte einen gültigen Dateinamen angeben.")
        return folder, base


# ---- Bilder → PDF -----------------------------------------------------------------------


class ImagesToPdfDialog(QDialog):
    def __init__(self, files: list[Path], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Bilder zu PDF")
        self.setMinimumSize(520, 420)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        for f in files:
            self._add(f)
        add = QPushButton("Hinzufügen …")
        add.clicked.connect(self._browse)
        remove = QPushButton("Entfernen")
        remove.clicked.connect(
            lambda: [self.list.takeItem(self.list.row(i)) for i in self.list.selectedItems()]
        )
        sort = QPushButton("Nach Name sortieren")
        sort.clicked.connect(lambda: self.list.sortItems())
        side = QVBoxLayout()
        for b in (add, remove, sort):
            side.addWidget(b)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(side)
        self.size = QComboBox()
        for key, label in (
            ("image", "Wie das Bild"),
            ("a4", "A4"),
            ("letter", "Letter"),
            ("a5", "A5"),
        ):
            self.size.addItem(label, key)
        self.margin = QDoubleSpinBox(minimum=0, maximum=50, value=10, decimals=0)
        self.margin.setSuffix(" mm")
        self.size.currentIndexChanged.connect(
            lambda _i: self.margin.setEnabled(self.size.currentData() != "image")
        )
        self.margin.setEnabled(False)
        form = QFormLayout()
        form.addRow("Seitengrösse", self.size)
        form.addRow("Rand", self.margin)
        lay = QVBoxLayout(self)
        lay.addLayout(row, 1)
        lay.addWidget(
            _hint(
                "Reihenfolge per Ziehen ändern. Mehrseitige TIFF-Dateien ergeben "
                "mehrere Seiten. Breite Bilder kommen auf A4/Letter ins Querformat."
            )
        )
        lay.addLayout(form)
        lay.addWidget(_buttons(self, "PDF erstellen"))

    def _add(self, path: Path) -> None:
        item = QListWidgetItem(path.name)
        item.setToolTip(str(path))
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        self.list.addItem(item)

    def _browse(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Bilder hinzufügen", "", IMAGE_FILTER)
        for f in files:
            self._add(Path(f))

    def files(self) -> list[Path]:
        return [
            Path(self.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list.count())
        ]

    def options(self) -> convert.ImagesToPdf:
        return convert.ImagesToPdf(self.size.currentData(), self.margin.value())


# ---- PDF → Text -------------------------------------------------------------------------


class ExportTextDialog(QDialog):
    def __init__(self, page_count: int, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Als Text exportieren")
        self.marks = QCheckBox("Seitenüberschriften einfügen („===== Seite 1 =====“)")
        self.marks.setChecked(True)
        self.layout_keep = QCheckBox("Leerzeichen und Einrückungen erhalten")
        self.range = PageRangeBox(page_count, current)
        lay = QVBoxLayout(self)
        lay.addWidget(self.marks)
        lay.addWidget(self.layout_keep)
        lay.addWidget(self.range)
        lay.addWidget(
            _hint(
                "Gespeichert wird als UTF-8-Textdatei. Gescannte Seiten enthalten "
                "erst nach der Texterkennung Text."
            )
        )
        lay.addWidget(_buttons(self, "Exportieren …"))


# ---- Komprimieren -----------------------------------------------------------------------


class CompressDialog(QDialog):
    def __init__(self, encrypted: bool, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDF komprimieren")
        self.group = QButtonGroup(self)
        self.radios: dict[str, QRadioButton] = {}
        lay = QVBoxLayout(self)
        box = QGroupBox("Bildqualität")
        bl = QVBoxLayout(box)
        for key, label in convert.QUALITY_NAMES.items():
            rb = QRadioButton(label)
            self.group.addButton(rb)
            self.radios[key] = rb
            bl.addWidget(rb)
        self.radios["medium"].setChecked(True)
        self.custom = QRadioButton("Eigene Einstellung")
        self.group.addButton(self.custom)
        bl.addWidget(self.custom)
        crow = QHBoxLayout()
        self.dpi = QSpinBox(minimum=36, maximum=600, singleStep=10, value=150)
        self.dpi.setSuffix(" dpi")
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(10, 100)
        self.quality.setValue(70)
        self.q_label = QLabel("70 %")
        self.quality.valueChanged.connect(lambda v: self.q_label.setText(f"{v} %"))
        crow.addWidget(self.dpi)
        crow.addWidget(QLabel("JPG-Qualität"))
        crow.addWidget(self.quality, 1)
        crow.addWidget(self.q_label)
        self.custom_row = QWidget()
        self.custom_row.setLayout(crow)
        self.custom_row.setEnabled(False)
        self.custom.toggled.connect(self.custom_row.setEnabled)
        bl.addWidget(self.custom_row)
        lay.addWidget(box)
        lay.addWidget(
            _hint(
                "Bilder über der Zielauflösung werden verkleinert und neu als JPG "
                "gespeichert; Text und Vektorgrafik bleiben scharf. Gespeichert wird "
                "eine neue Datei, das Original bleibt unverändert."
            )
        )
        if encrypted:
            lay.addWidget(_hint("Hinweis: Die komprimierte Kopie ist nicht passwortgeschützt."))
        lay.addWidget(_buttons(self, "Komprimieren …"))

    def preset(self) -> tuple[str, tuple[int, int] | None]:
        if self.custom.isChecked():
            return "medium", (self.dpi.value(), self.quality.value())
        return next(k for k, rb in self.radios.items() if rb.isChecked()), None


# ---- Vergleichen ------------------------------------------------------------------------


class CompareDialog(QDialog):
    def __init__(self, current: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDFs vergleichen")
        self.a = FileField(current, "Älteres PDF wählen")
        self.b = FileField("", "Neueres PDF wählen")
        self.ignore_case = QCheckBox("Gross-/Kleinschreibung ignorieren")
        form = QFormLayout()
        form.addRow("Alt (links)", self.a)
        form.addRow("Neu (rechts)", self.b)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.ignore_case)
        lay.addWidget(
            _hint(
                "PDFuchs vergleicht den Text Wort für Wort und erstellt einen Bericht "
                "mit beiden Fassungen nebeneinander: rot = entfernt, grün = neu, "
                "orange = geändert. Bilder und Layout werden nicht verglichen."
            )
        )
        lay.addWidget(_buttons(self, "Vergleichen"))
        self.resize(560, self.sizeHint().height())

    def paths(self) -> tuple[Path, Path]:
        a, b = self.a.path(), self.b.path()
        for p, label in ((a, "das alte"), (b, "das neue")):
            if not str(p) or str(p) == "." or not p.is_file():
                raise FuchsError(f"Bitte {label} PDF wählen.")
        if a.resolve() == b.resolve():
            raise FuchsError("Bitte zwei verschiedene Dateien wählen.")
        return a, b


# ---- Stapelverarbeitung -----------------------------------------------------------------


class BatchDialog(QDialog):
    def __init__(self, folder: str, parent=None, preferred: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Stapelverarbeitung")
        self.source = FolderField(folder, "Ordner mit PDFs")
        self.recursive = QCheckBox("Unterordner einbeziehen")
        self.do_ocr = QCheckBox("Texterkennung (OCR) – Seiten ohne Text durchsuchbar machen")
        self.ocr_lang = QComboBox()
        langs = ocr.available_languages()
        if {"deu", "eng"} <= set(langs):
            self.ocr_lang.addItem("Deutsch + Englisch", "deu+eng")
        for lang in langs:
            self.ocr_lang.addItem(lang, lang)
        if preferred:
            self.ocr_lang.setCurrentIndex(max(0, self.ocr_lang.findData(preferred)))
        if not langs:
            self.do_ocr.setEnabled(False)
            self.do_ocr.setText("Texterkennung (Sprachdaten fehlen)")
        self.do_wm = QCheckBox("Wasserzeichen")
        self.wm_text = QLineEdit("VERTRAULICH")
        self.wm_opacity = QSpinBox(minimum=5, maximum=100, value=25)
        self.wm_opacity.setSuffix(" % Deckkraft")
        self.do_compress = QCheckBox("Komprimieren")
        self.quality = QComboBox()
        for key, label in convert.QUALITY_NAMES.items():
            self.quality.addItem(label, key)
        self.quality.setCurrentIndex(1)
        steps = QGroupBox("Arbeitsschritte (in dieser Reihenfolge)")
        sl = QFormLayout(steps)
        sl.addRow(self.do_ocr)
        sl.addRow("    Sprache", self.ocr_lang)
        sl.addRow(self.do_wm)
        wrow = QHBoxLayout()
        wrow.addWidget(self.wm_text, 1)
        wrow.addWidget(self.wm_opacity)
        sl.addRow("    Text", wrow)
        sl.addRow(self.do_compress)
        sl.addRow("    Qualität", self.quality)
        self.target = FolderField(
            str(Path(folder) / "PDFuchs-Ausgabe") if folder else "", "Ausgabeordner"
        )
        self.suffix = QLineEdit("")
        self.suffix.setPlaceholderText("z. B. _bearbeitet (nötig, wenn Ausgabe = Quellordner)")
        self.overwrite = QCheckBox("Vorhandene Dateien im Ausgabeordner überschreiben")
        form = QFormLayout()
        form.addRow("Quellordner", self.source)
        form.addRow("", self.recursive)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(steps)
        out = QFormLayout()
        out.addRow("Ausgabeordner", self.target)
        out.addRow("Namenszusatz", self.suffix)
        out.addRow("", self.overwrite)
        lay.addLayout(out)
        lay.addWidget(
            _hint(
                "Die Originale werden nie verändert. Beschädigte oder "
                "passwortgeschützte Dateien werden übersprungen und am Ende "
                "aufgelistet."
            )
        )
        lay.addWidget(_buttons(self, "Starten"))
        self.resize(580, self.sizeHint().height())

    def job(self) -> batch.BatchJob:
        src = self.source.path()
        if not str(src) or str(src) == ".":
            raise FuchsError("Bitte einen Quellordner wählen.")
        tgt = self.target.path()
        if not str(tgt) or str(tgt) == ".":
            raise FuchsError("Bitte einen Ausgabeordner wählen.")
        wm = None
        if self.do_wm.isChecked():
            if not self.wm_text.text().strip():
                raise FuchsError("Bitte einen Text für das Wasserzeichen eingeben.")
            wm = content.Watermark(
                text=self.wm_text.text().strip(), opacity=self.wm_opacity.value() / 100
            )
        job = batch.BatchJob(
            source=src,
            target=tgt,
            recursive=self.recursive.isChecked(),
            do_ocr=self.do_ocr.isChecked(),
            ocr_languages=self.ocr_lang.currentData() or ocr.DEFAULT_LANGUAGES,
            watermark=wm,
            compress=self.quality.currentData() if self.do_compress.isChecked() else None,
            suffix=self.suffix.text().strip(),
            overwrite=self.overwrite.isChecked(),
        )
        job.validate()
        return job

    def accept(self) -> None:
        try:
            self.job()
        except FuchsError as exc:
            QMessageBox.warning(self, "Stapelverarbeitung", exc.user_message)
            return
        super().accept()


class BatchReportDialog(QDialog):
    def __init__(self, report: batch.BatchReport, target: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Stapelverarbeitung – Ergebnis")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Datei", "Ergebnis"])
        self.tree.setColumnWidth(0, 260)
        for r in report.results:
            if r.error:
                msg = "✗ " + r.error
            elif r.skipped:
                msg = "– übersprungen: " + r.skipped
            else:
                msg = "✓ " + _size(r.before) + " → " + _size(r.after)
                if r.ocr_words:
                    msg += f", {r.ocr_words} Wörter erkannt"
            item = QTreeWidgetItem([r.source.name, msg])
            item.setToolTip(0, str(r.source))
            self.tree.addTopLevelItem(item)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(report.summary() + "."))
        lay.addWidget(self.tree)
        box = QDialogButtonBox()
        self.open_btn = box.addButton(
            "Ausgabeordner öffnen", QDialogButtonBox.ButtonRole.ActionRole
        )
        close = box.addButton("Schliessen", QDialogButtonBox.ButtonRole.RejectRole)
        close.clicked.connect(self.reject)
        self.target = target
        lay.addWidget(box)
        self.resize(640, 420)


def _size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    return f"{max(1, round(n / 1024))} KB"


def size_text(n: int) -> str:
    return _size(n)
