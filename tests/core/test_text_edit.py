from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core import text_edit as te
from pdfuchs.core.errors import FuchsError


@pytest.fixture
def doc(fixtures):
    d = pymupdf.open(fixtures / "edit.pdf")
    yield d
    d.close()


def _block(page, startswith):
    return next(b for b in te.text_blocks(page) if b.text.startswith(startswith))


def _text(page) -> str:
    return page.get_text().replace("\xa0", " ")


def _reopen(doc):
    return pymupdf.open("pdf", doc.tobytes(garbage=3, deflate=True))


def test_normalize_font_name():
    assert te.normalize_font_name("ABCDEF+TimesNewRomanPS-BoldItalicMT") == (
        "timesnewroman",
        True,
        True,
    )
    assert te.normalize_font_name("ArialMT") == ("arial", False, False)
    assert te.normalize_font_name("Helvetica-Oblique") == ("helvetica", False, True)
    assert te.normalize_font_name("Calibri,Bold") == ("calibri", True, False)


def test_resolve_font_matches_family_or_falls_back():
    arial = te.resolve_font("ABCDEF+Arial-BoldMT")
    assert arial.exact and "fett" in arial.display
    odd = te.resolve_font("XYZABC+FrutigerLTStd-Roman", flags=0)
    assert not odd.exact
    assert "Ersatz" in odd.note and "FrutigerLTStd-Roman" in odd.note
    serif = te.resolve_font("Minion", flags=te.FLAG_SERIF)
    assert "Times" in serif.display
    mono = te.resolve_font("Whatever", flags=te.FLAG_MONO)
    assert "Courier" in mono.display


def test_base14_fallback_without_system_fonts(monkeypatch, tmp_path):
    monkeypatch.setattr(te, "font_dirs", lambda: [tmp_path])
    te._find_font_file.cache_clear()
    try:
        choice = te.new_text_font("arial", bold=True)
        assert choice.key == "hebo"
        assert choice.font.text_length("Hallo", 12) > 0
    finally:
        te._find_font_file.cache_clear()


def test_blocks_detect_layout(doc):
    blocks = te.text_blocks(doc[0])
    head = _block(doc[0], "Angebot")
    assert head.size == pytest.approx(20)
    assert head.flags & te.FLAG_BOLD or "Bold" in head.font
    assert head.color == pytest.approx((0.1, 0.2, 0.6), abs=0.01)
    para = _block(doc[0], "Wir danken")
    assert para.paragraph and len(para.lines) >= 3
    assert "\n" not in para.text and "Leistungen an." in para.text
    assert len(blocks) == 4


def test_block_at(doc):
    page = doc[0]
    blk = te.block_at(page, (100, 85))
    assert blk is not None and blk.text == "Angebot Nr. 42"
    assert te.block_at(page, (500, 700)) is None


def test_edit_heading_keeps_style_and_other_content(doc):
    page = doc[0]
    blk = _block(page, "Angebot")
    images_before = len(page.get_images())
    drawings_before = len(page.get_drawings())
    res = te.edit_block(page, blk, "Offerte Nr. 43")
    assert res.font.exact
    d2 = _reopen(doc)
    p2 = d2[0]
    text = _text(p2)
    assert "Offerte Nr. 43" in text and "Angebot Nr" not in text
    assert not text.strip().startswith("\xa0") and text.lstrip()[:3] != "   "
    assert "Mit freundlichen Grüssen" in text and "Wir danken" in text
    new = _block(p2, "Offerte")
    assert new.size == pytest.approx(20)
    assert new.color == pytest.approx((0.1, 0.2, 0.6), abs=0.01)
    assert abs(new.lines[0].origin[0] - blk.lines[0].origin[0]) < 1
    assert abs(new.lines[0].origin[1] - blk.lines[0].origin[1]) < 1
    assert len(p2.get_images()) == images_before
    assert len(p2.get_drawings()) == drawings_before


def test_edit_paragraph_reflows_within_width(doc):
    page = doc[0]
    blk = _block(page, "Wir danken")
    x0, _, x1, _ = blk.bbox
    new_text = blk.text.replace("folgenden", "folgenden, sorgfältig ausgewählten")
    res = te.edit_block(page, blk, new_text)
    assert res.lines >= len(blk.lines)
    p2 = _reopen(doc)[0]
    new = _block(p2, "Wir danken")
    assert "sorgfältig ausgewählten Leistungen" in new.text
    assert new.bbox[0] >= x0 - 1 and new.bbox[2] <= x1 + 1  # bleibt in der Breite
    # Suche findet Wortfolgen mit normalen Leerzeichen
    assert p2.search_for("sorgfältig ausgewählten")


