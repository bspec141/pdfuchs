"""Drucken und Druckvorschau mit dem normalen Windows-Druckdialog.

Die Seiten werden mit PyMuPDF gerastert (wie auf dem Bildschirm, also mit Kommentaren und
Formularwerten) und auf den Drucker gemalt. Seitenauswahl, Drucker und Kopien kommen aus dem
Druckdialog, Skalierung und Drehung aus den Einstellungen.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPaintEngine, QPainter
from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QApplication, QProgressDialog

from pdfuchs.core.errors import FuchsError
from pdfuchs.core.printing import Scaling, pages_to_print, place_page, print_dpi, render_for_print

if TYPE_CHECKING:
    from pdfuchs.core.session import DocumentSession
    from pdfuchs.ui.document_tab import DocumentTab

#: Die Vorschau braucht keine Druckauflösung; so bleibt sie auch bei langen PDFs schnell.
PREVIEW_DPI = 110


@dataclass(frozen=True)
class PrintOptions:
    scaling: Scaling = Scaling.FIT
    annots: bool = True
    auto_rotate: bool = True


class PrintCancelled(Exception):
    pass


def paint_document(
    printer: QPrinter,
    session: DocumentSession,
    pages: list[int],
    options: PrintOptions,
    dpi: int | None = None,
    progress=None,
) -> int:
    """Malt ``pages`` auf ``printer`` (Drucker oder Vorschau). Gibt die Zahl der Seiten zurück.

    ``progress(i, n)`` wird vor jeder Seite gerufen und darf ``PrintCancelled`` werfen.
    """
    painter = QPainter()
    if not painter.begin(printer):
        raise FuchsError(
            "Der Drucker konnte nicht gestartet werden. Ist er eingeschaltet und verbunden?"
        )
    done = 0
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        area = printer.pageRect(QPrinter.Unit.DevicePixel)
        res = printer.resolution() or 300
        units_per_pt = res / 72
        render_dpi = dpi or print_dpi(res)
        if not printer.supportsMultipleCopies() and printer.copyCount() > 1:
            copies = printer.copyCount()
            collate = printer.collateCopies()
        else:
            copies, collate = 1, True
        order = pages * copies if collate else [p for p in pages for _ in range(copies)]
        for i, index in enumerate(order):
            if progress is not None:
                progress(i, len(order))
            if i and not printer.newPage():
                raise FuchsError("Der Drucker hat die nächste Seite abgelehnt.")
            with session.lock:
                rect = session.doc[index].rect
                place = place_page(
                    rect.width,
                    rect.height,
                    area.width(),
                    area.height(),
                    units_per_pt,
                    options.scaling,
                    options.auto_rotate,
                )
                img = render_for_print(
                    session.doc, index, render_dpi, place.rotate, annots=options.annots
                )
            qimg = QImage(
                img.samples, img.width, img.height, img.stride, QImage.Format.Format_RGB888
            )
            painter.drawImage(QRectF(place.x, place.y, place.width, place.height), qimg)
            done += 1
    finally:
        painter.end()
    return done


class PrintActionsMixin:
    """Drucken (Ctrl+P) und Druckvorschau für das Hauptfenster."""

    def _print_options(self) -> PrintOptions:
        s = self.settings
        return PrintOptions(Scaling(s.print_scaling), s.print_annots, s.print_auto_rotate)

    def _printer(self, tab: DocumentTab) -> QPrinter:
        printer = getattr(self, "_shared_printer", None)
        if printer is None:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            self._shared_printer = printer  # Drucker und Papier bleiben für den nächsten Druck
        printer.setDocName(tab.session.display_name)
        printer.setFromTo(1, tab.session.page_count)
        printer.setPrintRange(QPrinter.PrintRange.AllPages)
        return printer

    @staticmethod
    def _chosen_pages(printer: QPrinter, tab: DocumentTab, selection: list[int]) -> list[int]:
        rng = printer.printRange()
        n = tab.session.page_count
        if rng == QPrinter.PrintRange.CurrentPage:
            return pages_to_print(n, current=tab.current_page)
        if rng == QPrinter.PrintRange.Selection:
            return pages_to_print(n, selection=selection)
        if rng == QPrinter.PrintRange.PageRange:
            return pages_to_print(n, printer.fromPage(), printer.toPage())
        return pages_to_print(n)

    def print_document(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        tab.tools.finish_editing()  # eben Getipptes soll mitgedruckt werden
        selection = tab.thumbs.selected_pages()
        printer = self._printer(tab)
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Drucken")
        opts = (
            QAbstractPrintDialog.PrintDialogOption.PrintPageRange
            | QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage
            | QAbstractPrintDialog.PrintDialogOption.PrintCollateCopies
            | QAbstractPrintDialog.PrintDialogOption.PrintShowPageSize
        )
        if len(selection) > 1:
            opts |= QAbstractPrintDialog.PrintDialogOption.PrintSelection
        dlg.setOptions(opts)
        if dlg.exec() != QPrintDialog.DialogCode.Accepted:
            return
        self._run_print(printer, tab, self._chosen_pages(printer, tab, selection))

    def _run_print(self, printer: QPrinter, tab: DocumentTab, pages: list[int]) -> None:
        if not pages:
            self.show_error(FuchsError("Im gewählten Bereich liegen keine Seiten."))
            return
        bar = QProgressDialog("Seiten werden an den Drucker gesendet …", "Abbrechen", 0, 0, self)
        bar.setWindowTitle("Drucken")
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(400)

        def progress(i: int, n: int) -> None:
            bar.setMaximum(n)
            bar.setValue(i)
            bar.setLabelText(f"Seite {i + 1} von {n} wird gedruckt …")
            QApplication.processEvents()
            if bar.wasCanceled():
                raise PrintCancelled

        try:
            count = paint_document(
                printer, tab.session, pages, self._print_options(), None, progress
            )
        except PrintCancelled:
            printer.abort()
            self.statusBar().showMessage("Druck abgebrochen.", 5000)
            return
        except FuchsError as exc:
            self.show_error(exc)
            return
        except Exception as exc:  # Treiberfehler sollen PDFuchs nicht beenden
            self.show_error(
                FuchsError("Drucken ist fehlgeschlagen.", detail=traceback.format_exc() or str(exc))
            )
            return
        finally:
            bar.close()
        target = printer.printerName() or "Drucker"
        self.statusBar().showMessage(
            f"{count} Seite{'n' if count != 1 else ''} an „{target}“ gesendet.", 6000
        )

    def print_preview(self) -> None:
        tab = self.current_tab()
        if not tab:
            return
        tab.tools.finish_editing()
        printer = self._printer(tab)
        dlg = QPrintPreviewDialog(printer, self)
        dlg.setWindowTitle(f"Druckvorschau – {tab.session.display_name}")
        dlg.resize(980, 760)
        errors: list[FuchsError] = []

        def paint(p: QPrinter) -> None:
            # Dieselbe Funktion malt die Vorschau und – über deren Druckknopf – den echten Druck.
            preview = p.paintEngine().type() == QPaintEngine.Type.Picture
            try:
                paint_document(
                    p,
                    tab.session,
                    pages_to_print(tab.session.page_count),
                    self._print_options(),
                    PREVIEW_DPI if preview else None,
                )
            except FuchsError as exc:
                errors.append(exc)

        dlg.paintRequested.connect(paint)
        dlg.exec()
        if errors:
            self.show_error(errors[0])
