"""Rechts: Stil des aktiven Werkzeugs bzw. Eigenschaften des gewählten Kommentars.
Links (Seitenleiste): Liste aller Kommentare."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pymupdf
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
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
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core import annotations as an
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.settings import config_dir
from pdfuchs.ui.theme import ACCENT
from pdfuchs.ui.tools import TOOLS, StampChoice, ToolContext, ToolController

SWATCHES = ["#FFD91A", "#7ED957", "#4FC3F7", "#F48FB1", "#E53935", "#1E88E5", "#43A047", "#111111"]
NO_STYLE_TOOLS = {"select", "hand"}
WIDTH_TOOLS = {"ink", "rect", "circle", "line", "arrow", "distance", "area", "textbox"}
FONT_TOOLS = {"textbox", "distance", "area"}


def _to_rgb(c: QColor) -> tuple[float, float, float]:
    return (c.redF(), c.greenF(), c.blueF())


class StyleEditor(QWidget):
    """Farbe, Deckkraft, Linienbreite, Schriftgrösse."""

    colorChosen = Signal(tuple)
    opacityChosen = Signal(float)
    widthChosen = Signal(float)
    fontsizeChosen = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        grid = QGridLayout()
        grid.setSpacing(4)
        self.swatches: list[QToolButton] = []
        for i, hexcol in enumerate(SWATCHES):
            b = QToolButton()
            b.setFixedSize(24, 24)
            b.setToolTip(hexcol)
            b.setStyleSheet(
                f"QToolButton {{ background: {hexcol}; border-radius: 12px;"
                " border: 2px solid rgba(128,128,128,90); }"
                f"QToolButton:hover {{ border-color: {ACCENT}; }}"
            )
            b.clicked.connect(lambda _c=False, h=hexcol: self.colorChosen.emit(_to_rgb(QColor(h))))
            grid.addWidget(b, 0, i)
            self.swatches.append(b)
        more = QToolButton(text="…", toolTip="Eigene Farbe")
        more.setFixedSize(22, 22)
        more.clicked.connect(self._custom)
        self.current = QLabel()
        self.current.setFixedSize(22, 22)
        self.current.setToolTip("Aktuelle Farbe")
        cur_row = QHBoxLayout()
        cur_row.addWidget(self.current)
        cur_row.addWidget(more)
        cur_row.addStretch(1)
        grid.setColumnStretch(len(SWATCHES), 1)

        self.opacity = QSlider(Qt.Orientation.Horizontal, minimum=10, maximum=100)
        self.opacity.sliderReleased.connect(
            lambda: self.opacityChosen.emit(self.opacity.value() / 100)
        )
        self.opacity_label = QLabel()
        self.opacity.valueChanged.connect(lambda v: self.opacity_label.setText(f"{v} %"))
        self.width = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.5, decimals=1, suffix=" pt")
        self.width.editingFinished.connect(lambda: self.widthChosen.emit(self.width.value()))
        self.fontsize = QDoubleSpinBox(
            minimum=6, maximum=96, singleStep=1, decimals=0, suffix=" pt"
        )
        for spin in (self.width, self.fontsize):
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.fontsize.editingFinished.connect(
            lambda: self.fontsizeChosen.emit(self.fontsize.value())
        )

        op_row = QHBoxLayout()
        op_row.addWidget(self.opacity, 1)
        op_row.addWidget(self.opacity_label)
        self.form = QFormLayout()
        self.form.addRow("Farbe", cur_row)
        self.form.addRow(grid)
        self.form.addRow("Deckkraft", op_row)
        self.form.addRow("Linienbreite", self.width)
        self.form.addRow("Schriftgrösse", self.fontsize)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.form)

    def _custom(self) -> None:
        c = QColorDialog.getColor(parent=self, title="Farbe wählen")
        if c.isValid():
            self.colorChosen.emit(_to_rgb(c))

    def show_values(
        self,
        color,
        opacity: float,
        width: float | None,
        fontsize: float | None,
        show_width: bool,
        show_font: bool,
    ) -> None:
        hexcol = QColor.fromRgbF(*color).name() if color else "transparent"
        self.current.setStyleSheet(
            f"background: {hexcol}; border-radius: 12px; border: 2px solid {ACCENT};"
        )
        for w in (self.opacity, self.width, self.fontsize):
            w.blockSignals(True)
        self.opacity.setValue(round(opacity * 100))
        self.opacity_label.setText(f"{round(opacity * 100)} %")
        if width is not None:
            self.width.setValue(width)
        if fontsize is not None:
            self.fontsize.setValue(fontsize)
        for w in (self.opacity, self.width, self.fontsize):
            w.blockSignals(False)
        self.form.setRowVisible(3, show_width)
        self.form.setRowVisible(4, show_font)


LIMITS_TEXT = (
    "PDFuchs ersetzt den Absatz an derselben Stelle.\n"
    "• Nachfolgender Inhalt rückt nicht nach.\n"
    "• Gemischte Formatierung wird vereinheitlicht.\n"
    "• Fehlt die Originalschrift, nimmt PDFuchs eine ähnliche Windows-Schrift.\n"
    "• Gescannte Seiten: zuerst Texterkennung (OCR)."
)


class WrapLabel(QLabel):
    """Umbrechendes Label, das immer hoch genug für seinen Text ist (Qt berechnet die Höhe
    umbrochener Labels in verschachtelten Layouts sonst für eine falsche Breite)."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        h = self.heightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)


