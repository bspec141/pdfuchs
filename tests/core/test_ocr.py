from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core import ocr
from pdfuchs.core.errors import FuchsError

needs_tessdata = pytest.mark.skipif(
    not ocr.available_languages() or "deu" not in ocr.available_languages(),
    reason="Sprachdaten (deu/eng) fehlen",
)


@needs_tessdata
def test_ocr_makes_scan_searchable(fixtures):
    doc = pymupdf.open(fixtures / "scan.pdf")
    assert not any(ocr.page_has_text(p) for p in doc)
    words = ocr.ocr_document(doc)
    assert words >= 10
    text = doc[0].get_text()
    for w in ("Rechnung", "4711", "Zürich", "Franken"):
        assert w in text
    # Fundstelle liegt dort, wo das Wort im Bild steht
    hit = doc[0].search_for("Zürich")[0]
    assert 180 < hit.x0 < 200 and 140 < hit.y1 < 180
    # Text ist unsichtbar: Seite sieht unverändert aus
    before = pymupdf.open(fixtures / "scan.pdf")[0].get_pixmap(dpi=50).samples
    assert doc[0].get_pixmap(dpi=50).samples == before


@needs_tessdata
def test_ocr_on_rotated_page(fixtures):
    doc = pymupdf.open(fixtures / "scan.pdf")
    page = doc[1]
    assert page.rotation == 90
    assert ocr.ocr_page(page) >= 3
    assert "Vertrag" in page.get_text()
    hit = page.search_for("Vertrag")[0] * page.rotation_matrix  # sichtbare Lage
    assert 180 < hit.x0 < 200 and 90 < hit.y0 < 110
    blocks = [b for b in page.get_text("dict")["blocks"] if b.get("lines")]
    line = blocks[0]["lines"][0]
    assert line["dir"] != (1.0, 0.0)  # Text in Seitenkoordinaten gedreht ...
    m = pymupdf.Matrix(page.rotation_matrix)
    m.e = m.f = 0
    vis = pymupdf.Point(line["dir"]) * m
    assert vis.x == pytest.approx(1, abs=1e-3)  # ... sichtbar aber waagrecht


@needs_tessdata
def test_ocr_skips_pages_with_text(fixtures):
    doc = pymupdf.open(fixtures / "text.pdf")
    before = doc[0].get_text()
    progress = []
    assert ocr.ocr_document(doc, pages=[0], progress=lambda i, n: progress.append((i, n))) == 0
    assert doc[0].get_text() == before
    assert progress == [(1, 1)]


@needs_tessdata
def test_ocr_cancel(fixtures):
    doc = pymupdf.open(fixtures / "scan.pdf")
    assert ocr.ocr_document(doc, cancelled=lambda: True) == 0


def test_missing_tessdata(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, "tessdata_candidates", lambda: [tmp_path])
    with pytest.raises(FuchsError, match="Sprachdaten"):
        ocr.tessdata_dir("deu+eng")
    assert ocr.available_languages() == []


def test_text_layer_empty():
    doc = pymupdf.open()
    assert ocr.add_text_layer(doc.new_page(), []) == 0
