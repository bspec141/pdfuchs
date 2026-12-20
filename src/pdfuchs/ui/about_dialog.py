from __future__ import annotations

import pymupdf
from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

from pdfuchs import __version__
from pdfuchs.ui.icons import render_svg
from pdfuchs.ui.theme import Theme


class AboutDialog(QDialog):
    def __init__(self, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Über PDFuchs")
        self.setMinimumWidth(420)

        logo = QLabel()
        logo.setPixmap(render_svg("logo", 72, theme.text, theme.accent))
        logo.setAlignment(Qt.AlignmentFlag.AlignTop)

        text = QLabel(
            f"<h2 style='margin:0'>PDFuchs {__version__}</h2>"
            "<p>Freier, quelloffener PDF-Editor für Windows.<br>"
            "Keine Paywall, keine Wasserzeichen, keine Telemetrie.</p>"
            "<p>Lizenz: GNU AGPL-3.0<br>"
            f"PyMuPDF {pymupdf.VersionBind} · PySide6 {pyside_version}</p>"
            "<p>Drittlizenzen: siehe THIRD_PARTY.md im Installationsordner.</p>"
        )
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(logo)
        row.addWidget(text, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Schliessen")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 16)
        layout.addLayout(row)
        layout.addWidget(buttons)
