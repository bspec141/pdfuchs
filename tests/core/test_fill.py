"""Erkennung ausfüllbarer Stellen in flachen PDFs und Ausfüllen mit echten Formularfeldern."""

from __future__ import annotations

import io

import pymupdf
import pytest

from pdfuchs.core import annotations as an
from pdfuchs.core import fill


@pytest.fixture
def form(fixtures):
    doc = pymupdf.open(fixtures / "fill_form.pdf")
    yield doc
    doc.close()


def kinds(areas):
    out: dict[str, int] = {}
    for a in areas:
        out[a.kind] = out.get(a.kind, 0) + 1
    return out


def area_near(areas, x, y):
    hits = [a for a in areas if a.contains((x, y), 1)]
    assert hits, f"keine Stelle bei {x},{y}"
    return hits[0]


def test_detects_boxes_lines_cells_and_checkboxes(form):
    areas = fill.detect_fill_areas(form[0])
    k = kinds(areas)
    assert k["checkbox"] == 2
    assert k["comb"] == 1
    assert k["multiline"] == 1
    # 3 Kästchen, Telefon (Unterstriche), E-Mail (Linie), 9 Tabellenzellen,
    # Mitgliedsnummer (hinterlegt), Unterschriftslinie
    assert k["text"] == 3 + 1 + 1 + 9 + 1 + 1
    sources = {a.source for a in areas}
    assert sources == {"box", "line", "underscore", "shade"}


def test_box_area_is_inside_the_drawn_rectangle(form):
    areas = fill.detect_fill_areas(form[0])
    name = area_near(areas, 300, 110)
    assert name.kind == "text"
    x0, y0, x1, y1 = name.rect
    assert 160 <= x0 <= 163 and 100 <= y0 <= 102 and 498 <= x1 <= 500 and 118 <= y1 <= 120


def test_comb_counts_the_character_boxes(form):
    comb = next(a for a in fill.detect_fill_areas(form[0]) if a.kind == "comb")
    assert comb.cells == 8
    assert comb.rect[0] == pytest.approx(160, abs=1) and comb.rect[2] == pytest.approx(288, abs=1)


def test_label_on_top_leaves_the_space_below(form):
    remark = next(a for a in fill.detect_fill_areas(form[0]) if a.kind == "multiline")
    assert remark.rect[1] > 440  # unter der kleinen Beschriftung „Bemerkungen“
    assert remark.rect[3] < 480


def test_line_and_underscore_fields(form):
    areas = fill.detect_fill_areas(form[0])
    mail = area_near(areas, 300, 236)
    assert mail.source == "line" and mail.rect[3] <= 242
    phone = area_near(areas, 200, 205)
    assert phone.source == "underscore"
    assert phone.rect[0] > 95  # nach „Telefon:“
    sign = area_near(areas, 150, 595)
    assert sign.source == "line"


def test_table_header_and_graphics_are_not_fields(form):
    areas = fill.detect_fill_areas(form[0])
    # Kopfzeile der Tabelle („Kurs“, „Tag“, „Preis“), rote Fläche, Trennstrich unter dem Titel
    for x, y in [(70, 340), (310, 340), (410, 340), (460, 55), (300, 76)]:
        assert not any(a.contains((x, y)) for a in areas), (x, y)


@pytest.mark.parametrize("name", ["text.pdf", "compare_a.pdf", "edit.pdf", "other.pdf"])
def test_no_false_positives_in_normal_documents(fixtures, name):
    doc = pymupdf.open(fixtures / name)
    for page in doc:
        assert fill.detect_fill_areas(page) == []
    doc.close()


def test_large_document_has_no_fields_and_is_fast(fixtures):
    import time

    doc = pymupdf.open(fixtures / "large.pdf")
    t = time.perf_counter()
    found = sum(len(fill.detect_fill_areas(doc[i])) for i in range(30))
    assert found == 0
    assert (time.perf_counter() - t) / 30 < 0.05
    doc.close()


