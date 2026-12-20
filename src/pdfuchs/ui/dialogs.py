"""Dialoge für Seitenwerkzeuge: Zusammenführen, Teilen, Extrahieren, Zuschneiden, Passwort."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core.errors import FuchsError
from pdfuchs.core.pages import (
    MM,
    format_page_ranges,
    parse_page_ranges,
    plan_split_every,
    plan_split_ranges,
)

PDF_FILTER = "PDF-Dateien (*.pdf)"


def _buttons(dialog: QDialog, ok_text: str) -> QDialogButtonBox:
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    box.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def _error_label() -> QLabel:
    label = QLabel()
    label.setObjectName("errorText")
    label.setWordWrap(True)
    label.hide()
    return label


def ask_password(parent: QWidget, name: str, wrong: bool = False) -> str | None:
    text = (
        f"Das Passwort war falsch. Bitte erneut eingeben für „{name}“:"
        if wrong
        else f"„{name}“ ist passwortgeschützt. Passwort:"
    )
    pw, ok = QInputDialog.getText(parent, "Passwort", text, QLineEdit.EchoMode.Password)
    return pw if ok else None


INSERT_POSITIONS = ["Nach der aktuellen Seite", "Vor der aktuellen Seite", "Am Anfang", "Am Ende"]


def ask_insert_position(parent: QWidget, current: int, count: int) -> int | None:
    choice, ok = QInputDialog.getItem(
        parent, "Einfügen", "Wo sollen die Seiten eingefügt werden?", INSERT_POSITIONS, 0, False
    )
    if not ok:
        return None
    return {
        INSERT_POSITIONS[0]: current + 1,
        INSERT_POSITIONS[1]: current,
        INSERT_POSITIONS[2]: 0,
        INSERT_POSITIONS[3]: count,
    }[choice]


class MergeDialog(QDialog):
    def __init__(self, parent=None, initial: list[Path] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDFs zusammenführen")
        self.setMinimumSize(520, 380)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        for p in initial or []:
            self._add(p)
        add = QPushButton("Hinzufügen …")
        remove = QPushButton("Entfernen")
        up = QPushButton("Nach oben")
        down = QPushButton("Nach unten")
        add.clicked.connect(self._browse)
        remove.clicked.connect(self._remove)
        up.clicked.connect(lambda: self._shift(-1))
        down.clicked.connect(lambda: self._shift(1))
        side = QVBoxLayout()
        for b in (add, remove, up, down):
            side.addWidget(b)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(side)
        hint = QLabel("Reihenfolge per Ziehen oder mit den Knöpfen ändern.")
        hint.setObjectName("hint")
        self.error = _error_label()
        layout = QVBoxLayout(self)
        layout.addLayout(row, 1)
        layout.addWidget(hint)
        layout.addWidget(self.error)
        layout.addWidget(_buttons(self, "Zusammenführen …"))

    def _add(self, path: Path) -> None:
        item = QListWidgetItem(path.name)
        item.setToolTip(str(path))
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        self.list.addItem(item)

    def _browse(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "PDFs hinzufügen", "", PDF_FILTER)
        for f in files:
            self._add(Path(f))

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _shift(self, delta: int) -> None:
        row = self.list.currentRow()
        new = row + delta
        if row < 0 or not 0 <= new < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(new, item)
        self.list.setCurrentRow(new)

    def files(self) -> list[Path]:
        return [
            Path(self.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list.count())
        ]

    def accept(self) -> None:
        if len(self.files()) < 2:
            self.error.setText("Bitte mindestens zwei PDFs hinzufügen.")
            self.error.show()
            return
        super().accept()


class SplitDialog(QDialog):
    def __init__(self, page_count: int, default_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDF teilen")
        self.setMinimumWidth(460)
        self.page_count = page_count
        self.parts: list[list[int]] = []
        self.rb_every = QRadioButton("Alle")
        self.rb_ranges = QRadioButton("Nach Bereichen")
        self.rb_every.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.rb_every)
        group.addButton(self.rb_ranges)
        self.every = QSpinBox(minimum=1, maximum=max(1, page_count), value=1)
        self.ranges = QLineEdit(placeholderText="z. B. 1-3; 4-10; 11-")
        self.ranges.setEnabled(False)
        self.rb_ranges.toggled.connect(self.ranges.setEnabled)
        self.rb_every.toggled.connect(self.every.setEnabled)
        self.folder = QLineEdit(str(default_dir))
        browse = QPushButton("…")
        browse.setFixedWidth(36)
        browse.clicked.connect(self._browse)

        grid = QGridLayout()
        grid.addWidget(self.rb_every, 0, 0)
        every_row = QHBoxLayout()
        every_row.addWidget(self.every)
        every_row.addWidget(QLabel("Seiten eine neue Datei"))
        every_row.addStretch(1)
        grid.addLayout(every_row, 0, 1)
        grid.addWidget(self.rb_ranges, 1, 0)
        grid.addWidget(self.ranges, 1, 1)
        hint = QLabel("Jede durch Semikolon getrennte Gruppe wird eine Datei.")
        hint.setObjectName("hint")
        grid.addWidget(hint, 2, 1)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(browse)
        grid.addWidget(QLabel("Zielordner"), 3, 0)
        grid.addLayout(folder_row, 3, 1)
        self.error = _error_label()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Das Dokument hat {page_count} Seiten."))
        layout.addLayout(grid)
        layout.addWidget(self.error)
        layout.addWidget(_buttons(self, "Teilen"))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Zielordner", self.folder.text())
        if d:
            self.folder.setText(d)

    def out_dir(self) -> Path:
        return Path(self.folder.text().strip())

    def accept(self) -> None:
        try:
            if self.rb_every.isChecked():
                self.parts = plan_split_every(self.page_count, self.every.value())
            else:
                self.parts = plan_split_ranges(self.ranges.text(), self.page_count)
            if not self.out_dir().is_dir():
                raise FuchsError("Der Zielordner existiert nicht.")
        except FuchsError as exc:
            self.error.setText(exc.user_message)
            self.error.show()
            return
        super().accept()


class PageRangeDialog(QDialog):
    """Fragt nach einem Seitenbereich (für Extrahieren u. Ä.)."""

    def __init__(
        self, title: str, ok_text: str, page_count: int, preselect: list[int], parent=None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        self.page_count = page_count
        self.pages: list[int] = []
        self.field = QLineEdit(format_page_ranges(preselect))
        self.field.setPlaceholderText("z. B. 1-3, 5")
        self.error = _error_label()
        form = QFormLayout()
        form.addRow(f"Seiten (1–{page_count})", self.field)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error)
        layout.addWidget(_buttons(self, ok_text))

    def accept(self) -> None:
        try:
            self.pages = parse_page_ranges(self.field.text(), self.page_count)
        except FuchsError as exc:
            self.error.setText(exc.user_message)
            self.error.show()
            return
        super().accept()


class CropDialog(QDialog):
    def __init__(self, page_count: int, preselect: list[int], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Seiten zuschneiden")
        self.setMinimumWidth(400)
        self.page_count = page_count
        self.pages: list[int] = []
        self.reset = False
        self.spins: dict[str, QDoubleSpinBox] = {}
        form = QFormLayout()
        self.field = QLineEdit(format_page_ranges(preselect))
        form.addRow(f"Seiten (1–{page_count})", self.field)
        for key, label in (
            ("left", "Links"),
            ("top", "Oben"),
            ("right", "Rechts"),
            ("bottom", "Unten"),
        ):
            spin = QDoubleSpinBox(minimum=0, maximum=500, decimals=1, singleStep=1, suffix=" mm")
            self.spins[key] = spin
            form.addRow(label, spin)
        hint = QLabel(
            "Ränder beziehen sich auf die Seite, wie sie angezeigt wird. Der Zuschnitt "
            "blendet Inhalte aus; er entfernt sie nicht aus der Datei."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        self.error = _error_label()
        box = _buttons(self, "Zuschneiden")
        reset = box.addButton("Zuschnitt entfernen", QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(self._reset)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(self.error)
        layout.addWidget(box)

    def margins_pt(self) -> tuple[float, float, float, float]:
        s = self.spins
        return tuple(s[k].value() * MM for k in ("left", "top", "right", "bottom"))

    def _parse(self) -> bool:
        try:
            self.pages = parse_page_ranges(self.field.text(), self.page_count)
        except FuchsError as exc:
            self.error.setText(exc.user_message)
            self.error.show()
            return False
        return True

    def _reset(self) -> None:
        if self._parse():
            self.reset = True
            super().accept()

    def accept(self) -> None:
        if not self._parse():
            return
        if not any(self.margins_pt()):
            self.error.setText("Bitte mindestens einen Rand grösser als 0 mm angeben.")
            self.error.show()
            return
        super().accept()
