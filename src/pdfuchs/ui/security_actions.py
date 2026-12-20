"""Sicherheit & OCR im Hauptfenster: Schwärzen, Metadaten, Passwort, Signaturen, OCR."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pymupdf
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from pdfuchs.core import forms as form_ops
from pdfuchs.core import ocr
from pdfuchs.core import security as sec
from pdfuchs.core.errors import FuchsError
from pdfuchs.ui.security_dialogs import (
    OcrDialog,
    PasswordDialog,
    RedactSearchDialog,
    ScrubDialog,
    SignatureListDialog,
    SignDialog,
)

if TYPE_CHECKING:
    from pdfuchs.ui.document_tab import DocumentTab

APP_NAME = "PDFuchs"


class OcrJob(QObject):
    """Texterkennung im Hintergrund. Gerendert wird kurz unter der Dokumentsperre, erkannt
    ohne Sperre; die Textebene schreibt danach der Hauptthread in einem Rückgängig-Schritt."""

    progress = Signal(int, int)
    finished = Signal(object)  # dict[page, list[OcrWord]]
    failed = Signal(object)  # FuchsError

    def __init__(self, session, pages: list[int], languages: str, dpi: int, skip: bool):
        super().__init__()
        self.session = session
        self.pages = pages
        self.languages = languages
        self.dpi = dpi
        self.skip = skip
        self._cancel = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="pdfuchs-ocr", daemon=True)
        self.thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def _run(self) -> None:
        try:
            td = ocr.tessdata_dir(self.languages)
            result: dict[int, list[ocr.OcrWord]] = {}
            for i, pno in enumerate(self.pages):
                if self._cancel.is_set():
                    break
                with self.session.lock:
                    page = self.session.doc[pno]
                    if self.skip and ocr.page_has_text(page):
                        pix = None
                    else:
                        pix = ocr.render_page(page, self.dpi)
                        size = (page.rect.width, page.rect.height)
                if pix is not None:
                    result[pno] = ocr.recognize(pix, size, self.languages, td)
                self.progress.emit(i + 1, len(self.pages))
            self.finished.emit(result)
        except FuchsError as exc:
            self.failed.emit(exc)
        except Exception as exc:  # nie die App abstürzen lassen
            self.failed.emit(FuchsError("Die Texterkennung ist fehlgeschlagen.", detail=str(exc)))


class SecurityActionsMixin:
    """Wird in MainWindow eingemischt (nutzt current_tab, show_error, statusBar, save …)."""

    # ---- Schwärzen ------------------------------------------------------------------

    def redact_search(self) -> None:
        tab: DocumentTab | None = self.current_tab()
        if not tab:
            return
        dlg = RedactSearchDialog(tab.session.page_count, tab.current_page, self)
        while True:
            if not dlg.exec():
                return
            try:
                searches = dlg.searches()
                pages = dlg.range.pages()
            except FuchsError as exc:
                self.show_error(exc)
                continue
            break
        case = dlg.case.isChecked()

        def mark(d):
            return sum(sec.mark_search_redactions(d, pat, rx, case, pages) for pat, rx in searches)

        try:
            # Ohne Fundstellen nichts als Rückgängig-Schritt ablegen
            with tab.session.lock:
                found = sum(
                    len(sec.find_text_rects(tab.session.doc[p], pat, rx, case))
                    for p in pages
                    for pat, rx in searches
                )
            if not found:
                QMessageBox.information(self, APP_NAME, "Keine Fundstellen gefunden.")
                return
            n = tab.apply("Schwärzungen markieren", mark)
        except FuchsError as exc:
            self.show_error(exc)
            return
        self.statusBar().showMessage(
            f"{n} Stelle{'n' if n != 1 else ''} zum Schwärzen markiert – prüfen und dann "
            "„Schwärzungen anwenden“",
            8000,
        )

    def apply_redactions(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        with tab.session.lock:
            n = sec.pending_redactions(tab.session.doc)
        if not n:
            QMessageBox.information(
                self,
                APP_NAME,
                "Es sind keine Schwärzungen markiert. Wähle das Werkzeug „Schwärzen“ und ziehe "
                "einen Rahmen, oder nutze „Text suchen und schwärzen …“.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Schwärzungen anwenden",
            f"{n} markierte Bereich{'e' if n != 1 else ''} werden jetzt endgültig geschwärzt: "
            "Text, Bildteile und Grafik darunter werden aus der Datei entfernt.\n\n"
            "Bis zum Speichern lässt sich das noch rückgängig machen. Fortfahren?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            tab.apply("Schwärzungen anwenden", sec.apply_redactions)
        except FuchsError as exc:
            self.show_error(exc)
            return
        self.statusBar().showMessage(f"{n} Bereiche geschwärzt", 5000)

    # ---- Metadaten ------------------------------------------------------------------

    def scrub_metadata(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = ScrubDialog(self)
        if not dlg.exec():
            return
        opts = dlg.options()
        try:
            tab.apply("Metadaten entfernen", lambda d: sec.scrub(d, opts))
        except FuchsError as exc:
            self.show_error(exc)
            return
        self.statusBar().showMessage("Metadaten entfernt – wirksam nach dem Speichern", 6000)

    # ---- Passwortschutz -------------------------------------------------------------

    def password_protect(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = PasswordDialog(tab.session.is_encrypted, self)
        if not dlg.exec():
            return
        enc = dlg.result_encryption()
        tab.session.set_encryption(enc)
        tab.stateChanged.emit()
        tab.props.refresh()
        msg = (
            "Passwortschutz wird beim Speichern entfernt"
            if enc == "none"
            else "Passwortschutz (AES-256) wird beim Speichern angewendet"
        )
        self.statusBar().showMessage(msg, 6000)

    # ---- Signaturen -----------------------------------------------------------------

    def _connect_security_signals(self, tab: DocumentTab) -> None:
        tab.tools.signatureFieldClicked.connect(lambda f, t=tab: self.sign_document(t, f.name))
        tab.tools.signRectDrawn.connect(
            lambda page, rect, t=tab: self.sign_document(t, None, page, rect)
        )

    def confirm_save_signed(self, tab: DocumentTab) -> bool:
        """Vor dem vollständigen Speichern eines signierten Dokuments warnen."""
        if not (tab.session.signed and tab.session.dirty):
            return True
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            APP_NAME,
            "Dieses Dokument ist digital signiert. Wenn du die Änderungen in derselben Datei "
            "speicherst, werden die vorhandenen Signaturen ungültig.",
            parent=self,
        )
        copy = box.addButton("Als Kopie speichern …", QMessageBox.ButtonRole.AcceptRole)
        anyway = box.addButton("Trotzdem speichern", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(copy)
        box.exec()
        clicked = box.clickedButton()
        if clicked is anyway:
            return True
        if clicked is copy:
            self._signed_copy_requested = True
        return False

    def sign_document(
        self,
        tab: DocumentTab | None = None,
        field_name: str | None = None,
        page: int | None = None,
        rect=None,
    ) -> bool:
        tab = tab or self.current_tab()
        if not tab:
            return False
        tab.tools.finish_editing()
        if tab.session.path is None or tab.session.dirty:
            answer = QMessageBox.question(
                self,
                "Digital signieren",
                "Vor dem Signieren muss das Dokument gespeichert werden. Jetzt speichern?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False
            if self.tabs.currentWidget() is not tab:
                self.tabs.setCurrentWidget(tab)
            if not self.save():
                return False
        with tab.session.lock:
            empty = [
                f.name
                for f in form_ops.list_fields(tab.session.doc)
                if f.kind == "signature" and not f.signed
            ]
            existing = set(form_ops.existing_names(tab.session.doc))
        new_field = rect is not None
        if not new_field and not empty:
            QMessageBox.information(
                self,
                "Digital signieren",
                "Ziehe auf der Seite einen Rahmen, wo die sichtbare Signatur erscheinen soll.",
            )
            self.set_tool("sign")
            return False
        suggestion = "Unterschrift1"
        i = 1
        while suggestion in existing:
            i += 1
            suggestion = f"Unterschrift{i}"
        dlg = SignDialog(empty, field_name, new_field, self.settings.last_pfx, suggestion, self)
        while True:
            if not dlg.exec():
                return False
            try:
                pfx, pw, name, reason, location = dlg.values()
                if new_field and name in existing:
                    raise FuchsError(f"Ein Feld namens „{name}“ gibt es schon.")
                box = None
                target_page = 0
                if new_field:
                    with tab.session.lock:
                        box = sec.to_pdf_box(tab.session.doc[page], rect)
                    target_page = page
                req = sec.SignRequest(
                    pfx,
                    pw,
                    name,
                    page=target_page,
                    box=box,
                    reason=reason,
                    location=location,
                    doc_password=tab.session.password,
                )
                signed = sec.sign_pdf(tab.session.file_bytes(), req)
                tab.session.adopt_signed_file(signed)
            except FuchsError as exc:
                self.show_error(exc)
                continue
            break
        self.settings.last_pfx = str(pfx)
        tab.refresh()
        self.set_tool("select")
        self.statusBar().showMessage(f"Signiert und gespeichert: {tab.session.path}", 6000)
        return True

    def verify_signatures(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        if tab.session.path is None:
            QMessageBox.information(self, APP_NAME, "Das Dokument enthält keine Signaturen.")
            return
        try:
            data = tab.session.file_bytes()
            statuses = sec.verify_signatures(data, password=tab.session.password)
        except FuchsError as exc:
            self.show_error(exc)
            return
        if tab.session.dirty and statuses:
            self.statusBar().showMessage(
                "Hinweis: geprüft wurde die gespeicherte Datei, nicht die ungespeicherten "
                "Änderungen",
                8000,
            )
        SignatureListDialog(statuses, self).exec()

    def stop_ocr_for(self, tab: DocumentTab) -> None:
        """Vor dem Schliessen eines Tabs eine laufende Erkennung beenden."""
        job = getattr(self, "_ocr_job", None)
        if job is not None and job.session is tab.session:
            job.cancel()
            if job.thread is not None:
                job.thread.join(timeout=30)

    def _announce_signatures(self, tab: DocumentTab) -> None:
        try:
            if tab.session.signed:
                self.statusBar().showMessage(
                    "Dieses Dokument ist digital signiert – Dokument › Signaturen prüfen", 8000
                )
        except Exception:  # Anzeige ist nur ein Hinweis
            pass

    # ---- OCR ------------------------------------------------------------------------

    def run_ocr(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        if getattr(self, "_ocr_job", None) is not None:
            QMessageBox.information(self, APP_NAME, "Es läuft bereits eine Texterkennung.")
            return
        dlg = OcrDialog(tab.session.page_count, tab.current_page, self, self.settings.ocr_language)
        while True:
            if not dlg.exec():
                return
            try:
                pages = dlg.range.pages()
            except FuchsError as exc:
                self.show_error(exc)
                continue
            break
        job = OcrJob(tab.session, pages, dlg.language(), dlg.dpi.value(), dlg.skip.isChecked())
        progress = QProgressDialog("Texterkennung läuft …", "Abbrechen", 0, len(pages), self)
        progress.setWindowTitle("Texterkennung (OCR)")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.canceled.connect(job.cancel)

        def on_progress(i: int, n: int) -> None:
            progress.setValue(i)
            progress.setLabelText(f"Seite {i} von {n} erkannt …")

        def done(result) -> None:
            progress.canceled.disconnect(job.cancel)
            progress.close()
            self._ocr_job = None
            if tab not in self.document_tabs():
                return
            if job.cancelled and not result:
                self.statusBar().showMessage("Texterkennung abgebrochen", 4000)
                return
            words = sum(len(w) for w in result.values())
            if not words:
                QMessageBox.information(
                    self,
                    "Texterkennung",
                    "Es wurde kein neuer Text erkannt. Die gewählten Seiten enthalten "
                    "entweder schon Text oder keine lesbare Schrift.",
                )
                return

            def write(d: pymupdf.Document) -> int:
                return sum(ocr.add_text_layer(d[p], w) for p, w in result.items())

            try:
                tab.apply("Texterkennung", write)
            except FuchsError as exc:
                self.show_error(exc)
                return
            note = " (abgebrochen, bisher erkannte Seiten übernommen)" if job.cancelled else ""
            self.statusBar().showMessage(
                f"Text auf {len(result)} Seite{'n' if len(result) != 1 else ''} erkannt – "
                f"jetzt durchsuchbar{note}",
                8000,
            )

        def failed(exc: FuchsError) -> None:
            progress.canceled.disconnect(job.cancel)
            progress.close()
            self._ocr_job = None
            if tab in self.document_tabs():  # Tab inzwischen geschlossen: nichts melden
                self.show_error(exc)

        job.progress.connect(on_progress)
        job.finished.connect(done)
        job.failed.connect(failed)
        self._ocr_job = job
        progress.show()
        job.start()
