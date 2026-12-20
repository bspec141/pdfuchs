"""Konvertieren & Werkzeuge im Hauptfenster (Phase 5)."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING

import pymupdf
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

from pdfuchs.core import batch, compare, convert
from pdfuchs.core.errors import FuchsError
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.background import run_with_progress
from pdfuchs.ui.convert_dialogs import (
    IMAGE_FILTER,
    PDF_FILTER,
    BatchDialog,
    BatchReportDialog,
    CompareDialog,
    CompressDialog,
    ExportImagesDialog,
    ExportTextDialog,
    ImagesToPdfDialog,
    size_text,
)

if TYPE_CHECKING:
    from pdfuchs.ui.document_tab import DocumentTab

APP_NAME = "PDFuchs"


def _exec_until_valid(dlg, validate):
    """Dialog so lange zeigen, bis ``validate()`` ohne FuchsError durchläuft."""
    while True:
        if not dlg.exec():
            return None
        try:
            return validate()
        except FuchsError as exc:
            QMessageBox.warning(dlg.parent() or dlg, dlg.windowTitle(), exc.user_message)


class ConvertActionsMixin:
    """Wird in MainWindow eingemischt."""

    def _snapshot(self, tab: DocumentTab) -> bytes:
        """Aktueller Stand (inkl. ungespeicherter Änderungen) für Arbeiten im Hintergrund."""
        tab.tools.finish_editing()
        with tab.session.lock:
            return tab.session.doc.tobytes()

    def _open_folder(self, folder: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _default_dir(self, tab: DocumentTab | None) -> Path:
        if tab and tab.session.path:
            return tab.session.path.parent
        return Path(self.settings.last_dir)

    # ---- PDF → Bilder -----------------------------------------------------------------

    def export_images(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        base = Path(tab.session.display_name).stem
        dlg = ExportImagesDialog(
            tab.session.page_count, tab.current_page, str(self._default_dir(tab)), base, self
        )
        got = _exec_until_valid(dlg, lambda: (dlg.range.pages(), *dlg.target()))
        if got is None:
            return
        pages, folder, name = got
        opts = dlg.options()
        data = self._snapshot(tab)

        def work(progress, cancelled):
            with pymupdf.open("pdf", data) as doc:
                return convert.pdf_to_images(
                    doc,
                    pages,
                    folder,
                    name,
                    opts,
                    lambda i, n: progress(i, n, f"Seite {i} von {n} …"),
                    cancelled,
                )

        def done(files, was_cancelled):
            msg = f"{len(files)} Bild{'er' if len(files) != 1 else ''} gespeichert"
            if was_cancelled:
                msg += " (abgebrochen)"
            self._done_with_folder(msg + f" in „{folder}“.", folder)

        run_with_progress(
            self, "Als Bilder exportieren", "Seiten werden gerendert …", work, done, self.show_error
        )

    def _done_with_folder(self, message: str, folder: Path) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, APP_NAME, message, parent=self)
        open_btn = box.addButton("Ordner öffnen", QMessageBox.ButtonRole.ActionRole)
        box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            self._open_folder(folder)

    # ---- Bilder → PDF -----------------------------------------------------------------

    def images_to_pdf(self, files: list[Path] | None = None) -> None:
        if files is None:
            chosen, _ = QFileDialog.getOpenFileNames(
                self, "Bilder wählen", self.settings.last_dir, IMAGE_FILTER
            )
            if not chosen:
                return
            files = [Path(f) for f in chosen]
        dlg = ImagesToPdfDialog(files, self)

        def validate():
            if not dlg.files():
                raise FuchsError("Bitte mindestens ein Bild hinzufügen.")
            return dlg.files(), dlg.options()

        got = _exec_until_valid(dlg, validate)
        if got is None:
            return
        paths, opts = got

        def work(progress, cancelled):
            doc = convert.images_to_pdf(
                paths, opts, lambda i, n: progress(i, n, f"Bild {i} von {n} …"), cancelled
            )
            try:
                return doc.tobytes(garbage=3, deflate=True)
            finally:
                doc.close()

        def done(data, was_cancelled):
            if was_cancelled:
                self.statusBar().showMessage("Abgebrochen", 4000)
                return
            name = (paths[0].stem if len(paths) == 1 else "Bilder") + ".pdf"
            session = DocumentSession.from_bytes(data, name=name)
            session.dirty = True
            self.add_session(session)
            self.statusBar().showMessage(
                f"PDF aus {len(paths)} Bild{'ern' if len(paths) != 1 else ''} erstellt – "
                "noch nicht gespeichert",
                6000,
            )

        run_with_progress(
            self, "Bilder zu PDF", "Bilder werden eingefügt …", work, done, self.show_error
        )

    # ---- PDF → Text -------------------------------------------------------------------

    def export_text(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = ExportTextDialog(tab.session.page_count, tab.current_page, self)
        pages = _exec_until_valid(dlg, dlg.range.pages)
        if pages is None:
            return
        start = self._default_dir(tab) / (Path(tab.session.display_name).stem + ".txt")
        target, _ = QFileDialog.getSaveFileName(
            self, "Text speichern", str(start), "Textdateien (*.txt);;Alle Dateien (*)"
        )
        if not target:
            return
        marks, keep = dlg.marks.isChecked(), dlg.layout_keep.isChecked()
        data = self._snapshot(tab)

        def work(progress, cancelled):
            with pymupdf.open("pdf", data) as doc:
                text = convert.pdf_to_text(doc, pages, marks, keep)
            convert.write_text_file(text, Path(target))
            return text

        def done(text, _cancelled):
            empty = not text.replace("=", "").replace("Seite", "").strip(" \n0123456789\f")
            msg = f"Text gespeichert: {target}"
            if empty:
                msg += (
                    "\n\nDie Seiten enthalten keinen Text. Bei gescannten Seiten zuerst "
                    "„Sicherheit › Texterkennung (OCR)“ ausführen."
                )
            self._done_with_folder(msg, Path(target).parent)

        run_with_progress(
            self, "Als Text exportieren", "Text wird gelesen …", work, done, self.show_error
        )

    # ---- Komprimieren -----------------------------------------------------------------

    def compress_pdf(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        dlg = CompressDialog(tab.session.is_encrypted, self)
        if not dlg.exec():
            return
        quality, custom = dlg.preset()
        stem = Path(tab.session.display_name).stem
        start = self._default_dir(tab) / f"{stem}_komprimiert.pdf"
        target, _ = QFileDialog.getSaveFileName(
            self, "Komprimiertes PDF speichern", str(start), PDF_FILTER
        )
        if not target:
            return
        target = Path(target if target.lower().endswith(".pdf") else target + ".pdf")
        if tab.session.path and target.resolve() == tab.session.path.resolve():
            self.show_error(
                FuchsError(
                    "Bitte einen anderen Dateinamen wählen – das Original bleibt unverändert."
                )
            )
            return
        data = self._snapshot(tab)
        before = len(data)
        if tab.session.path and not tab.session.dirty:
            with contextlib.suppress(OSError):
                before = tab.session.path.stat().st_size

        def work(progress, cancelled):
            progress(0, 0, "Bilder werden neu komprimiert …")
            out = convert.compress_bytes(data, quality, custom)
            convert.atomic_write(target, out)
            return len(out)

        def done(after, _cancelled):
            pct = 0 if before <= 0 else max(0.0, 100 * (1 - after / before))
            msg = (
                f"{size_text(before)} → {size_text(after)} ({pct:.0f} % kleiner).\n"
                f"Gespeichert: {target}"
            )
            if pct < 3:
                msg += (
                    "\n\nDie Datei liess sich kaum verkleinern – sie enthält wenige oder "
                    "bereits gut komprimierte Bilder."
                )
            self._offer_open(target, msg)

        run_with_progress(self, "PDF komprimieren", "Komprimiere …", work, done, self.show_error)

    # ---- Vergleichen ------------------------------------------------------------------

    def compare_pdfs(self) -> None:
        tab = self.current_tab()
        current = str(tab.session.path) if tab and tab.session.path else ""
        dlg = CompareDialog(current, self)
        got = _exec_until_valid(dlg, dlg.paths)
        if got is None:
            return
        a_path, b_path = got
        ignore = dlg.ignore_case.isChecked()
        # Ist eine Datei mit ungespeicherten Änderungen offen, deren aktuellen Stand nehmen
        sources = {}
        for p in (a_path, b_path):
            open_tab = self._find_tab(p)
            if open_tab is not None and open_tab.session.dirty:
                sources[p] = self._snapshot(open_tab)

        def load(p: Path) -> pymupdf.Document:
            try:
                data = sources.get(p) or p.read_bytes()
                doc = pymupdf.open("pdf", data)
            except Exception as exc:
                raise FuchsError(f"„{p.name}“ ist kein lesbares PDF.", detail=str(exc)) from exc
            if doc.needs_pass:
                raise FuchsError(
                    f"„{p.name}“ ist passwortgeschützt. Bitte zuerst den Schutz entfernen."
                )
            return doc

        def work(progress, cancelled):
            progress(0, 0, "Text wird verglichen …")
            a, b = load(a_path), load(b_path)
            try:
                result = compare.compare_documents(a, b, ignore)
                progress(0, 0, "Bericht wird erstellt …")
                rep = compare.build_report(a, b, result, a_path.name, b_path.name)
                data = rep.tobytes(garbage=3, deflate=True)
                rep.close()
            finally:
                a.close()
                b.close()
            return result, data

        def done(res, _cancelled):
            result, data = res
            session = DocumentSession.from_bytes(
                data, name=f"Vergleich {a_path.stem} – {b_path.stem}.pdf"
            )
            session.dirty = True
            new_tab = self.add_session(session)
            if result.identical:
                QMessageBox.information(
                    self, "PDFs vergleichen", "Keine Textunterschiede gefunden."
                )
            else:
                new_tab.view.go_to_page(1 if session.page_count > 1 else 0)
                self.statusBar().showMessage(
                    f"{len(result.changes)} Unterschiede – Übersicht auf Seite 1", 8000
                )

        run_with_progress(self, "PDFs vergleichen", "Vergleiche …", work, done, self.show_error)

    # ---- Stapelverarbeitung -----------------------------------------------------------

    def batch_process(self) -> None:
        tab = self.current_tab()
        dlg = BatchDialog(str(self._default_dir(tab)), self, self.settings.ocr_language)
        if not dlg.exec():
            return
        try:
            job = dlg.job()
        except FuchsError as exc:
            self.show_error(exc)
            return

        def work(progress, cancelled):
            def prog(i, n, f):
                progress(i, n, f"{min(i + 1, n)} von {n}: {f.name}")

            return batch.run_batch(job, prog, cancelled)

        def done(report, _cancelled):
            rep = BatchReportDialog(report, job.target, self)
            rep.open_btn.clicked.connect(lambda: self._open_folder(job.target))
            rep.exec()

        run_with_progress(self, "Stapelverarbeitung", "Starte …", work, done, self.show_error)