def test_edit_with_umlauts_and_symbols(doc):
    page = doc[0]
    blk = _block(page, "Mit freundlichen")
    te.edit_block(page, blk, "Freundliche Grüsse – Preis 12 € „netto“")
    p2 = _reopen(doc)[0]
    assert "Freundliche Grüsse – Preis 12 € „netto“" in p2.get_text()


def test_empty_text_deletes_block(doc):
    page = doc[0]
    blk = _block(page, "Mit freundlichen")
    res = te.edit_block(page, blk, "   ")
    assert res.lines == 0
    assert "freundlichen" not in _text(_reopen(doc)[0])


def test_edit_on_rotated_page_stays_upright(doc):
    page = doc[1]
    blk = _block(page, "Gedrehte")
    te.edit_block(page, blk, "Neu gesetzt")
    p2 = _reopen(doc)[1]
    new = _block(p2, "Neu gesetzt")
    assert new.angle == blk.angle
    old_vis = pymupdf.Point(blk.lines[0].origin) * page.rotation_matrix
    new_vis = pymupdf.Point(new.lines[0].origin) * p2.rotation_matrix
    assert abs(old_vis.x - new_vis.x) < 1 and abs(old_vis.y - new_vis.y) < 1
    m = pymupdf.Matrix(p2.rotation_matrix)
    m.e = m.f = 0
    v = pymupdf.Point(*new.direction) * m
    assert (round(v.x, 3), round(v.y, 3)) == (1, 0)


def test_edit_keeps_pending_user_redactions(doc):
    page = doc[0]
    page.add_redact_annot((72, 320, 250, 335), fill=(0, 0, 0))
    blk = _block(page, "Angebot")
    te.edit_block(page, blk, "Neu")
    redacts = list(page.annots(types=[pymupdf.PDF_ANNOT_REDACT]))
    assert len(redacts) == 1
    assert "Mit freundlichen Grüssen" in _text(page)  # nicht angewendet


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_add_text_visual_position_on_rotated_pages(rotation):
    d = pymupdf.open()
    page = d.new_page()
    page.set_rotation(rotation)
    font = te.new_text_font("arial")
    rect = te.add_text(page, (100, 150), "Hallo PDFuchs\nZweite Zeile", font, 14, (0.8, 0, 0))
    assert rect.x0 == 100 and rect.y0 == 150 and rect.height > 28
    words = page.get_text("words")
    assert [w[4] for w in words] == ["Hallo", "PDFuchs", "Zweite", "Zeile"]
    first = pymupdf.Rect(words[0][:4]) * page.rotation_matrix
    assert first.x0 == pytest.approx(100, abs=2)
    assert first.y0 == pytest.approx(150, abs=4)
    line = page.get_text("dict")["blocks"][0]["lines"][0]
    m = pymupdf.Matrix(page.rotation_matrix)
    m.e = m.f = 0
    v = pymupdf.Point(*line["dir"]) * m
    assert (round(v.x, 3), round(v.y, 3)) == (1, 0)


def test_add_text_wraps_to_width():
    d = pymupdf.open()
    page = d.new_page()
    font = te.new_text_font("timesnewroman", italic=True)
    te.add_text(page, (72, 72), "eins zwei drei vier fünf sechs sieben acht", font, 12, width=80)
    lines = page.get_text("dict")["blocks"][0]["lines"]
    assert len(lines) >= 3
    assert all(ln["bbox"][2] <= 72 + 80 + 1 for ln in lines)


def test_add_text_rejects_empty():
    d = pymupdf.open()
    with pytest.raises(FuchsError):
        te.add_text(d.new_page(), (10, 10), " \n ", te.new_text_font("arial"), 12)


def test_wrap_text_hard_breaks_long_word():
    font = te.new_text_font("arial").font
    lines = te.wrap_text("Donaudampfschifffahrtsgesellschaft", font, 12, 60)
    assert len(lines) > 1
    assert "".join(lines) == "Donaudampfschifffahrtsgesellschaft"
