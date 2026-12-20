from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core import annotations as an
from pdfuchs.core.document import open_document
from pdfuchs.core.errors import FuchsError


@pytest.fixture
def doc(fixtures):
    d = open_document(fixtures / "text.pdf")
    yield d
    d.close()


def reopen(doc):
    """Speichern + neu öffnen: prüft, dass alles wirklich in der Datei steht."""
    return pymupdf.open(stream=doc.tobytes(), filetype="pdf")


STYLE = an.Style(color=(1, 0, 0), author="Tester")


def test_words_between_and_text(doc):
    page = doc[0]
    words = an.words_between(page, (75, 125), (300, 125))
    text = an.words_text(words)
    assert text.startswith("PDFuchs Testdokument")
    rects = an.line_rects(words)
    assert len(rects) == 1


def test_words_between_reversed_drag(doc):
    page = doc[0]
    a = an.words_text(an.words_between(page, (75, 90), (300, 125)))
    b = an.words_text(an.words_between(page, (300, 125), (75, 90)))
    assert a == b
    assert "\n" in a  # zwei Zeilen


@pytest.mark.parametrize("kind", ["Highlight", "Underline", "StrikeOut"])
def test_text_markup(doc, kind):
    page = doc[0]
    rects = an.line_rects(an.words_between(page, (75, 125), (200, 125)))
    xref = an.add_text_markup(page, kind, rects, STYLE, "wichtig")
    d2 = reopen(doc)
    (info,) = an.list_annotations(d2)
    assert info.kind == kind and info.author == "Tester" and info.content == "wichtig"
    assert info.xref == xref
    assert info.color == pytest.approx((1, 0, 0))


def test_markup_without_text_refused(doc):
    with pytest.raises(FuchsError):
        an.add_text_markup(doc[0], "Highlight", [], STYLE)


def test_note_textbox_ink_shapes_lines(doc):
    page = doc[0]
    an.add_note(page, (400, 100), "Bitte prüfen", STYLE)
    an.add_textbox(page, (100, 300, 300, 340), "Hallo Welt", STYLE)
    an.add_ink(page, [[(100, 400), (150, 420), (200, 400)]], STYLE)
    an.add_shape(page, "Square", (100, 500, 200, 560), STYLE)
    an.add_shape(page, "Circle", (250, 500, 350, 560), STYLE)
    an.add_line(page, (100, 600), (300, 600), STYLE)
    an.add_line(page, (100, 650), (300, 650), STYLE, arrow=True)
    kinds = [i.kind for i in an.list_annotations(reopen(doc))]
    assert kinds == ["Text", "FreeText", "Ink", "Square", "Circle", "Line", "Line"]
    arrow = [a for a in doc[0].annots() if a.type[1] == "Line"][1]
    assert arrow.line_ends[1] == pymupdf.PDF_ANNOT_LE_OPEN_ARROW


def test_textbox_shows_text_when_rendered(doc):
    page = doc[0]
    an.add_textbox(page, (100, 300, 300, 340), "Sichtbar", an.Style(color=(0, 0, 0)))
    d2 = reopen(doc)
    d2.bake(annots=True, widgets=False)
    assert "Sichtbar" in d2[0].get_text()


def test_too_small_refused(doc):
    with pytest.raises(FuchsError):
        an.add_shape(doc[0], "Square", (100, 100, 101, 101), STYLE)
    with pytest.raises(FuchsError):
        an.add_line(doc[0], (100, 100), (100.5, 100), STYLE)
    with pytest.raises(FuchsError):
        an.add_ink(doc[0], [[(1, 1)]], STYLE)


def test_text_stamp(doc):
    pix = an.render_text_stamp(an.TextStamp("GENEHMIGT", with_date=True), author="A. Muster")
    assert pix.alpha and pix.width > pix.height
    rect = an.stamp_rect((300, 300), pix)
    xref = an.add_stamp_image(doc[0], rect, pix, STYLE, "GENEHMIGT")
    info = an.get_annotation(doc[0], xref)
    assert info.kind == "Stamp" and info.content == "GENEHMIGT"
    # Der Stempel ist sichtbar (rote Pixel im gerenderten Bereich)
    clip = pymupdf.Rect(rect)
    img = doc[0].get_pixmap(clip=clip, dpi=72)
    reds = sum(
        1 for i in range(0, len(img.samples), 3) if img.samples[i] > 150 and img.samples[i + 1] < 90
    )
    assert reds > 20


def test_image_stamp_from_png(doc, tmp_path):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 30), False)
    pix.clear_with(80)
    png = tmp_path / "logo.png"
    pix.save(str(png))
    xref = an.add_stamp_image(doc[0], (100, 100, 160, 130), png.read_bytes(), STYLE, "Logo")
    assert an.get_annotation(doc[0], xref).kind == "Stamp"


def test_measure_scale():
    s = an.MeasureScale(1, 100, "mm")  # 1:100
    assert s.convert(72) == pytest.approx(2540)
    s2 = an.MeasureScale(10, 1, "m")  # 10 mm = 1 m
    assert s2.convert(72) == pytest.approx(2.54)
    assert s2.convert_area(72 * 72) == pytest.approx(2.54 * 2.54)
    assert s.label == "1 mm = 100 mm"


def test_polygon_math():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert an.polygon_area(sq) == 100
    assert an.polygon_perimeter(sq) == 40


