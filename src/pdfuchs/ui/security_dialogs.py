"""Dialoge für Schwärzen, Metadaten, Passwortschutz, digitale Signaturen und OCR."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core import ocr
from pdfuchs.core import security as sec
from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.document_dialogs import PageRangeBox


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


# ---- Schwärzen --------------------------------------------------------------------------


class RedactSearchDialog(QDialog):
    """Begriffe oder typische Muster (E-Mail, Telefon, IBAN, Datum) zum Schwärzen suchen."""

    def __init__(self, page_count: int, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Text suchen und schwärzen")
        self.term = QLineEdit()
        self.term.setPlaceholderText("Begriff, z. B. einen Namen")
        self.case = QCheckBox("Gross-/Kleinschreibung beachten")
        self.patterns = {key: QCheckBox(label) for key, (_rx, label) in sec.PATTERNS.items()}
        pat_box = QGroupBox("Zusätzlich finden")
        pl = QVBoxLayout(pat_box)
        for cb in self.patterns.values():
            pl.addWidget(cb)
        self.range = PageRangeBox(page_count, current)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("Suchbegriff", self.term)
        lay.addLayout(form)
        lay.addWidget(self.case)
        lay.addWidget(pat_box)
        lay.addWidget(self.range)
        lay.addWidget(
            _hint(
                "Die Fundstellen werden zuerst nur rot markiert. Prüfe sie und "
                "wähle dann „Schwärzungen anwenden“."
            )
        )
        lay.addWidget(_buttons(self, "Markieren"))

    def searches(self) -> list[tuple[str, bool]]:
        """(Muster, regex) – mindestens ein Eintrag, sonst FuchsError."""
        out: list[tuple[str, bool]] = []
        if self.term.text().strip():
            out.append((self.term.text().strip(), False))
        for key, cb in self.patterns.items():
            if cb.isChecked():
                out.append((sec.PATTERNS[key][0], True))
        if not out:
            raise FuchsError("Bitte einen Suchbegriff eingeben oder ein Muster ankreuzen.")
        return out


# ---- Metadaten --------------------------------------------------------------------------


class ScrubDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Metadaten und versteckte Inhalte entfernen")
        o = sec.ScrubOptions()
        self.metadata = QCheckBox("Dokumenteigenschaften (Autor, Titel, Programm, Datum …)")
        self.xml = QCheckBox("XMP-Metadaten")
        self.attachments = QCheckBox("Dateianhänge")
        self.javascript = QCheckBox("JavaScript")
        self.thumbnails = QCheckBox("Eingebettete Vorschaubilder")
        self.replies = QCheckBox("Antworten auf Kommentare")
        self.hidden = QCheckBox(
            "Unsichtbaren Text (z. B. OCR-Ebene) – Suche geht danach nicht mehr"
        )
        for cb, val in (
            (self.metadata, o.metadata),
            (self.xml, o.xml_metadata),
            (self.attachments, o.attachments),
            (self.javascript, o.javascript),
            (self.thumbnails, o.thumbnails),
            (self.replies, o.comment_replies),
            (self.hidden, o.hidden_text),
        ):
            cb.setChecked(val)
        lay = QVBoxLayout(self)
        for cb in (
            self.metadata,
            self.xml,
            self.attachments,
            self.javascript,
            self.thumbnails,
            self.replies,
            self.hidden,
        ):
            lay.addWidget(cb)
        lay.addWidget(
            _hint("Wirkt beim nächsten Speichern; vorher lässt es sich rückgängig machen.")
        )
        lay.addWidget(_buttons(self, "Entfernen"))

    def options(self) -> sec.ScrubOptions:
        return sec.ScrubOptions(
            metadata=self.metadata.isChecked(),
            xml_metadata=self.xml.isChecked(),
            attachments=self.attachments.isChecked(),
            javascript=self.javascript.isChecked(),
            hidden_text=self.hidden.isChecked(),
            thumbnails=self.thumbnails.isChecked(),
            comment_replies=self.replies.isChecked(),
        )


# ---- Passwortschutz ---------------------------------------------------------------------


class PasswordDialog(QDialog):
    def __init__(self, currently_encrypted: bool, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Passwortschutz")
        self.protect = QRadioButton("Mit Passwort schützen (AES-256)")
        self.remove = QRadioButton("Schutz entfernen")
        self.protect.setChecked(True)
        self.remove.setEnabled(currently_encrypted)
        self.user_pw = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.user_pw.setPlaceholderText("leer = ohne Passwort lesbar")
        self.user_pw2 = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.owner_pw = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.owner_pw.setPlaceholderText("nötig für Einschränkungen")
        self.owner_pw2 = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.show_pw = QCheckBox("Passwörter anzeigen")
        self.show_pw.toggled.connect(self._toggle_echo)
        self.perms = {key: QCheckBox(label) for key, (label, _b) in sec.PERMISSIONS.items()}
        for cb in self.perms.values():
            cb.setChecked(True)
        form = QFormLayout()
        form.addRow("Passwort zum Öffnen", self.user_pw)
        form.addRow("wiederholen", self.user_pw2)
        form.addRow("Berechtigungs-Passwort", self.owner_pw)
        form.addRow("wiederholen", self.owner_pw2)
        perm_box = QGroupBox("Erlaubt ohne Berechtigungs-Passwort")
        pl = QVBoxLayout(perm_box)
        for cb in self.perms.values():
            pl.addWidget(cb)
        self.fields = QWidget()
        fl = QVBoxLayout(self.fields)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addLayout(form)
        fl.addWidget(self.show_pw)
        fl.addWidget(perm_box)
        fl.addWidget(
            _hint(
                "Berechtigungen werden von den meisten PDF-Programmen beachtet, "
                "lassen sich aber technisch umgehen. Wirklich geschützt ist nur, "
                "was ein Passwort zum Öffnen hat."
            )
        )
        self.remove.toggled.connect(lambda on: self.fields.setEnabled(not on))
        lay = QVBoxLayout(self)
        lay.addWidget(self.protect)
        lay.addWidget(self.remove)
        lay.addWidget(self.fields)
        lay.addWidget(_hint("Wird beim nächsten Speichern angewendet."))
        lay.addWidget(_buttons(self, "Übernehmen"))

    def _toggle_echo(self, on: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
        for f in (self.user_pw, self.user_pw2, self.owner_pw, self.owner_pw2):
            f.setEchoMode(mode)

    def result_encryption(self) -> sec.Encryption | str:
        """Encryption oder "none". Wirft FuchsError bei ungültiger Eingabe."""
        if self.remove.isChecked():
            return "none"
        if self.user_pw.text() != self.user_pw2.text():
            raise FuchsError("Die beiden Passwörter zum Öffnen stimmen nicht überein.")
        if self.owner_pw.text() != self.owner_pw2.text():
            raise FuchsError("Die beiden Berechtigungs-Passwörter stimmen nicht überein.")
        enc = sec.Encryption(
            self.user_pw.text(),
            self.owner_pw.text(),
            {k for k, cb in self.perms.items() if cb.isChecked()},
        )
        enc.validate()
        return enc

    def accept(self) -> None:
        try:
            self.result_encryption()
        except FuchsError as exc:
            QMessageBox.warning(self, "Passwortschutz", exc.user_message)
            return
        super().accept()


# ---- Digitale Signatur ------------------------------------------------------------------


class SignDialog(QDialog):
    """Zertifikat (.pfx/.p12) wählen und Signaturdetails eingeben."""

    def __init__(
        self,
        field_names: list[str],
        preselect: str | None,
        new_field: bool,
        last_pfx: str = "",
        name_suggestion: str = "Unterschrift1",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Digital signieren")
        self.pfx = QLineEdit(last_pfx)
        self.pfx.setPlaceholderText("Zertifikatsdatei (.pfx oder .p12)")
        browse = QPushButton("Durchsuchen …")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.pfx, 1)
        row.addWidget(browse)
        self.password = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.cert_info = QLabel("")
        self.cert_info.setWordWrap(True)
        self.cert_info.setObjectName("hint")
        self.password.editingFinished.connect(self._check_cert)
        self.field = QComboBox()
        self.new_field = new_field
        if new_field:
            self.field.setEditable(True)
            self.field.addItem(name_suggestion)
        else:
            for n in field_names:
                self.field.addItem(n)
            if preselect and preselect in field_names:
                self.field.setCurrentText(preselect)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("z. B. Genehmigt")
        self.location = QLineEdit()
        self.location.setPlaceholderText("z. B. Zürich")
        form = QFormLayout()
        form.addRow("Zertifikat", row)
        form.addRow("Passwort", self.password)
        form.addRow("", self.cert_info)
        form.addRow("Neues Signaturfeld" if new_field else "Signaturfeld", self.field)
        form.addRow("Grund", self.reason)
        form.addRow("Ort", self.location)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(
            _hint(
                "Die Signatur wird direkt in die Datei geschrieben. Danach "
                "macht jede Änderung, die gespeichert wird, die Signatur ungültig."
            )
        )
        lay.addWidget(_buttons(self, "Signieren"))
        self.resize(520, self.sizeHint().height())

    def _browse(self) -> None:
        start = self.pfx.text() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "Zertifikat wählen", start, "Zertifikate (*.pfx *.p12);;Alle Dateien (*)"
        )
        if path:
            self.pfx.setText(path)
            self._check_cert()

    def _check_cert(self) -> None:
        path = self.pfx.text().strip()
        if not path or not Path(path).is_file():
            self.cert_info.setText("")
            return
        try:
            signer = sec.load_signer(Path(path), self.password.text())
        except FuchsError:
            self.cert_info.setText("Zertifikat noch nicht lesbar (Passwort?)")
            return
        self.cert_info.setText("✓ " + sec.certificate_summary(signer))

    def values(self) -> tuple[Path, str, str, str, str]:
        path = self.pfx.text().strip()
        if not path:
            raise FuchsError("Bitte eine Zertifikatsdatei (.pfx/.p12) wählen.")
        if not Path(path).is_file():
            raise FuchsError(f"Die Zertifikatsdatei „{path}“ wurde nicht gefunden.")
        name = self.field.currentText().strip()
        if not name:
            raise FuchsError("Bitte einen Namen für das Signaturfeld angeben.")
        return (
            Path(path),
            self.password.text(),
            name,
            self.reason.text().strip(),
            self.location.text().strip(),
        )


class SignatureListDialog(QDialog):
    def __init__(self, statuses: list[sec.SignatureStatus], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Signaturen prüfen")
        tree = QTreeWidget()
        tree.setHeaderLabels(["Signatur", "Ergebnis"])
        tree.setColumnWidth(0, 220)
        tree.setRootIsDecorated(True)
        for st in statuses:
            ok = st.intact and st.valid and not st.error
            mark = "✓ " if ok and st.trusted else "⚠ " if ok else "✗ "
            top = QTreeWidgetItem([mark + st.field_name, st.summary])
            details = [
                ("Unterzeichnet von", st.signer),
                ("Zeitpunkt", st.signed_at.strftime("%d.%m.%Y %H:%M") if st.signed_at else "–"),
                ("Inhalt unverändert", "ja" if st.intact else "NEIN"),
                ("Signatur gültig", "ja" if st.valid else "NEIN"),
                ("Zertifikat vertrauenswürdig", "ja" if st.trusted else "nein"),
                ("Spätere Änderungen", "keine" if st.covers_all else st.modification),
            ]
            if st.reason:
                details.append(("Grund", st.reason))
            if st.location:
                details.append(("Ort", st.location))
            if st.error:
                details.append(("Fehler", st.error))
            for k, v in details:
                top.addChild(QTreeWidgetItem([k, v]))
            tree.addTopLevelItem(top)
            top.setExpanded(True)
        lay = QVBoxLayout(self)
        if not statuses:
            lay.addWidget(QLabel("Dieses Dokument enthält keine digitalen Signaturen."))
        else:
            lay.addWidget(tree)
        lay.addWidget(
            _hint(
                "Geprüft wird offline gegen die Windows-Zertifikatsspeicher. "
                "Sperrlisten (Widerruf) werden nicht abgefragt."
            )
        )
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.button(QDialogButtonBox.StandardButton.Close).setText("Schliessen")
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self.tree = tree
        self.resize(640, 380)


# ---- OCR -------------------------------------------------------------------------------


LANGUAGE_NAMES = {"deu": "Deutsch", "eng": "Englisch", "fra": "Französisch", "ita": "Italienisch"}


class OcrDialog(QDialog):
    def __init__(
        self, page_count: int, current: int, parent=None, preferred: str = ocr.DEFAULT_LANGUAGES
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Texterkennung (OCR)")
        self.languages = QComboBox()
        langs = ocr.available_languages()
        combos = []
        if {"deu", "eng"} <= set(langs):
            combos.append(("deu+eng", "Deutsch + Englisch"))
        combos += [(lang, LANGUAGE_NAMES.get(lang, lang)) for lang in langs]
        for code, label in combos:
            self.languages.addItem(label, code)
        self.languages.setCurrentIndex(max(0, self.languages.findData(preferred)))
        self.dpi = QSpinBox(minimum=150, maximum=600, singleStep=50, value=ocr.DEFAULT_DPI)
        self.dpi.setSuffix(" dpi")
        self.skip = QCheckBox("Seiten überspringen, die schon Text enthalten")
        self.skip.setChecked(True)
        self.range = PageRangeBox(page_count, current)
        form = QFormLayout()
        form.addRow("Sprache", self.languages)
        form.addRow("Auflösung", self.dpi)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.skip)
        lay.addWidget(self.range)
        lay.addWidget(
            _hint(
                "PDFuchs legt eine unsichtbare Textebene über gescannte Seiten. "
                "Danach kannst du suchen, markieren und kopieren; das Aussehen "
                "bleibt gleich."
            )
        )
        self.ok_box = _buttons(self, "Erkennen")
        lay.addWidget(self.ok_box)
        if not combos:
            self.ok_box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            lay.insertWidget(
                0,
                QLabel(
                    "Die Sprachdaten für die Texterkennung fehlen. Bitte PDFuchs neu installieren."
                ),
            )

    def language(self) -> str:
        return self.languages.currentData() or ocr.DEFAULT_LANGUAGES


__all__ = [
    "OcrDialog",
    "PasswordDialog",
    "RedactSearchDialog",
    "ScrubDialog",
    "SignDialog",
    "SignatureListDialog",
]