class TextToolPanel(QWidget):
    """Schrift, Grösse, Farbe für 'Text bearbeiten'. Wirkt auf den offenen Editor oder als
    Voreinstellung für neuen Text."""

    changed = Signal()

    def __init__(self, controller: ToolController, context: ToolContext, parent=None) -> None:
        super().__init__(parent)
        self.ctl = controller
        self.ctx = context
        from pdfuchs.core.text_edit import available_new_text_families

        self.family = QComboBox()
        for key, label in available_new_text_families():
            self.family.addItem(label, key)
        self.bold = QToolButton(text="F", checkable=True, toolTip="Fett")
        self.italic = QToolButton(text="K", checkable=True, toolTip="Kursiv")
        f = self.bold.font()
        f.setBold(True)
        self.bold.setFont(f)
        f = self.italic.font()
        f.setItalic(True)
        self.italic.setFont(f)
        self.size = QDoubleSpinBox(minimum=4, maximum=200, decimals=1, suffix=" pt")
        self.size.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.colors = QHBoxLayout()
        self.colors.setSpacing(4)
        for hexcol in ["#000000", "#444444", "#1E3A8A", "#1E88E5", "#C62828", "#2E7D32"]:
            b = QToolButton()
            b.setFixedSize(20, 20)
            b.setStyleSheet(
                f"QToolButton {{ background: {hexcol}; border-radius: 10px;"
                " border: 2px solid rgba(128,128,128,90); }"
            )
            b.clicked.connect(lambda _c=False, h=hexcol: self._set_color(_to_rgb(QColor(h))))
            self.colors.addWidget(b)
        more = QToolButton(text="…", toolTip="Eigene Farbe")
        more.setFixedSize(20, 20)
        more.clicked.connect(self._custom_color)
        self.colors.addWidget(more)
        self.colors.addStretch(1)
        self.current = QLabel()
        self.current.setFixedSize(20, 20)
        style_row = QHBoxLayout()
        style_row.addWidget(self.family, 1)
        style_row.addWidget(self.bold)
        style_row.addWidget(self.italic)
        form = QFormLayout()
        form.addRow("Schrift", style_row)
        form.addRow("Grösse", self.size)
        color_row = QHBoxLayout()
        color_row.addWidget(self.current)
        color_row.addLayout(self.colors, 1)
        form.addRow("Farbe", color_row)

        self.font_note = QLabel()
        self.font_note.setWordWrap(True)
        self.font_note.setObjectName("propName")
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName("errorText")
        self.commit_btn = QPushButton("Übernehmen")
        self.commit_btn.setToolTip("Text übernehmen (Ctrl+Enter oder Klick neben den Text)")
        self.cancel_btn = QPushButton("Abbrechen")
        self.cancel_btn.setToolTip("Änderung verwerfen (Esc)")
        self.commit_btn.clicked.connect(lambda: self.ctl.text_box and self.ctl.text_box.finish())
        self.cancel_btn.clicked.connect(
            lambda: self.ctl.text_box and self.ctl.text_box.finish(cancel=True)
        )
        self.limits = WrapLabel(LIMITS_TEXT)
        self.limits.setObjectName("panelHint")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(form)
        lay.addWidget(self.font_note)
        lay.addWidget(self.warning)
        btns = QHBoxLayout()
        btns.addWidget(self.commit_btn)
        btns.addWidget(self.cancel_btn)
        lay.addLayout(btns)
        lay.addSpacing(8)
        lay.addWidget(self.limits)

        self.family.currentIndexChanged.connect(lambda _i: self._font_changed())
        self.bold.toggled.connect(lambda _b: self._font_changed())
        self.italic.toggled.connect(lambda _b: self._font_changed())
        self.size.editingFinished.connect(self._size_changed)
        controller.textEditChanged.connect(lambda _s: self.refresh())
        self.refresh()

    def _block(self, on: bool) -> None:
        for w in (self.family, self.bold, self.italic, self.size):
            w.blockSignals(on)

    def refresh(self) -> None:
        from pdfuchs.core.text_edit import font_family_key

        st = self.ctl.text_edit
        self._block(True)
        if st is not None:
            fam, bold, italic = font_family_key(st.font)
            size, color = st.size, st.color
        else:
            t = self.ctx.text
            fam, bold, italic, size, color = t.family, t.bold, t.italic, t.size, t.color
        idx = self.family.findData(fam)
        if idx < 0 and st is not None:
            # Originalschrift (z. B. Garamond) zur Auswahl hinzufügen
            self.family.addItem(st.font.display.replace(" fett", "").replace(" kursiv", ""), fam)
            idx = self.family.count() - 1
        self.family.setCurrentIndex(max(0, idx))
        self.bold.setChecked(bold)
        self.italic.setChecked(italic)
        self.size.setValue(size)
        self._block(False)
        self.current.setStyleSheet(
            f"background: {QColor.fromRgbF(*color).name()};"
            f" border-radius: 10px; border: 2px solid {ACCENT};"
        )
        editing = st is not None
        self.commit_btn.setVisible(editing)
        self.cancel_btn.setVisible(editing)
        if editing and not st.is_new:
            self.font_note.setText(st.font.note)
            warn = []
            if st.block.mixed:
                warn.append("Dieser Absatz hat gemischte Formatierung; sie wird vereinheitlicht.")
            if not st.font.exact:
                warn.append(
                    "Die Originalschrift ist nicht verfügbar; die Ersatzschrift kann "
                    "etwas anders aussehen."
                )
            self.warning.setText("\n".join(warn))
        elif editing:
            self.font_note.setText(f"Neuer Text · {st.font.display}")
            self.warning.setText("")
        else:
            self.font_note.setText(
                "Klick auf vorhandenen Text: bearbeiten.\n"
                "Klick daneben: neuen Text schreiben (Rahmen ziehen = "
                "Zeilenumbruch in dieser Breite)."
            )
            self.warning.setText("")
        self.warning.setVisible(bool(self.warning.text()))

    def _current_font(self):
        from pdfuchs.core.text_edit import new_text_font, resolve_font

        fam = self.family.currentData() or "arial"
        st = self.ctl.text_edit
        if fam.startswith("orig:") and st is not None and st.block is not None:
            return resolve_font(
                st.block.font,
                (16 if self.bold.isChecked() else 0) | (2 if self.italic.isChecked() else 0),
            )
        return new_text_font(fam, self.bold.isChecked(), self.italic.isChecked())

    def _font_changed(self) -> None:
        if self.ctl.text_edit is not None:
            self.ctl.update_text_edit(font=self._current_font())
        else:
            t = self.ctx.text
            t.family = self.family.currentData() or "arial"
            t.bold = self.bold.isChecked()
            t.italic = self.italic.isChecked()
            self.changed.emit()
        self.refresh()

    def _size_changed(self) -> None:
        if self.ctl.text_edit is not None:
            self.ctl.update_text_edit(size=self.size.value())
        else:
            self.ctx.text.size = self.size.value()
            self.changed.emit()

    def _set_color(self, rgb) -> None:
        if self.ctl.text_edit is not None:
            self.ctl.update_text_edit(color=rgb)
        else:
            self.ctx.text.color = rgb
            self.changed.emit()
        self.refresh()

    def _custom_color(self) -> None:
        c = QColorDialog.getColor(parent=self, title="Textfarbe")
        if c.isValid():
            self._set_color(_to_rgb(c))


