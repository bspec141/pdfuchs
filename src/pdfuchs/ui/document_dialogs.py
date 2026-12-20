"""Dialoge für Phase 3: Link, Kopf-/Fusszeile/Seitenzahlen/Bates, Wasserzeichen, Reduzieren."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core import content as ct
from pdfuchs.core.errors import FuchsError
from pdfuchs.core.pages import parse_page_ranges
from pdfuchs.core.text_edit import available_new_text_families


class ColorButton(QPushButton):
    def __init__(self, color: tuple[float, float, float], parent=None) -> None:
        super().__init__(parent)
        self.setFixedWidth(64)
        self.set_color(color)
        self.clicked.connect(self._pick)

    def set_color(self, color) -> None:
        self.color = tuple(color)
        self.setStyleSheet(
            f"background: {QColor.fromRgbF(*self.color).name()};"
            " border-radius: 4px; min-height: 22px;"
        )

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor.fromRgbF(*self.color), self, "Farbe wählen")
        if c.isValid():
            self.set_color((c.redF(), c.greenF(), c.blueF()))


class PageRangeBox(QGroupBox):
    """Alle Seiten / aktuelle Seite / Bereich."""

    def __init__(self, page_count: int, current: int, parent=None) -> None:
        super().__init__("Seiten", parent)
        self.page_count = page_count
        self.current = current
        self.all = QRadioButton("Alle Seiten")
        self.cur = QRadioButton(f"Aktuelle Seite ({current + 1})")
        self.rng = QRadioButton("Bereich:")
        self.field = QLineEdit()
        self.field.setPlaceholderText(f"z. B. 1-3, 5 (von {page_count})")
        self.field.textEdited.connect(lambda _t: self.rng.setChecked(True))
        self.all.setChecked(True)
        grp = QButtonGroup(self)
        for b in (self.all, self.cur, self.rng):
            grp.addButton(b)
        row = QHBoxLayout()
        row.addWidget(self.rng)
        row.addWidget(self.field, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(self.all)
        lay.addWidget(self.cur)
        lay.addLayout(row)

    def pages(self) -> list[int]:
        if self.all.isChecked():
            return list(range(self.page_count))
        if self.cur.isChecked():
            return [self.current]
        return parse_page_ranges(self.field.text(), self.page_count)


class LinkDialog(QDialog):
    def __init__(self, page_count: int, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Link einfügen")
        self.page_count = page_count
        self.web = QRadioButton("Webseite oder E-Mail")
        self.page = QRadioButton("Seite in diesem Dokument")
        self.web.setChecked(True)
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://… oder name@beispiel.ch")
        self.target = QSpinBox(minimum=1, maximum=max(1, page_count), value=current + 1)
        self.url.textEdited.connect(lambda _t: self.web.setChecked(True))
        self.target.valueChanged.connect(lambda _v: self.page.setChecked(True))
        self.error = QLabel(objectName="errorText")
        form = QFormLayout()
        form.addRow(self.web, self.url)
        form.addRow(self.page, self.target)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Einfügen")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.error)
        lay.addWidget(buttons)

    def _accept(self) -> None:
        if self.web.isChecked():
            try:
                ct.normalize_uri(self.url.text())
            except FuchsError as exc:
                self.error.setText(exc.user_message)
                return
        self.accept()

    def result_target(self) -> tuple[str | None, int | None]:
        if self.web.isChecked():
            return self.url.text().strip(), None
        return None, self.target.value() - 1


class HeaderFooterDialog(QDialog):
    """Kopf-/Fusszeilen mit Platzhaltern; dient auch für Seitenzahlen und Bates."""

    def __init__(self, page_count: int, current: int, mode: str = "header", parent=None) -> None:
        super().__init__(parent)
        titles = {
            "header": "Kopf- und Fusszeile",
            "numbers": "Seitenzahlen",
            "bates": "Bates-Nummerierung",
        }
        self.setWindowTitle(titles.get(mode, titles["header"]))
        self.setMinimumWidth(620)
        self.fields: dict[str, QLineEdit] = {}
        grid = QGridLayout()
        grid.addWidget(QLabel("Links"), 0, 1)
        grid.addWidget(QLabel("Mitte"), 0, 2)
        grid.addWidget(QLabel("Rechts"), 0, 3)
        for row, vert in ((1, "top"), (2, "bottom")):
            grid.addWidget(QLabel("Oben" if vert == "top" else "Unten"), row, 0)
            for col, horiz in ((1, "left"), (2, "center"), (3, "right")):
                f = QLineEdit()
                key = f"{vert}_{horiz}"
                f.setPlaceholderText("–")
                self.fields[key] = f
                grid.addWidget(f, row, col)
        token_btn = QToolButton(text="Platzhalter einfügen")
        token_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(token_btn)
        for token, label in ct.TOKENS.items():
            menu.addAction(f"{label}  {token}", lambda t=token: self._insert_token(t))
        token_btn.setMenu(menu)
        self._last_focus: QLineEdit = self.fields["bottom_center"]
        for f in self.fields.values():
            f.installEventFilter(self)

        self.family = QComboBox()
        for key, label in available_new_text_families():
            self.family.addItem(label, key)
        self.size = QDoubleSpinBox(minimum=5, maximum=48, value=9, decimals=1, suffix=" pt")
        self.color = ColorButton((0.2, 0.2, 0.2))
        self.margin = QDoubleSpinBox(minimum=0, maximum=80, value=10, decimals=1, suffix=" mm")
        self.first = QSpinBox(minimum=-9999, maximum=999999, value=1)
        style = QFormLayout()
        style.addRow("Schrift", self.family)
        style.addRow("Grösse", self.size)
        style.addRow("Farbe", self.color)
        style.addRow("Randabstand", self.margin)
        style.addRow("Erste Seitenzahl", self.first)

        self.bates = QGroupBox("Bates-Nummer ({bates})")
        bf = QFormLayout(self.bates)
        self.prefix = QLineEdit()
        self.prefix.setPlaceholderText("z. B. KLAGE-")
        self.suffix = QLineEdit()
        self.start = QSpinBox(minimum=0, maximum=10**9 - 1, value=1)
        self.digits = QSpinBox(minimum=1, maximum=12, value=6)
        bf.addRow("Präfix", self.prefix)
        bf.addRow("Startnummer", self.start)
        bf.addRow("Stellen", self.digits)
        bf.addRow("Suffix", self.suffix)

        self.range = PageRangeBox(page_count, current)
        hint = QLabel(
            "Der Text wird fest in die Seiten geschrieben (rückgängig mit Ctrl+Z). "
            "Platzhalter: {seite}, {seiten}, {datum}, {datei}, {bates}."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        self.error = QLabel(objectName="errorText")
        self.error.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Anwenden")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        side = QHBoxLayout()
        side.addLayout(style, 1)
        right = QVBoxLayout()
        right.addWidget(self.bates)
        right.addWidget(self.range)
        side.addLayout(right, 1)
        lay = QVBoxLayout(self)
        lay.addLayout(grid)
        lay.addWidget(token_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(side)
        lay.addWidget(hint)
        lay.addWidget(self.error)
        lay.addWidget(buttons)

        if mode == "numbers":
            self.fields["bottom_center"].setText("Seite {seite} von {seiten}")
            self.bates.hide()
        elif mode == "bates":
            self.fields["bottom_right"].setText("{bates}")
            self._last_focus = self.fields["bottom_right"]
        else:
            self.bates.setVisible(True)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == event.Type.FocusIn and isinstance(obj, QLineEdit):
            self._last_focus = obj
        return super().eventFilter(obj, event)

    def _insert_token(self, token: str) -> None:
        self._last_focus.insert(token)
        self._last_focus.setFocus()

    def spec(self) -> ct.HeaderFooter:
        return ct.HeaderFooter(
            texts={k: f.text() for k, f in self.fields.items() if f.text().strip()},
            fontsize=self.size.value(),
            color=self.color.color,
            family=self.family.currentData() or "arial",
            margin_mm=self.margin.value(),
            first_number=self.first.value(),
            bates_prefix=self.prefix.text(),
            bates_suffix=self.suffix.text(),
            bates_start=self.start.value(),
            bates_digits=self.digits.value(),
        )

    def _accept(self) -> None:
        if self.spec().is_empty():
            self.error.setText("Bitte mindestens ein Feld ausfüllen.")
            return
        try:
            self.range.pages()
        except FuchsError as exc:
            self.error.setText(exc.user_message)
            return
        self.accept()


class WatermarkDialog(QDialog):
    def __init__(self, page_count: int, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Wasserzeichen")
        self.setMinimumWidth(460)
        self.use_text = QRadioButton("Text")
        self.use_image = QRadioButton("Bild")
        self.use_text.setChecked(True)
        self.text = QPlainTextEdit("VERTRAULICH")
        self.text.setMaximumHeight(64)
        self.image = QLineEdit()
        self.image.setPlaceholderText("Bilddatei wählen …")
        browse = QPushButton("Durchsuchen …")
        browse.clicked.connect(self._browse)
        img_row = QHBoxLayout()
        img_row.addWidget(self.image, 1)
        img_row.addWidget(browse)
        self.family = QComboBox()
        for key, label in available_new_text_families():
            self.family.addItem(label, key)
        self.size = QDoubleSpinBox(minimum=8, maximum=400, value=72, decimals=0, suffix=" pt")
        self.color = ColorButton((0.75, 0.1, 0.1))
        self.angle = QSpinBox(minimum=-180, maximum=180, value=45, suffix=" °")
        self.opacity = QSlider(Qt.Orientation.Horizontal, minimum=5, maximum=100, value=25)
        self.opacity_label = QLabel("25 %")
        self.opacity.valueChanged.connect(lambda v: self.opacity_label.setText(f"{v} %"))
        op_row = QHBoxLayout()
        op_row.addWidget(self.opacity, 1)
        op_row.addWidget(self.opacity_label)
        self.scale = QSpinBox(minimum=5, maximum=100, value=50, suffix=" % der Seitenbreite")
        self.behind = QCheckBox("Hinter den Seiteninhalt legen")
        self.range = PageRangeBox(page_count, current)
        self.error = QLabel(objectName="errorText")
        self.error.setWordWrap(True)

        self.text_box = QWidget()
        tf = QFormLayout(self.text_box)
        tf.setContentsMargins(0, 0, 0, 0)
        tf.addRow("Text", self.text)
        tf.addRow("Schrift", self.family)
        tf.addRow("Grösse", self.size)
        tf.addRow("Farbe", self.color)
        tf.addRow("Drehung", self.angle)
        self.image_box = QWidget()
        imf = QFormLayout(self.image_box)
        imf.setContentsMargins(0, 0, 0, 0)
        imf.addRow("Bild", img_row)
        imf.addRow("Breite", self.scale)
        self.image_box.hide()
        self.use_text.toggled.connect(self._switch)

        kind = QHBoxLayout()
        kind.addWidget(self.use_text)
        kind.addWidget(self.use_image)
        kind.addStretch(1)
        common = QFormLayout()
        common.addRow("Deckkraft", op_row)
        common.addRow("", self.behind)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Anwenden")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(kind)
        lay.addWidget(self.text_box)
        lay.addWidget(self.image_box)
        lay.addLayout(common)
        lay.addWidget(self.range)
        lay.addWidget(self.error)
        lay.addWidget(buttons)

    def _switch(self, text_mode: bool) -> None:
        self.text_box.setVisible(text_mode)
        self.image_box.setVisible(not text_mode)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Bild wählen", "", "Bilder (*.png *.jpg *.jpeg *.bmp *.gif *.tif)"
        )
        if path:
            self.image.setText(path)
            self.use_image.setChecked(True)

    def watermark(self) -> ct.Watermark:
        if self.use_image.isChecked():
            return ct.Watermark(
                image=self.image.text().strip(),
                opacity=self.opacity.value() / 100,
                behind=self.behind.isChecked(),
                image_scale=self.scale.value() / 100,
            )
        return ct.Watermark(
            text=self.text.toPlainText(),
            fontsize=self.size.value(),
            color=self.color.color,
            opacity=self.opacity.value() / 100,
            angle=self.angle.value(),
            behind=self.behind.isChecked(),
            family=self.family.currentData() or "arial",
        )

    def _accept(self) -> None:
        wm = self.watermark()
        if wm.image:
            try:
                ct.load_pixmap(wm.image)
            except FuchsError as exc:
                self.error.setText(exc.user_message)
                return
        elif not wm.text.strip():
            self.error.setText("Bitte einen Text eingeben oder ein Bild wählen.")
            return
        try:
            self.range.pages()
        except FuchsError as exc:
            self.error.setText(exc.user_message)
            return
        self.accept()


class FlattenDialog(QDialog):
    def __init__(self, field_count: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Formular reduzieren")
        info = QLabel(
            f"Die {field_count} Formularfelder werden mit ihren aktuellen Werten fest in die "
            "Seiten eingebrannt und sind danach nicht mehr ausfüllbar.\n"
            "Rückgängig machen ist mit Ctrl+Z möglich, solange das Dokument geöffnet ist."
            if field_count
            else "Das Dokument enthält keine Formularfelder. Es können nur Kommentare eingebrannt "
            "werden."
        )
        info.setWordWrap(True)
        self.comments = QCheckBox("Kommentare ebenfalls einbrennen")
        self.comments.setChecked(field_count == 0)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Reduzieren")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(info)
        lay.addWidget(self.comments)
        lay.addWidget(buttons)
