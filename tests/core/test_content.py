from __future__ import annotations

import datetime as dt

import pymupdf
import pytest

from pdfuchs.core import content
from pdfuchs.core.errors import FuchsError


def _png(w=40, h=20, color=(200, 30, 30)) -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h), False)
    pix.set_rect(pix.irect, color)
    return pix.tobytes("png")


def _upright(page, info) -> bool:
    m = pymupdf.Matrix(info["transform"]) * page.rotation_matrix
    return abs(m.b) < 1e-3 and abs(m.c) < 1e-3 and m.a > 0 and m.d > 0


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_insert_image_keeps_proportion_and_is_upright(rotation):
    d = pymupdf.open()
    p = d.new_page()
    p.set_rotation(rotation)
    content.insert_image(p, (100, 100, 300, 300), _png(40, 20))
    (info,) = p.get_image_info(xrefs=True)
    vis = pymupdf.Rect(info["bbox"]) * p.rotation_matrix
    assert vis.width == pytest.approx(200, abs=0.5)
    assert vis.height == pytest.approx(100, abs=0.5)
    assert vis.y0 == pytest.approx(150, abs=0.5)  # im Rahmen zentriert
    assert _upright(p, info)


def test_image_at_replace_delete(fixtures):
    d = pymupdf.open(fixtures / "edit.pdf")
    p = d[0]
    img = content.image_at(p, (340, 420))
    assert img is not None and img.width == 40
    content.replace_image(p, img.xref, _png(80, 80, (0, 200, 0)))
    p = d.reload_page(p)  # wie in der App: nach jeder Änderung frisch geladene Seite
    (info,) = [i for i in p.get_image_info(xrefs=True) if i["xref"]]
    assert info["width"] == 80
    pix = p.get_pixmap(clip=(330, 410, 350, 430))
    assert pix.pixel(5, 5)[1] > 150  # jetzt grün
    content.delete_image(p, info["xref"])
    p = d.reload_page(p)
    pix = p.get_pixmap(clip=(330, 410, 350, 430))
    assert pix.pixel(5, 5) == (255, 255, 255)
    assert content.image_at(p, (500, 700)) is None


def test_load_pixmap_rejects_garbage():
    with pytest.raises(FuchsError):
        content.load_pixmap(b"kein bild")


def test_links_uri_and_page():
    d = pymupdf.open()
    d.new_page()
    d.new_page()
    p = d[0]
    content.add_link(p, (72, 72, 200, 90), uri="pdfuchs.example")
    content.add_link(p, (72, 100, 200, 118), target_page=1)
    content.add_link(p, (72, 130, 200, 148), uri="info@example.com")
    p = d.reload_page(p)
    links = content.page_links(p)
    assert [ln.kind for ln in links] == ["uri", "page", "uri"]
    assert links[0].uri == "https://pdfuchs.example"
    assert links[1].target == 1 and links[1].description == "Seite 2"
    assert links[2].uri == "mailto:info@example.com"
    hit = content.link_at(p, (100, 80))
    assert hit is not None and hit.index == 0
    content.delete_link(p, 0)
    p = d.reload_page(p)
    assert [ln.kind for ln in content.page_links(p)] == ["page", "uri"]
    with pytest.raises(FuchsError):
        content.add_link(p, (72, 72, 200, 90), target_page=5)
    with pytest.raises(FuchsError):
        content.add_link(p, (72, 72, 200, 90), uri="  ")


def test_link_on_rotated_page_uses_visual_rect():
    d = pymupdf.open()
    p = d.new_page()
    p.set_rotation(90)
    content.add_link(p, (50, 60, 150, 80), uri="https://x.example")
    p = d.reload_page(p)
    (ln,) = content.page_links(p)
    vis = pymupdf.Rect(ln.rect) * p.rotation_matrix
    assert [round(v) for v in vis] == [50, 60, 150, 80]
    assert content.link_at(p, tuple(pymupdf.Point(100, 70) * p.derotation_matrix)) is not None


def test_header_footer_page_numbers_and_bates():
    d = pymupdf.open()
    for _ in range(4):
        d.new_page()
    d[2].set_rotation(90)
    spec = content.HeaderFooter(
        texts={
            "bottom_center": "Seite {seite} von {seiten}",
            "top_right": "{bates}",
            "top_left": "{datei} – {datum}",
        },
        bates_prefix="ABC-",
        bates_start=7,
        bates_digits=4,
        first_number=1,
        date=dt.date(2026, 12, 20),
    )
    n = content.apply_header_footer(d, spec, [1, 2, 3], filename="vertrag.pdf")
    assert n == 3
    assert d[0].get_text().strip() == ""
    t1 = d[1].get_text()
    assert "Seite 1 von 4" in t1 and "ABC-0007" in t1 and "vertrag.pdf – 20.12.2026" in t1
    assert "Seite 3 von 4" in d[3].get_text() and "ABC-0009" in d[3].get_text()
    # Fusszeile sichtbar unten mittig, auch auf der gedrehten Seite
    for pno in (1, 2):
        page = d[pno]
        (hit,) = page.search_for(f"Seite {pno} von 4")
        vis = hit * page.rotation_matrix
        assert vis.y1 > page.rect.height - 40
        assert abs((vis.x0 + vis.x1) / 2 - page.rect.width / 2) < 2


def test_header_footer_empty_raises():
    d = pymupdf.open()
    d.new_page()
    with pytest.raises(FuchsError):
        content.apply_header_footer(d, content.HeaderFooter(texts={"top_left": " "}), [0])


@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("angle", [0, 45])
def test_text_watermark_is_centered(rotation, angle):
    d = pymupdf.open()
    p = d.new_page()
    p.set_rotation(rotation)
    content.apply_watermark(d, content.Watermark(text="VERTRAULICH", angle=angle), [0])
    blocks = p.get_text("dict", clip=pymupdf.INFINITE_RECT())["blocks"]
    assert blocks and "VERTRAULICH" in p.get_text(clip=pymupdf.INFINITE_RECT())
    bbox = pymupdf.Rect(blocks[0]["bbox"]) * p.rotation_matrix
    cx, cy = (bbox.x0 + bbox.x1) / 2, (bbox.y0 + bbox.y1) / 2
    assert cx == pytest.approx(p.rect.width / 2, abs=6)
    assert cy == pytest.approx(p.rect.height / 2, abs=6)


def test_watermark_behind_and_transparent():
    d = pymupdf.open()
    p = d.new_page()
    p.draw_rect(p.rect, fill=(1, 1, 1), color=None)
    content.apply_watermark(
        d, content.Watermark(text="X", angle=0, behind=True, fontsize=300, color=(1, 0, 0)), [0]
    )
    # hinter einer weissen Fläche unsichtbar
    pix = p.get_pixmap(dpi=20)
    assert set(pix.samples) == {255}


def test_image_watermark(tmp_path):
    img = tmp_path / "logo.png"
    img.write_bytes(_png(100, 50, (0, 0, 255)))
    d = pymupdf.open()
    d.new_page()
    content.apply_watermark(d, content.Watermark(image=str(img), opacity=0.3), [0])
    (info,) = d[0].get_image_info(xrefs=True)
    assert info["has-mask"] or info["bpc"]  # Bild mit Transparenz eingefügt
    pix = d[0].get_pixmap(clip=(290, 410, 300, 420))
    r, _g, b = pix.pixel(2, 2)
    assert b >= 250 and r > 150  # blasses Blau


def test_watermark_requires_content():
    d = pymupdf.open()
    d.new_page()
    with pytest.raises(FuchsError):
        content.apply_watermark(d, content.Watermark(text="  "), [0])
