"""Erzeugt die Test-PDFs in tests/fixtures. Die Ergebnisse werden eingecheckt.

Aufruf: python tests/fixtures/make_fixtures.py
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

HERE = Path(__file__).parent


def text_pdf() -> bytes:
    doc = pymupdf.open()
    for i in range(1, 4):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 90), f"Seite {i}", fontsize=24)
        page.insert_text((72, 130), "Blatt Testdokument – Grüsse aus Zürich.", fontsize=12)
    doc.set_metadata({"title": "Testdokument", "author": "Blatt Tests"})
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


def encrypted_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), "Geheimer Inhalt", fontsize=14)
    data = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="besitzer", user_pw="geheim"
    )
    doc.close()
    return data


def main() -> None:
    (HERE / "text.pdf").write_bytes(text_pdf())
    (HERE / "encrypted.pdf").write_bytes(encrypted_pdf())
    # Kein PDF, nur falsche Endung
    (HERE / "not_a_pdf.pdf").write_bytes(b"Das ist eine Textdatei mit .pdf-Endung.\n")
    # 0 Bytes
    (HERE / "empty.pdf").write_bytes(b"")
    # PDF-Header, danach nur Datenmüll: nicht reparierbar
    (HERE / "broken.pdf").write_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 8)
    # Echtes PDF, hinten abgeschnitten: PyMuPDF muss reparieren
    good = text_pdf()
    (HERE / "truncated.pdf").write_bytes(good[: int(len(good) * 0.8)])


if __name__ == "__main__":
    main()