class FieldPanel(QWidget):
    """Eigenschaften des gewählten Formularfelds (Formularfeld-Werkzeuge)."""

    def __init__(self, controller: ToolController, parent=None) -> None:
        super().__init__(parent)
        self.ctl = controller
        self.name = QLineEdit()
        self.name.editingFinished.connect(lambda: self.ctl.rename_selected_field(self.name.text()))
        self.options = QPlainTextEdit()
        self.options.setPlaceholderText("Ein Eintrag pro Zeile")
        self.options.setMaximumHeight(120)
        self.options_btn = QPushButton("Einträge übernehmen")
        self.options_btn.clicked.connect(
            lambda: self.ctl.set_selected_field_options(self.options.toPlainText().splitlines())
        )
        self.value = QLabel()
        self.value.setWordWrap(True)
        self.delete_btn = QPushButton("Feld löschen")
        self.delete_btn.clicked.connect(self.ctl.delete_selected_field)
        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Wert", self.value)
        self.opt_label = QLabel("Einträge")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(form)
        lay.addWidget(self.opt_label)
        lay.addWidget(self.options)
        lay.addWidget(self.options_btn)
        lay.addSpacing(8)
        lay.addWidget(self.delete_btn)

    def show_field(self, f) -> None:
        self.name.setText(f.name)
        self.value.setText(f.value or "–")
        is_choice = f.kind in ("combobox", "listbox")
        for w in (self.opt_label, self.options, self.options_btn):
            w.setVisible(is_choice)
        if is_choice:
            self.options.setPlainText("\n".join(f.options))


