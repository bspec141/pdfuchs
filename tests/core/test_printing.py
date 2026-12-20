from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core.printing import (
    MAX_PRINT_DPI,
    MIN_PRINT_DPI,
    Scaling,
    pages_to_print,
    place_page,
    print_dpi,
    render_for_print,
)

A4 = (595.0, 842.0)
# bedruckbarer Bereich eines A4-Blatts bei 600 dpi mit ca. 4 mm Rand
AREA = (4760.0, 6820.0)
U600 = 600 / 72


def test_fit_portrait_on_portrait_fills_area():
    p = place_page(*A4, *AREA, U600, Scaling.FIT)
    assert not p.rotate
    assert p.width == pytest.approx(AREA[0], rel=1e-3) or p.height == pytest.approx(AREA[1])
    assert p.width <= AREA[0] + 1e-6 and p.height <= AREA[1] + 1e-6
    # zentriert
    assert p.x == pytest.approx((AREA[0] - p.width) / 2)
    assert p.y == pytest.approx((AREA[1] - p.height) / 2)
    # Seitenverhältnis bleibt
    assert p.width / p.height == pytest.approx(A4[0] / A4[1], rel=1e-6)


def test_landscape_page_is_rotated_onto_portrait_paper():
    p = place_page(842, 595, *AREA, U600, Scaling.FIT)
    assert p.rotate
    assert p.width < p.height  # nach dem Drehen hochkant
    assert p.width / p.height == pytest.approx(595 / 842, rel=1e-6)


def test_auto_rotate_off_keeps_landscape_and_shrinks():
    p = place_page(842, 595, *AREA, U600, Scaling.FIT, auto_rotate=False)
    assert not p.rotate
    assert p.width == pytest.approx(AREA[0])
    assert p.height < AREA[1] / 2


def test_square_page_never_rotates():
    assert not place_page(500, 500, *AREA, U600).rotate


def test_shrink_keeps_small_pages_at_actual_size():
    small = place_page(300, 400, *AREA, U600, Scaling.SHRINK)
    assert small.width == pytest.approx(300 * U600)
    assert small.height == pytest.approx(400 * U600)
    big = place_page(1190, 1684, *AREA, U600, Scaling.SHRINK)  # A2
    assert big.width <= AREA[0] + 1e-6 and big.height <= AREA[1] + 1e-6


def test_fit_enlarges_small_pages():
    p = place_page(300, 400, *AREA, U600, Scaling.FIT)
    assert p.width > 300 * U600


def test_actual_size_may_exceed_area():
    p = place_page(*A4, *AREA, U600, Scaling.ACTUAL)
    assert p.width == pytest.approx(595 * U600)
    assert p.width > AREA[0]
    assert p.x < 0  # mittig, Ränder werden abgeschnitten


def test_place_rejects_empty_sizes():
    with pytest.raises(ValueError):
        place_page(0, 842, *AREA, U600)
    with pytest.raises(ValueError):
        place_page(*A4, 0, 0, U600)


@pytest.mark.parametrize(
    ("printer", "expected"),
    [
        (1200, MAX_PRINT_DPI),
        (600, MAX_PRINT_DPI),
        (300, 300),
        (200, 200),
        (96, MIN_PRINT_DPI),
        (0, MAX_PRINT_DPI),
    ],
)
def test_print_dpi_is_clamped(printer, expected):
    assert print_dpi(printer) == expected


def test_pages_to_print_ranges():
    assert pages_to_print(5) == [0, 1, 2, 3, 4]
    assert pages_to_print(5, 2, 4) == [1, 2, 3]
    assert pages_to_print(5, 4, 99) == [3, 4]
    assert pages_to_print(5, 0, 2) == [0, 1]
    assert pages_to_print(5, 4, 2) == []
    assert pages_to_print(5, current=3) == [3]
    assert pages_to_print(5, current=9) == []
    assert pages_to_print(5, selection=[4, 1, 4, 7]) == [4, 1]
    assert pages_to_print(0) == []


def test_render_for_print_size_rotation_and_annots(fixtures):
    doc = pymupdf.open(fixtures / "text.pdf")
    page = doc[0]
    page.add_rect_annot(pymupdf.Rect(0, 0, 595, 842)).update()  # roter Rahmen am Rand
    img = render_for_print(doc, 0, 100)
    assert abs(img.width - 595 * 100 / 72) <= 1.5
    assert abs(img.height - 842 * 100 / 72) <= 1.5
    rot = render_for_print(doc, 0, 100, rotate=True)
    assert (rot.width, rot.height) == (img.height, img.width)
    with_annot = render_for_print(doc, 0, 72, annots=True)
    without = render_for_print(doc, 0, 72, annots=False)
    assert with_annot.samples != without.samples
    # oben links: mit Kommentar farbig, ohne Kommentar weiss
    assert without.samples[0:3] == b"\xff\xff\xff"
    assert with_annot.samples[0:3] != b"\xff\xff\xff"


def test_render_for_print_respects_page_rotation(fixtures):
    doc = pymupdf.open(fixtures / "fill_form.pdf")
    page = doc[1]
    assert page.rotation == 90
    img = render_for_print(doc, 1, 72)  # gedruckt wird, wie die Seite angezeigt wird
    assert (img.width > img.height) == (page.rect.width > page.rect.height)
    turned = render_for_print(doc, 1, 72, rotate=True)
    assert (turned.width, turned.height) == (img.height, img.width)