def test_add_distance_and_delete_group(doc):
    page = doc[0]
    scale = an.MeasureScale()
    line, label, text = an.add_distance(page, (72, 700), (72 + 72 * 4, 700), scale, STYLE)
    assert text == "101,6 mm"
    infos = an.page_annotations(page)
    assert {i.kind for i in infos} == {"Line", "FreeText"}
    assert infos[0].group and infos[0].group == infos[1].group
    assert "Abstand: 101,6 mm" in an.get_annotation(page, line).content
    assert an.delete_annotation(page, label) == 2
    assert an.page_annotations(page) == []


def test_add_area(doc):
    page = doc[0]
    pts = [(100, 100), (172, 100), (172, 172), (100, 172)]  # 1 Zoll²
    xref, _label, text = an.add_area(page, pts, an.MeasureScale(), STYLE)
    assert text == "645,16 mm²"
    assert "Umfang: 101,6 mm" in an.get_annotation(page, xref).content
    with pytest.raises(FuchsError):
        an.add_area(page, pts[:2], an.MeasureScale(), STYLE)


def test_annotation_at_and_move(doc):
    page = doc[0]
    xref = an.add_shape(page, "Square", (100, 100, 200, 150), STYLE)
    assert an.annotation_at(page, (150, 120)) == xref
    assert an.annotation_at(page, (400, 400)) is None
    new = an.move_annotation(page, xref, 50, 10)
    r = an.get_annotation(page, new).rect
    assert r[0] == pytest.approx(150, abs=2) and r[1] == pytest.approx(110, abs=2)


def test_move_line_and_ink_keeps_style(doc):
    page = doc[0]
    line = an.add_line(page, (100, 100), (200, 100), an.Style(color=(0, 0, 1), width=3), arrow=True)
    new = an.move_annotation(page, line, 0, 50)
    info = an.get_annotation(page, new)
    assert info.color == pytest.approx((0, 0, 1))
    assert info.width == pytest.approx(3)
    a = next(a for a in page.annots() if a.xref == new)
    assert a.vertices[0][1] == pytest.approx(150, abs=0.5)
    assert a.line_ends[1] == pymupdf.PDF_ANNOT_LE_OPEN_ARROW
    ink = an.add_ink(page, [[(10, 10), (20, 20)]], STYLE)
    an.move_annotation(page, ink, 5, 5)


def test_move_measurement_moves_label(doc):
    page = doc[0]
    line, label, _ = an.add_distance(page, (100, 300), (300, 300), an.MeasureScale(), STYLE)
    before = an.get_annotation(page, label).rect
    an.move_annotation(page, line, 0, 40)
    labels = [i for i in an.page_annotations(page) if i.kind == "FreeText"]
    assert labels[0].rect[1] == pytest.approx(before[1] + 40, abs=1)


def test_markup_cannot_move(doc):
    page = doc[0]
    rects = an.line_rects(an.words_between(page, (75, 125), (200, 125)))
    xref = an.add_text_markup(page, "Highlight", rects, STYLE)
    with pytest.raises(FuchsError):
        an.move_annotation(page, xref, 10, 10)


def test_set_content_and_style(doc):
    page = doc[0]
    note = an.add_note(page, (300, 300), "alt", STYLE)
    an.set_content(page, note, "neu")
    assert an.get_annotation(page, note).content == "neu"
    box = an.add_textbox(page, (100, 300, 300, 340), "alt", an.Style(fontsize=16))
    box2 = an.set_content(page, box, "neuer Text")
    info = an.get_annotation(page, box2)
    assert info.content == "neuer Text"
    assert an._freetext_fontsize(next(a for a in page.annots() if a.xref == box2)) == 16
    sq = an.add_shape(page, "Square", (100, 400, 200, 450), STYLE)
    an.set_style(page, sq, color=(0, 1, 0), opacity=0.5, width=4)
    info = an.get_annotation(page, sq)
    assert info.color == pytest.approx((0, 1, 0))
    assert info.opacity == pytest.approx(0.5)
    assert info.width == pytest.approx(4)


def test_coordinates_on_rotated_page(doc):
    page = doc[0]
    page.set_rotation(90)
    # Sichtbar oben links (10, 10) liegt unrotiert am linken unteren Rand
    x, y = an.visual_to_page(page, 10, 10)
    assert x == pytest.approx(10) and y == pytest.approx(page.mediabox.height - 10)
    back = an.page_to_visual(page, (x - 1, y - 1, x + 1, y + 1))
    assert back[0] == pytest.approx(9) and back[1] == pytest.approx(9)


def test_list_ignores_links(doc):
    doc[0].insert_link(
        {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(0, 0, 50, 50), "uri": "https://example.org"}
    )
    assert an.list_annotations(doc) == []


def test_default_styles():
    styles = an.ToolStyles()
    assert styles.get("highlight").opacity == 0.5
    styles.get("highlight").color = (0, 1, 0)
    assert styles.get("highlight").color == (0, 1, 0)


def test_measurement_from_blatt_era_still_groups(doc):
    """Messungen, die noch unter dem alten Namen „Blatt“ gespeichert wurden, bleiben gekoppelt."""
    page = doc[0]
    line, label, _ = an.add_distance(page, (100, 300), (300, 300), an.MeasureScale(), STYLE)
    for x in (line, label):
        a = next(a for a in page.annots() if a.xref == x)
        a.set_info(subject="blatt-measure:abc123")
        a.update()
    assert an.get_annotation(page, line).group == "blatt-measure:abc123"
    an.delete_annotation(page, line)
    assert list(page.annots()) == []