class AnnotationPanel(QWidget):
    """Zeigt entweder den Stil des aktiven Werkzeugs oder den gewählten Kommentar."""

    stampsChanged = Signal()

    def __init__(self, controller: ToolController, context: ToolContext, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("properties")
        self.setMinimumWidth(200)
        self.setMaximumWidth(380)
        self.ctl = controller
        self.ctx = context
        self.title = QLabel(objectName="panelTitle")
        self.subtitle = WrapLabel()
        self.subtitle.setObjectName("panelHint")
        self.style_editor = StyleEditor()
        self.style_editor.colorChosen.connect(self._color)
        self.style_editor.opacityChosen.connect(self._opacity)
        self.style_editor.widthChosen.connect(self._width)
        self.style_editor.fontsizeChosen.connect(self._fontsize)

        # Inhalt (nur bei Auswahl)
        self.content = QPlainTextEdit()
        self.content.setPlaceholderText("Kommentartext …")
        self.content.setMaximumHeight(120)
        self.apply_btn = QPushButton("Text übernehmen")
        self.apply_btn.clicked.connect(
            lambda: self.ctl.set_selected_content(self.content.toPlainText())
        )
        self.delete_btn = QPushButton("Kommentar löschen")
        self.delete_btn.clicked.connect(self.ctl.delete_selected)
        self.content_box = QWidget()
        cb = QVBoxLayout(self.content_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.addWidget(QLabel("Text"))
        cb.addWidget(self.content)
        cb.addWidget(self.apply_btn)
        cb.addSpacing(8)
        cb.addWidget(self.delete_btn)

        # Stempel
        self.stamp_box = QWidget()
        sb = QVBoxLayout(self.stamp_box)
        sb.setContentsMargins(0, 0, 0, 0)
        self.stamp_list = QListWidget()
        self.stamp_list.setObjectName("stampList")
        self.stamp_list.currentRowChanged.connect(self._stamp_selected)
        self.stamp_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.stamp_list.customContextMenuRequested.connect(self._stamp_menu)
        self.stamp_date = QCheckBox("Name und Datum hinzufügen")
        self.stamp_date.toggled.connect(lambda on: setattr(self.ctx, "stamp_with_date", on))
        self.new_text_stamp = QPushButton("Eigener Text-Stempel …")
        self.new_image_stamp = QPushButton("Bild als Stempel …")
        self.new_text_stamp.clicked.connect(self._add_text_stamp)
        self.new_image_stamp.clicked.connect(self._add_image_stamp)
        sb.addWidget(QLabel("Stempel wählen, dann auf die Seite klicken"))
        sb.addWidget(self.stamp_list)
        sb.addWidget(self.stamp_date)
        sb.addWidget(self.new_text_stamp)
        sb.addWidget(self.new_image_stamp)

        # Massstab
        self.scale_box = QWidget()
        sf = QFormLayout(self.scale_box)
        sf.setContentsMargins(0, 0, 0, 0)
        self.scale_paper = QDoubleSpinBox(minimum=0.01, maximum=10000, decimals=2, suffix=" mm")
        self.scale_real = QDoubleSpinBox(minimum=0.0001, maximum=1e7, decimals=4)
        self.scale_unit = QComboBox()
        self.scale_unit.addItems(["mm", "cm", "m", "km", "in", "ft"])
        for w in (self.scale_paper, self.scale_real):
            w.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            w.editingFinished.connect(self._scale_changed)
        self.scale_unit.currentTextChanged.connect(lambda _t: self._scale_changed())
        scale_title = QLabel("Massstab")
        scale_title.setObjectName("propName")
        sf.addRow(scale_title)
        sf.addRow("Papier", self.scale_paper)
        sf.addRow("= Wirklich", self.scale_real)
        sf.addRow("Einheit", self.scale_unit)

        self.stack_empty = QLabel("Werkzeug wählen oder einen Kommentar anklicken.")
        self.stack_empty.setObjectName("emptyHint")
        self.stack_empty.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addWidget(self.title)
        layout.addWidget(self.subtitle)
        layout.addSpacing(6)
        layout.addWidget(self.stack_empty)
        layout.addWidget(self.style_editor)
        layout.addWidget(self.scale_box)
        layout.addWidget(self.stamp_box)
        layout.addWidget(self.content_box)
        self.text_panel = TextToolPanel(controller, context)
        self.text_panel.changed.connect(self.stampsChanged)
        self.field_panel = FieldPanel(controller)
        layout.addWidget(self.text_panel)
        layout.addWidget(self.field_panel)
        layout.addStretch(1)

        controller.toolChanged.connect(lambda _t: self.refresh())
        controller.selectionChanged.connect(lambda _i: self.refresh())
        controller.fieldSelected.connect(lambda _f: self.refresh())
        self.refresh()

    # ---- Anzeige --------------------------------------------------------------

    def refresh(self) -> None:
        info = self.ctl.selected
        tool = self.ctl.tool
        for w in (
            self.style_editor,
            self.scale_box,
            self.stamp_box,
            self.content_box,
            self.stack_empty,
            self.text_panel,
            self.field_panel,
        ):
            w.hide()
        if info is not None:
            self.title.setText(info.label)
            meta = [m for m in (info.author, _date(info.modified), f"Seite {info.page + 1}") if m]
            self.subtitle.setText(" · ".join(meta))
            if info.kind != "Stamp":
                fs = None
                if info.kind == "FreeText":
                    with self.ctl.session.lock:
                        page = self.ctl.session.doc[info.page]
                        annot = next((a for a in page.annots() if a.xref == info.xref), None)
                        fs = an._freetext_fontsize(annot) if annot else None
                self.style_editor.show_values(
                    info.color,
                    info.opacity,
                    info.width,
                    fs,
                    show_width=info.kind not in an.TEXT_MARKUP | {"Text", "FreeText"},
                    show_font=False,
                )
                self.style_editor.show()
            self.content.setPlainText(info.content)
            readonly = info.kind == "Stamp" or bool(info.group)
            self.content.setReadOnly(readonly)
            self.apply_btn.setVisible(not readonly)
            self.content_box.show()
            return
        if tool in NO_STYLE_TOOLS:
            self.title.setText("Kommentare")
            self.subtitle.setText("")
            self.stack_empty.show()
            return
        self.title.setText(TOOLS[tool])
        self.subtitle.setText(_hint(tool))
        if tool == "edittext":
            self.text_panel.refresh()
            self.text_panel.show()
            return
        if tool.startswith("field_"):
            f = self.ctl.selected_field
            if f is not None:
                self.title.setText(f"{f.label} „{f.name}“")
                self.subtitle.setText(f"Seite {f.page + 1}")
                self.field_panel.show_field(f)
                self.field_panel.show()
            return
        if tool in ("fill", "image", "link", "redact", "sign"):
            return
        if tool == "stamp":
            self._fill_stamps()
            self.stamp_box.show()
            return
        st = self.ctx.style(tool)
        self.style_editor.show_values(
            st.color,
            st.opacity,
            st.width,
            st.fontsize,
            show_width=tool in WIDTH_TOOLS,
            show_font=tool in FONT_TOOLS,
        )
        self.style_editor.show()
        if tool in ("distance", "area"):
            s = self.ctx.scale
            for w in (self.scale_paper, self.scale_real, self.scale_unit):
                w.blockSignals(True)
            self.scale_paper.setValue(s.paper_mm)
            self.scale_real.setValue(s.real)
            self.scale_unit.setCurrentText(s.unit)
            for w in (self.scale_paper, self.scale_real, self.scale_unit):
                w.blockSignals(False)
            self.scale_box.show()

    def _fill_stamps(self) -> None:
        self.stamp_list.blockSignals(True)
        self.stamp_list.clear()
        for s in self.ctx.stamps:
            item = QListWidgetItem(s.name + ("" if s.builtin else "  (eigener)"))
            if s.kind == "text":
                item.setIcon(_dot(QColor.fromRgbF(*s.color)))
            self.stamp_list.addItem(item)
        self.stamp_list.setCurrentRow(self.ctx.stamp_index)
        self.stamp_list.blockSignals(False)
        self.stamp_date.blockSignals(True)
        self.stamp_date.setChecked(self.ctx.stamp_with_date)
        self.stamp_date.blockSignals(False)

    # ---- Eingaben -------------------------------------------------------------

    def _color(self, rgb) -> None:
        if self.ctl.selected is not None:
            self.ctl.set_selected_style(color=rgb)
        elif self.ctl.tool not in NO_STYLE_TOOLS:
            self.ctx.style(self.ctl.tool).color = rgb
            self.refresh()
            self.stampsChanged.emit()

    def _opacity(self, value: float) -> None:
        if self.ctl.selected is not None:
            self.ctl.set_selected_style(opacity=value)
        elif self.ctl.tool not in NO_STYLE_TOOLS:
            self.ctx.style(self.ctl.tool).opacity = value
            self.stampsChanged.emit()

    def _width(self, value: float) -> None:
        if self.ctl.selected is not None:
            self.ctl.set_selected_style(width=value)
        elif self.ctl.tool not in NO_STYLE_TOOLS:
            self.ctx.style(self.ctl.tool).width = value
            self.stampsChanged.emit()

    def _fontsize(self, value: float) -> None:
        if self.ctl.selected is None and self.ctl.tool not in NO_STYLE_TOOLS:
            self.ctx.style(self.ctl.tool).fontsize = value
            self.stampsChanged.emit()

    def _scale_changed(self) -> None:
        self.ctx.scale = an.MeasureScale(
            self.scale_paper.value(), self.scale_real.value(), self.scale_unit.currentText()
        )
        self.stampsChanged.emit()

    def _stamp_selected(self, row: int) -> None:
        if row >= 0:
            self.ctx.stamp_index = row
            self.stampsChanged.emit()

    def _stamp_menu(self, pos) -> None:
        row = self.stamp_list.indexAt(pos).row()
        if row < 0 or self.ctx.stamps[row].builtin:
            return
        menu = QMenu(self)
        remove = menu.addAction("Stempel entfernen")
        if menu.exec(self.stamp_list.viewport().mapToGlobal(pos)) is remove:
            del self.ctx.stamps[row]
            self.ctx.stamp_index = 0
            self._fill_stamps()
            self.stampsChanged.emit()

    def _add_text_stamp(self) -> None:
        text, ok = QInputDialog.getText(self, "Eigener Stempel", "Stempeltext:")
        text = text.strip()
        if not ok or not text:
            return
        color = QColorDialog.getColor(QColor("#C81E1E"), self, "Stempelfarbe")
        if not color.isValid():
            return
        self.ctx.stamps.append(
            StampChoice(
                text.title() if text.isupper() else text, text=text.upper(), color=_to_rgb(color)
            )
        )
        self.ctx.stamp_index = len(self.ctx.stamps) - 1
        self._fill_stamps()
        self.stampsChanged.emit()

    def _add_image_stamp(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Bild als Stempel", "", "Bilder (*.png *.jpg *.jpeg *.bmp *.gif *.tif)"
        )
        if not path:
            return
        try:
            pymupdf.Pixmap(path)
        except Exception as exc:
            QMessageBox.warning(self, "PDFuchs", f"Das Bild kann nicht gelesen werden.\n{exc}")
            return
        folder = config_dir() / "stamps"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{uuid.uuid4().hex[:10]}{Path(path).suffix.lower()}"
        shutil.copyfile(path, target)
        self.ctx.stamps.append(StampChoice(Path(path).stem, kind="image", path=str(target)))
        self.ctx.stamp_index = len(self.ctx.stamps) - 1
        self._fill_stamps()
        self.stampsChanged.emit()


def _dot(color: QColor) -> QIcon:
    pm = QPixmap(12, 12)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(color)
    p.setPen(QColor(0, 0, 0, 60))
    p.drawEllipse(1, 1, 10, 10)
    p.end()
    return QIcon(pm)


def _date(pdf_date: str) -> str:
    d = pdf_date[2:] if pdf_date.startswith("D:") else pdf_date
    if len(d) >= 12 and d[:12].isdigit():
        return f"{d[6:8]}.{d[4:6]}.{d[0:4]} {d[8:10]}:{d[10:12]}"
    return ""


def _hint(tool: str) -> str:
    return {
        "highlight": "Über Text ziehen. Ohne Text wird ein Bereich hervorgehoben.",
        "underline": "Über Text ziehen.",
        "strikeout": "Über Text ziehen.",
        "note": "Auf die Seite klicken und Text eingeben.",
        "textbox": "Rahmen ziehen oder klicken, dann tippen. Ctrl+Enter übernimmt.",
        "ink": "Mit gedrückter Maustaste zeichnen.",
        "rect": "Rahmen ziehen.",
        "circle": "Rahmen ziehen.",
        "line": "Linie ziehen.",
        "arrow": "Pfeil ziehen (Spitze am Ende).",
        "stamp": "",
        "distance": "Strecke ziehen. Massstab unten einstellen.",
        "area": "Eckpunkte anklicken, Doppelklick oder Enter schliesst die Fläche.",
        "edittext": "Text direkt im PDF ändern oder neu schreiben.",
        "fill": "PDFuchs erkennt Kästchen, Linien, Tabellenzellen und Ankreuzfelder. Einfach "
        "hineinklicken und tippen.\n\n"
        "• Tab oder Enter: nächstes Feld, Shift+Tab: zurück\n"
        "• Leertaste oder Klick: ankreuzen\n"
        "• Klick auf eine freie Stelle: Text genau dort schreiben\n"
        "• Esc: Eingabe verwerfen\n\n"
        "Die Werte werden als echte Formularfelder gespeichert und lassen sich jederzeit "
        "ändern – auch in anderen PDF-Programmen.",
        "image": "Rahmen ziehen oder klicken, dann Bild wählen. Rechtsklick auf ein Bild: "
        "ersetzen oder löschen.",
        "link": "Rahmen um den Linkbereich ziehen. Links öffnen: mit dem Auswahl-Werkzeug "
        "anklicken.",
        "field_text": "Rahmen ziehen oder klicken. Ein vorhandenes Feld anklicken, um es zu "
        "bearbeiten.",
        "field_checkbox": "Klicken, um ein Kontrollkästchen anzulegen.",
        "field_radio": "Klicken; Optionsfelder derselben Gruppe schliessen sich gegenseitig aus.",
        "field_combobox": "Rahmen ziehen oder klicken, dann Einträge eingeben.",
        "field_signature": "Rahmen für die Unterschrift ziehen.",
        "redact": "Rahmen um alles ziehen, was verschwinden soll. Markierte Bereiche werden "
        "erst mit „Sicherheit › Schwärzungen anwenden“ endgültig entfernt – Text, Bildteile "
        "und Grafik darunter, nicht nur überdeckt.",
        "sign": "Rahmen ziehen, wo die sichtbare Signatur erscheinen soll; danach Zertifikat "
        "(.pfx/.p12) wählen. Vorhandene Signaturfelder einfach mit dem Auswahl-Werkzeug "
        "anklicken.",
    }.get(tool, "")


class CommentsPanel(QStackedWidget):
    """Liste aller Kommentare im Dokument, nach Seiten gruppiert."""

    activated = Signal(int, int)  # Seite, xref
    deleteRequested = Signal(int, int)

    def __init__(self, session: DocumentSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setObjectName("outline")
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.empty = QLabel("Noch keine Kommentare.\nWerkzeuge findest du in der Werkzeugleiste.")
        self.empty.setObjectName("emptyHint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.addWidget(self.tree)
        self.addWidget(self.empty)
        self.count = 0
        self.reload()

    def reload(self) -> None:
        with self.session.lock:
            infos = an.list_annotations(self.session.doc)
        self.tree.clear()
        pages: dict[int, QTreeWidgetItem] = {}
        seen_groups: set[str] = set()
        shown = 0
        for info in infos:
            if info.group:
                if info.group in seen_groups or info.kind == "FreeText":
                    continue
                seen_groups.add(info.group)
            parent = pages.get(info.page)
            if parent is None:
                parent = QTreeWidgetItem([f"Seite {info.page + 1}"])
                parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                self.tree.addTopLevelItem(parent)
                pages[info.page] = parent
            text = info.content.replace("\n", " ").strip()
            name = "Messung" if info.group else info.label
            label = f"{name}: {text[:60]}" if text else name
            item = QTreeWidgetItem([label])
            item.setToolTip(0, "\n".join(x for x in (info.label, info.author, info.content) if x))
            item.setData(0, Qt.ItemDataRole.UserRole, (info.page, info.xref))
            if info.color:
                item.setIcon(0, _dot(QColor.fromRgbF(*info.color)))
            parent.addChild(item)
            shown += 1
        self.tree.expandAll()
        self.count = shown
        self.setCurrentWidget(self.tree if shown else self.empty)

    def _clicked(self, item: QTreeWidgetItem) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data:
            self.activated.emit(*data)

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        data = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not data:
            return
        menu = QMenu(self)
        delete = menu.addAction("Löschen")
        if menu.exec(self.tree.viewport().mapToGlobal(pos)) is delete:
            self.deleteRequested.emit(*data)
