"""Selbsttest der gebündelten App (``PDFuchs.exe --selftest ergebnis.txt``).

Prüft ohne Oberfläche, ob alle Bausteine im Installer-Bundle funktionieren: Rendern,
Text bearbeiten, OCR mit den mitgelieferten Sprachdaten, Signieren/Prüfen (pyHanko),
Verschlüsselung, Komprimieren, TIFF, Vergleich, Formular-Erkennung und Drucken
(in eine PDF-Datei, ohne echten Drucker).
Wird im Release-Workflow ausgeführt.
"""

from __future__ import annotations

import datetime as dt
import tempfile
import traceback
from pathlib import Path


def _check_render(log) -> None:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "PDFuchs Selbsttest", fontsize=20)
    pix = page.get_pixmap(dpi=50)
    assert pix.width > 0
    log(f"Rendern ok (PyMuPDF {pymupdf.VersionBind})")


def _check_text_edit(log) -> None:
    import pymupdf

    from pdfuchs.core import text_edit as te

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Alter Text", fontsize=14, fontname="helv")
    blk = te.text_blocks(page)[0]
    te.edit_block(page, blk, "Neuer Text äöü", blk.font_choice(), blk.size, blk.color)
    assert "Neuer Text äöü" in page.get_text().replace("\xa0", " ")
    log("Text bearbeiten ok")


def _check_ocr(log) -> None:
    import pymupdf

    from pdfuchs.core import ocr

    src = pymupdf.open()
    sp = src.new_page()
    sp.insert_text((72, 120), "Rechnung Zürich 4711", fontsize=24)
    pix = sp.get_pixmap(dpi=150)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    td = ocr.tessdata_dir()
    n = ocr.ocr_page(page)
    text = page.get_text()
    assert n >= 2 and "Rechnung" in text, text
    log(f"OCR ok ({n} Wörter, Sprachdaten: {td})")


def _check_signing(log, tmp: Path) -> None:
    import pymupdf
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    from pdfuchs.core import forms
    from pdfuchs.core import security as sec

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PDFuchs Selbsttest")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pfx = tmp / "test.pfx"
    pfx.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"t", key, cert, None, serialization.BestAvailableEncryption(b"pw")
        )
    )
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Vertrag")
    forms.add_signature_field(page, (72, 600, 272, 660), "Unterschrift")
    data = doc.tobytes()
    signed = sec.sign_pdf(data, sec.SignRequest(pfx, "pw", "Unterschrift"))
    st = sec.verify_signatures(signed)
    assert st and st[0].intact and st[0].valid, st
    enc = pymupdf.open("pdf", signed)
    assert forms.list_fields(enc)[0].signed
    log(f"Signieren und Prüfen ok ({len(sec.windows_trust_roots())} Stammzertifikate gelesen)")


def _check_encryption(log) -> None:
    import pymupdf

    from pdfuchs.core import security as sec

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "geheim")
    kw = sec.Encryption("a", "b", {"print"}).save_kwargs()
    data = doc.tobytes(**kw)
    back = pymupdf.open("pdf", data)
    assert back.needs_pass and back.authenticate("a")
    log("AES-256-Verschlüsselung ok")


def _check_convert(log, tmp: Path) -> None:
    import pymupdf

    from pdfuchs.core import compare, convert

    doc = pymupdf.open()
    for i in range(2):
        doc.new_page().insert_text((72, 72), f"Seite {i + 1} Inhalt")
    files = convert.pdf_to_images(doc, [0, 1], tmp, "t", convert.ImageExport("tiff", 40))
    assert pymupdf.open(files[0]).page_count == 2
    small = convert.compress_bytes(doc.tobytes(), "low")
    assert pymupdf.open("pdf", small).page_count == 2
    other = pymupdf.open("pdf", doc.tobytes())
    other[0].insert_text((72, 120), "neu")
    res = compare.compare_documents(doc, other)
    assert len(res.changes) == 1
    log("TIFF, Komprimieren und Vergleich ok")


def _check_fill(log) -> None:
    import pymupdf

    from pdfuchs.core import fill

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 114), "Name:", fontsize=10)
    page.draw_rect((160, 100, 500, 120), width=0.8)
    page.draw_rect((160, 140, 171, 151), width=0.8)
    areas = fill.detect_fill_areas(page)
    assert sorted(a.kind for a in areas) == ["checkbox", "text"], areas
    text = next(a for a in areas if a.kind == "text")
    fill.fill_text(page, text, "Änne Müller")
    assert "Änne Müller" in page.get_text()
    log("Formular-Erkennung und Ausfüllen ok")


def _check_print(log, tmp: Path) -> None:
    import pymupdf
    from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
    from PySide6.QtWidgets import QApplication

    from pdfuchs.core.session import DocumentSession
    from pdfuchs.ui.printing import PrintOptions, paint_document

    # QApplication (nicht QGuiApplication), damit danach auch Widgets funktionieren
    _app = QApplication.instance() or QApplication(["pdfuchs-selftest"])
    src = pymupdf.open()
    src.new_page().draw_rect((0, 0, 595, 421), color=(0, 0, 0), fill=(0, 0, 0))
    src.new_page(width=842, height=595).insert_text((72, 72), "Quer", fontsize=40)
    session = DocumentSession.from_bytes(src.tobytes(), name="druck.pdf")
    out = tmp / "druck.pdf"
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(out))
    printer.setResolution(150)
    assert paint_document(printer, session, [0, 1], PrintOptions()) == 2
    with pymupdf.open(out) as printed:
        assert len(printed) == 2
        pix = printed[0].get_pixmap(dpi=20)
        dark = sum(1 for i in range(0, len(pix.samples), 3) if pix.samples[i] < 128)
        assert dark > pix.width * pix.height * 0.3, dark
    names = QPrinterInfo.availablePrinterNames()
    log(f"Drucken ok ({len(names)} Drucker gefunden)")


def run(target: Path) -> int:
    lines: list[str] = []
    ok = True

    def log(msg: str) -> None:
        lines.append(msg)

    from pdfuchs import __version__

    log(f"PDFuchs {__version__} Selbsttest")
    with tempfile.TemporaryDirectory(prefix="pdfuchs-selftest-") as d:
        tmp = Path(d)
        for check in (
            _check_render,
            _check_text_edit,
            _check_ocr,
            lambda lg: _check_signing(lg, tmp),
            _check_encryption,
            lambda lg: _check_convert(lg, tmp),
            _check_fill,
            lambda lg: _check_print(lg, tmp),
        ):
            try:
                check(log)
            except Exception:
                ok = False
                log("FEHLER:\n" + traceback.format_exc())
    lines.append("ERGEBNIS: OK" if ok else "ERGEBNIS: FEHLER")
    Path(target).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1
