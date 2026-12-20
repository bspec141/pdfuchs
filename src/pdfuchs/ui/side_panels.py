"""Gliederung (links) und Eigenschaften (rechts)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core.document import document_info
from pdfuchs.core.outline import OutlineNode, get_outline
from pdfuchs.core.session import DocumentSession

PT_TO_MM = 25.4 / 72


class OutlinePanel(QStackedWidget):
    destinationActivated = Signal(int, object)  # Seite, y in Punkt oder None

    def __init__(self, session: DocumentSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setObjectName("outline")
        self.tree.itemClicked.connect(self._activated)
        self.tree.itemActivated.connect(self._activated)
        self.empty = QLabel("Dieses Dokument hat keine Lesezeichen.")
        self.empty.setObjectName("emptyHint")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.addWidget(self.tree)
        self.addWidget(self.empty)
        self.reload()

    def reload(self) -> None:
        with self.session.lock:
            roots = get_outline(self.session.doc)
        self.tree.clear()

        def add(parent, node: OutlineNode) -> None:
            item = QTreeWidgetItem([node.title])
            item.setData(0, Qt.ItemDataRole.UserRole, (node.page, node.top))
            item.setToolTip(
                0, f"{node.title} – Seite {node.page + 1}" if node.page >= 0 else node.title
            )
            if isinstance(parent, QTreeWidget):
                parent.addTopLevelItem(item)
            else:
                parent.addChild(item)
            for child in node.children:
                add(item, child)

        for node in roots:
            add(self.tree, node)
        self.setCurrentWidget(self.tree if roots else self.empty)

    def _activated(self, item: QTreeWidgetItem) -> None:
        page, top = item.data(0, Qt.ItemDataRole.UserRole)
        if page >= 0:
            self.destinationActivated.emit(page, top)


class PropertiesPanel(QWidget):
    def __init__(self, session: DocumentSession, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("properties")
        self.setMinimumWidth(200)
        self.setMaximumWidth(380)
        self.session = session
        title = QLabel("Eigenschaften")
        title.setObjectName("panelTitle")
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        self.form.setVerticalSpacing(8)
        self.fields: dict[str, QLabel] = {}
        for key, label in [
            ("file", "Datei"),
            ("folder", "Ordner"),
            ("size", "Grösse"),
            ("pages", "Seiten"),
            ("page", "Aktuelle Seite"),
            ("format", "Seitenformat"),
            ("title", "Titel"),
            ("author", "Autor"),
            ("creator", "Erstellt mit"),
            ("version", "PDF-Version"),
            ("security", "Schutz"),
        ]:
            value = QLabel("–")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setObjectName("propValue")
            # Lange Pfade ohne Leerzeichen dürfen das Panel nicht verbreitern
            value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            value.setMinimumWidth(40)
            name = QLabel(label)
            name.setObjectName("propName")
            self.form.addRow(name, value)
            self.fields[key] = value
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addWidget(title)
        layout.addSpacing(6)
        layout.addLayout(self.form)
        layout.addStretch(1)
        self.current_page = 0
        self._folder_full = ""
        self.refresh()

    def _elide_folder(self) -> None:
        label = self.fields["folder"]
        if not self._folder_full:
            label.setText("–")
            return
        width = max(60, label.width() - 4)
        label.setText(
            label.fontMetrics().elidedText(self._folder_full, Qt.TextElideMode.ElideMiddle, width)
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide_folder()

    def refresh(self, current_page: int | None = None) -> None:
        if current_page is not None:
            self.current_page = current_page
        s = self.session
        with s.lock:
            info = document_info(s.doc)
            page = min(self.current_page, s.doc.page_count - 1)
            rect = s.doc[page].rect
        f = self.fields
        f["file"].setText(s.display_name + (" (geändert)" if s.dirty else ""))
        folder = str(s.path.parent) if s.path else ""
        self._folder_full = folder
        self._elide_folder()
        f["folder"].setToolTip(folder)
        if s.path and s.path.exists():
            size = s.path.stat().st_size
            f["size"].setText(_human_size(size))
        else:
            f["size"].setText("–")
        f["pages"].setText(str(info.page_count))
        f["page"].setText(f"{page + 1}")
        f["format"].setText(_format_name(rect.width, rect.height))
        f["title"].setText(info.title or "–")
        f["author"].setText(info.author or "–")
        f["creator"].setText(info.creator or info.producer or "–")
        f["version"].setText(info.pdf_version or "–")
        sec = "Passwortgeschützt" if info.encrypted else "Keiner"
        if info.repaired:
            sec += " · beim Öffnen repariert"
        f["security"].setText(sec)


def _human_size(n: int) -> str:
    value = float(n)
    for unit in ("Bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "Bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} Bytes"


_FORMATS = {
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "Letter": (216, 279),
    "Legal": (216, 356),
}


def _format_name(w_pt: float, h_pt: float) -> str:
    w, h = w_pt * PT_TO_MM, h_pt * PT_TO_MM
    size = f"{w:.0f} × {h:.0f} mm"
    for name, (a, b) in _FORMATS.items():
        if abs(min(w, h) - a) < 2 and abs(max(w, h) - b) < 2:
            return f"{name} {'Hoch' if h >= w else 'Quer'} ({size})"
    return size
