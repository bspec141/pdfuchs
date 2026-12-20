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


def other_pdf() -> bytes:
    """2 Seiten A5 quer, zum Einfügen und Zusammenführen."""
    doc = pymupdf.open()
    for i in range(1, 3):
        page = doc.new_page(width=595, height=420)
        page.insert_text((60, 80), f"Anhang {i}", fontsize=20)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


def large_pdf(pages: int = 600) -> bytes:
    """Grosses Dokument mit Gliederung: Kapitel alle 50 Seiten, Abschnitte alle 10."""
    doc = pymupdf.open()
    toc = []
    for i in range(1, pages + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 90), f"Seite {i} von {pages}", fontsize=18)
        page.draw_rect(pymupdf.Rect(72, 120, 523, 770), color=(0.6, 0.6, 0.6), width=0.5)
        for line in range(20):
            page.insert_text((90, 160 + line * 28), f"Zeile {line + 1} auf Seite {i}", fontsize=10)
        if i % 50 == 1:
            toc.append([1, f"Kapitel {i // 50 + 1}", i])
        elif i % 10 == 1:
            toc.append([2, f"Abschnitt ab Seite {i}", i])
    page = doc[pages - 1]
    page.insert_text((72, 800), "Schlusswort Einhorn", fontsize=12)
    doc.set_toc(toc)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


def main() -> None:
    (HERE / "other.pdf").write_bytes(other_pdf())
    (HERE / "large.pdf").write_bytes(large_pdf())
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
