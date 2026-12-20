from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core.document import open_document
from pdfuchs.core.outline import get_outline
from pdfuchs.core.recent import add_recent, existing_only, remove_recent
from pdfuchs.core.render import all_page_sizes, render_page, rotate_rect
from pdfuchs.core.search import search_document, search_page


@pytest.fixture
def doc(fixtures):
    d = open_document(fixtures / "text.pdf")
    yield d
    d.close()


def test_search_finds_text_case_insensitive(doc):
    hits = list(search_document(doc, "zürich"))
    assert [h.page for h in hits] == [0, 1, 2]
    x0, y0, x1, y1 = hits[0].rect
    assert 60 < x0 < x1 and 100 < y0 < y1 < 140


def test_search_wraps_from_start(doc):
    assert [h.page for h in search_document(doc, "Seite", start=2)][:1] == [2]


def test_search_empty_query(doc):
    assert list(search_document(doc, "   ")) == []


def test_search_rect_follows_rotation(doc):
    doc[0].set_rotation(90)
    (hit,) = search_page(doc[0], "Seite 1")
    x0, y0, x1, y1 = hit.rect
    # Quer: die Zeile steht nun senkrecht am rechten Rand
    assert (y1 - y0) > (x1 - x0)
    assert x0 > doc[0].rect.width / 2


def test_search_large_document(fixtures):
    d = open_document(fixtures / "large.pdf")
    hits = list(search_document(d, "Einhorn"))
    assert [h.page for h in hits] == [599]
    d.close()


def test_outline_tree(fixtures):
    d = open_document(fixtures / "large.pdf")
    roots = get_outline(d)
    assert len(roots) == 12
    assert roots[0].title == "Kapitel 1"
    assert roots[0].page == 0
    assert [c.page for c in roots[0].children] == [10, 20, 30, 40]
    d.close()


def test_outline_empty(doc):
    assert get_outline(doc) == []


def test_render_page_size(doc):
    r = render_page(doc, 0, 1.0)
    assert (r.width, r.height) == (595, 842)
    assert len(r.samples) == r.stride * r.height
    r2 = render_page(doc, 0, 0.5, view_rotation=90)
    assert (r2.width, r2.height) == (421, 298)


def test_view_rotation_matches_page_rotation(doc):
    view = render_page(doc, 0, 0.3, view_rotation=90)
    doc[0].set_rotation(90)
    page = render_page(doc, 0, 0.3)
    assert (view.width, view.height) == (page.width, page.height)
    # Kantenglättung weicht minimal ab; falsche Drehrichtung ergäbe deutlich mehr
    diff = sum(abs(a - b) for a, b in zip(view.samples, page.samples, strict=True))
    assert diff / len(view.samples) < 0.5


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_rotate_rect_matches_pymupdf(doc, rot):
    page = doc[0]
    rect = (72.0, 100.0, 200.0, 140.0)
    w, h = page.rect.width, page.rect.height
    # Referenz: dieselbe Drehung wie beim Rendern, danach in den positiven Bereich schieben
    m = pymupdf.Matrix(1, 1).prerotate(rot)
    corners = pymupdf.Rect(0, 0, w, h) * m
    expected = (pymupdf.Rect(rect) * m).normalize()
    expected = (
        expected.x0 - corners.x0,
        expected.y0 - corners.y0,
        expected.x1 - corners.x0,
        expected.y1 - corners.y0,
    )
    got = rotate_rect(rect, w, h, rot)
    assert got == pytest.approx(expected, abs=0.01)


def test_all_page_sizes(doc):
    doc[1].set_rotation(90)
    sizes = all_page_sizes(doc)
    assert sizes[0] == (595, 842)
    assert sizes[1] == (842, 595)


def test_recent(tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    a.write_bytes(b"x")
    entries = add_recent([], a)
    entries = add_recent(entries, b)
    entries = add_recent(entries, a)
    assert entries == [str(a.resolve()), str(b.resolve())]
    assert existing_only(entries) == [str(a.resolve())]
    assert remove_recent(entries, a) == [str(b.resolve())]
    many = []
    for i in range(20):
        many = add_recent(many, tmp_path / f"{i}.pdf", limit=5)
    assert len(many) == 5


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_rotate_unrotate_point_roundtrip(rot):
    from pdfuchs.core.render import rotate_point, unrotate_point

    w, h = 595.0, 842.0
    for x, y in [(0, 0), (10, 20), (595, 842), (300, 100)]:
        rx, ry = rotate_point(x, y, w, h, rot)
        assert unrotate_point(rx, ry, w, h, rot) == pytest.approx((x, y))
        # konsistent mit rotate_rect
        r = rotate_rect((x, y, x, y), w, h, rot)
        assert (r[0], r[1]) == pytest.approx((rx, ry))