def test_fill_text_creates_a_real_field_with_umlauts(form):
    page = form[0]
    areas = fill.detect_fill_areas(page)
    name = area_near(areas, 300, 110)
    xref = fill.fill_text(page, name, "Änne Müller-Öztürk")
    widget = next(w for w in page.widgets() if w.xref == xref)
    assert widget.field_value == "Änne Müller-Öztürk"
    assert widget.text_fontsize == pytest.approx(fill.font_size_for(name))
    assert "Änne Müller-Öztürk" in page.get_text()
    # Die Stelle ist jetzt ein Formularfeld und wird nicht mehr als frei erkannt
    assert not any(a.contains((300, 110)) for a in fill.detect_fill_areas(page))


def test_fill_comb_multiline_and_checkbox(form):
    page = form[0]
    areas = fill.detect_fill_areas(page)
    comb = next(a for a in areas if a.kind == "comb")
    remark = next(a for a in areas if a.kind == "multiline")
    box = next(a for a in areas if a.kind == "checkbox")
    fill.fill_text(page, comb, "0102199099")  # zu lang: auf 8 Zeichen gekürzt
    fill.fill_text(page, remark, "Zeile eins\nZeile zwei")
    fill.fill_checkbox(page, box)
    widgets = {w.field_name: w for w in page.widgets()}
    comb_w = next(w for w in widgets.values() if w.text_maxlen == 8)
    assert comb_w.field_value == "01021990"
    assert comb_w.field_flags & pymupdf.PDF_TX_FIELD_IS_COMB
    multi = next(w for w in widgets.values() if w.field_value == "Zeile eins\nZeile zwei")
    assert multi.field_flags & (1 << 12)
    check = next(w for w in widgets.values() if w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX)
    assert check.field_value not in (False, "Off")


def test_filled_values_survive_save_and_reopen(form):
    page = form[0]
    area = area_near(fill.detect_fill_areas(page), 300, 142)
    fill.fill_text(page, area, "Hans")
    data = form.tobytes()
    again = pymupdf.open(stream=io.BytesIO(data), filetype="pdf")
    assert [w.field_value for w in again[0].widgets()] == ["Hans"]
    again.close()


def test_rotated_page(form):
    page = form[1]
    (area,) = fill.detect_fill_areas(page)
    xref = fill.fill_text(page, area, "Zürich")
    assert any(w.xref == xref for w in page.widgets())
    assert "Zürich" in page.get_text()


def test_font_size_fits_the_area():
    tiny = fill.FillArea(0, (0, 0, 100, 9), "text")
    normal = fill.FillArea(0, (0, 0, 100, 20), "text")
    comb = fill.FillArea(0, (0, 0, 80, 20), "comb", cells=8)
    assert fill.font_size_for(tiny) == 6.0
    assert fill.font_size_for(normal) == 11.0
    assert fill.font_size_for(comb) <= 9.0


def test_broken_drawings_do_not_raise(monkeypatch, form):
    def boom(self):
        raise RuntimeError("kaputter Inhalt")

    monkeypatch.setattr(pymupdf.Page, "get_drawings", boom)
    areas = fill.detect_fill_areas(form[0])
    assert all(a.source in ("underscore", "shade") for a in areas)


def test_freetext_umlaut_dots_are_not_clipped():
    """MuPDF setzt die erste Zeile zu hoch; PDFuchs rückt sie nach unten (Ä, Ö, Ü)."""
    doc = pymupdf.open()
    page = doc.new_page()
    xref = an.add_textbox(page, (50, 50, 300, 90), "Ägidius Öl", an.Style(fontsize=14))
    annot = next(a for a in page.annots() if a.xref == xref)
    ap = int(doc.xref_get_key(xref, "AP/N")[1].split()[0])
    stream = doc.xref_stream(ap).decode("latin-1")
    parts = stream.split()
    first_td = parts.index("Td")
    y0 = float(parts[first_td - 1])
    second_td = parts.index("Td", first_td + 1)
    baseline = y0 + float(parts[second_td - 1])
    height = annot.rect.height
    assert baseline + 0.92 * 14 <= height  # Umlautpunkte bleiben innerhalb des Rahmens
    doc.close()
