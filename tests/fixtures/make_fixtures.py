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
        page.insert_text((72, 130), "PDFuchs Testdokument – Grüsse aus Zürich.", fontsize=12)
    doc.set_metadata({"title": "Testdokument", "author": "PDFuchs Tests"})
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


PARAGRAPH = (
    "Wir danken Ihnen für Ihre Anfrage und bieten Ihnen die folgenden Leistungen an. "
    "Alle Preise verstehen sich in Schweizer Franken und zuzüglich Mehrwertsteuer. "
    "Das Angebot ist dreissig Tage gültig."
)


def edit_pdf() -> bytes:
    """Seite 1: Überschrift (fett), Absatz über mehrere Zeilen, zentrierte Zeile, Grafik und
    Bild; Seite 2 ist um 90° gedreht. Schriften sind eingebettete Teilmengen (wie im Alltag)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="AriB", fontfile="C:/Windows/Fonts/arialbd.ttf")
    page.insert_font(fontname="Ari", fontfile="C:/Windows/Fonts/arial.ttf")
    page.insert_text(
        (72, 90), "Angebot Nr. 42", fontname="AriB", fontsize=20, color=(0.1, 0.2, 0.6)
    )
    page.insert_textbox((72, 120, 380, 220), PARAGRAPH, fontname="Ari", fontsize=11)
    page.insert_textbox(
        (72, 260, 523, 280), "Zentrierte Zeile", fontname="Ari", fontsize=11, align=1
    )
    page.insert_text((72, 330), "Mit freundlichen Grüssen", fontname="Ari", fontsize=11)
    page.draw_rect((72, 400, 300, 440), color=(0, 0, 0), fill=(0.9, 0.9, 0.2))
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    page.insert_image((320, 400, 360, 440), pixmap=pix)
    rot = doc.new_page(width=595, height=842)
    rot.set_rotation(90)
    rot.insert_font(fontname="Ari", fontfile="C:/Windows/Fonts/arial.ttf")
    origin = pymupdf.Point(72, 100) * rot.derotation_matrix
    rot.insert_text(origin, "Gedrehte Seite", fontname="Ari", fontsize=14, rotate=90)
    doc.subset_fonts()
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


def scan_pdf() -> bytes:
    """Zwei 'gescannte' Seiten: nur Bilder, kein Text. Seite 2 ist um 90° gedreht."""
    src = pymupdf.open()
    sp = src.new_page(width=595, height=842)
    sp.insert_text((72, 120), "Rechnung Nummer 4711", fontsize=22)
    sp.insert_text((72, 170), "Grüsse aus Zürich", fontsize=22)
    sp.insert_text((72, 220), "Betrag 250 Franken", fontsize=22)
    pix = sp.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_image(p1.rect, pixmap=pix)
    p2 = doc.new_page(width=595, height=842)
    p2.set_rotation(90)
    # Bild so einfügen, dass es auf der gedrehten Seite aufrecht erscheint
    vis = pymupdf.Rect(0, 0, 842, 595)
    sp2 = src.new_page(width=842, height=595)
    sp2.insert_text((72, 120), "Querformat Vertrag Seite", fontsize=22)
    pix2 = sp2.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    p2.insert_image(vis * p2.derotation_matrix, pixmap=pix2, rotate=90)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


COMPARE_A = [
    "Mietvertrag für die Wohnung an der Seestrasse 12.",
    "Der Mietzins beträgt 1800 Franken pro Monat.",
    "Die Kündigungsfrist beträgt drei Monate.",
    "Haustiere sind nicht erlaubt.",
]
COMPARE_B = [
    "Mietvertrag für die Wohnung an der Seestrasse 12.",
    "Der Mietzins beträgt 1950 Franken pro Monat.",
    "Die Kündigungsfrist beträgt drei Monate.",
    "Ein Parkplatz ist inbegriffen.",
]


def compare_pdf(lines: list[str], second_page: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + i * 30), line, fontsize=12, fontname="helv")
    page2 = doc.new_page()
    page2.insert_text((72, 100), second_page, fontsize=12, fontname="helv")
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data


def fill_form_pdf() -> bytes:
    """Flaches Formular ohne Formularfelder: Kästchen, Linien, Tabelle aus Einzellinien,
    hinterlegte Felder, Ankreuz- und Zeichenkästchen. Seite 2 ist um 90° gedreht."""
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((60, 60), "Anmeldung Sportverein", fontsize=16, fontname="hebo")
    y = 100
    for label in ["Name:", "Vorname:", "Strasse, Nr.:"]:
        p.insert_text((60, y + 14), label, fontsize=10)
        p.draw_rect((160, y, 500, y + 20), color=(0, 0, 0), width=0.8)
        y += 32
    # Telefon mit Unterstrichen, E-Mail mit Linie
    p.insert_text((60, 210), "Telefon: ______________________________", fontsize=10)
    p.insert_text((60, 240), "E-Mail", fontsize=10)
    p.draw_line((160, 242), (500, 242), width=0.6)
    # Ankreuzfelder
    p.insert_text((60, 272), "Mitglied:", fontsize=10)
    for i, label in enumerate(["Ja", "Nein"]):
        x = 160 + i * 80
        p.draw_rect((x, 262, x + 11, 273), width=0.8)
        p.insert_text((x + 16, 272), label, fontsize=10)
    # Zeichenkästchen für das Geburtsdatum
    p.insert_text((60, 304), "Geburtsdatum:", fontsize=10)
    for i in range(8):
        p.draw_rect((160 + i * 16, 290, 176 + i * 16, 310), width=0.8)
    # Tabelle aus einzelnen Linien (so erzeugen sie viele Programme)
    top, rows, cols = 330, 4, [60, 300, 400, 500]
    for r in range(rows + 1):
        p.draw_line((cols[0], top + r * 20), (cols[-1], top + r * 20), width=0.6)
    for x in cols:
        p.draw_line((x, top), (x, top + rows * 20), width=0.6)
    for x, head in zip(cols, ["Kurs", "Tag", "Preis"], strict=False):
        p.insert_text((x + 4, top + 14), head, fontsize=10)
    # Zelle mit Beschriftung oben, darunter Platz
    p.draw_rect((60, 430, 500, 480), width=0.8)
    p.insert_text((64, 440), "Bemerkungen", fontsize=7)
    # Hinterlegtes Feld ohne Rahmen
    p.insert_text((60, 512), "Mitgliedsnummer:", fontsize=10)
    p.draw_rect((160, 498, 300, 516), color=None, fill=(0.9, 0.93, 1.0))
    # Farbige Grafik (kein Feld) und Kopfzeilen-Strich (kein Feld)
    p.draw_rect((420, 40, 500, 70), color=(0, 0, 0), fill=(0.85, 0.1, 0.1))
    p.draw_line((60, 80), (535, 80), width=0.5)
    # Unterschriftslinie mit Beschriftung darunter
    p.draw_line((60, 600), (260, 600), width=0.6)
    p.insert_text((60, 612), "Datum, Unterschrift", fontsize=8)

    q = doc.new_page()
    q.insert_text((60, 80), "Ort:", fontsize=10)
    q.draw_rect((120, 66, 400, 86), width=0.8)
    q.set_rotation(90)
    data = doc.tobytes()
    doc.close()
    return data


def compare_fixtures() -> None:
    (HERE / "compare_a.pdf").write_bytes(compare_pdf(COMPARE_A, "Unterschrift Vermieter"))
    (HERE / "compare_b.pdf").write_bytes(compare_pdf(COMPARE_B, "Unterschrift Vermieter"))


def main() -> None:
    compare_fixtures()
    (HERE / "scan.pdf").write_bytes(scan_pdf())
    (HERE / "fill_form.pdf").write_bytes(fill_form_pdf())
    (HERE / "edit.pdf").write_bytes(edit_pdf())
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
