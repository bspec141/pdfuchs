from __future__ import annotations

import pytest

from pdfuchs.core.document import open_document
from pdfuchs.core.errors import PageRangeError, PasswordRequiredError, SaveError
from pdfuchs.core.pages import (
    MM,
    crop_pages,
    delete_pages,
    extract_pages,
    format_page_ranges,
    insert_blank_page,
    insert_pdf_pages,
    merge_pdfs,
    move_pages,
    parse_page_ranges,
    plan_split_every,
    plan_split_ranges,
    reset_crop,
    rotate_pages,
    split_pdf,
)


def first_line(doc, i):
    return doc[i].get_text().splitlines()[0]


def labels(doc):
    return [first_line(doc, i) for i in range(doc.page_count)]


@pytest.fixture
def doc(fixtures):
    d = open_document(fixtures / "text.pdf")
    yield d
    d.close()


# ---- Bereiche ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1", [0]),
        ("1-3", [0, 1, 2]),
        ("3, 1", [2, 0]),
        ("2-", [1, 2, 3, 4]),
        ("-2", [0, 1]),
        ("1-2, 2-3", [0, 1, 2]),
        (" 1 - 2 ; 5 ", [0, 1, 4]),
    ],
)
def test_parse_page_ranges(text, expected):
    assert parse_page_ranges(text, 5) == expected


@pytest.mark.parametrize("text", ["", "0", "6", "3-2", "a", "1-2-3", "-", ","])
def test_parse_page_ranges_invalid(text):
    with pytest.raises(PageRangeError):
        parse_page_ranges(text, 5)


def test_format_page_ranges():
    assert format_page_ranges([0, 1, 2, 4, 6, 7]) == "1-3, 5, 7-8"
    assert format_page_ranges([]) == ""


# ---- Operationen ------------------------------------------------------------------


def test_delete_pages(doc):
    delete_pages(doc, [0, 2])
    assert labels(doc) == ["Seite 2"]


def test_delete_all_pages_refused(doc):
    with pytest.raises(PageRangeError):
        delete_pages(doc, [0, 1, 2])
    assert doc.page_count == 3


def test_rotate_pages(doc):
    rotate_pages(doc, [1], 90)
    rotate_pages(doc, [1], 90)
    rotate_pages(doc, [0], -90)
    assert [doc[i].rotation for i in range(3)] == [270, 180, 0]


@pytest.mark.parametrize(
    ("indices", "target", "order", "new_pos"),
    [
        ([2], 0, ["Seite 3", "Seite 1", "Seite 2"], [0]),
        ([0], 3, ["Seite 2", "Seite 3", "Seite 1"], [2]),
        ([0], 2, ["Seite 2", "Seite 1", "Seite 3"], [1]),
        ([0, 2], 1, ["Seite 1", "Seite 3", "Seite 2"], [0, 1]),
        ([1], 1, ["Seite 1", "Seite 2", "Seite 3"], [1]),
    ],
)
def test_move_pages(doc, indices, target, order, new_pos):
    assert move_pages(doc, indices, target) == new_pos
    assert labels(doc) == order


def test_insert_blank_page(doc):
    insert_blank_page(doc, 1)
    assert doc.page_count == 4
    assert doc[1].get_text().strip() == ""
    assert doc[1].rect == doc[0].rect


def test_insert_pdf_pages(doc, fixtures):
    n = insert_pdf_pages(doc, fixtures / "other.pdf", 1)
    assert n == 2
    assert labels(doc) == ["Seite 1", "Anhang 1", "Anhang 2", "Seite 2", "Seite 3"]


def test_insert_encrypted_requires_password(doc, fixtures):
    with pytest.raises(PasswordRequiredError):
        insert_pdf_pages(doc, fixtures / "encrypted.pdf", 0)
    insert_pdf_pages(doc, fixtures / "encrypted.pdf", 0, password="geheim")
    assert first_line(doc, 0) == "Geheimer Inhalt"


def test_extract_pages(doc, tmp_path):
    out = extract_pages(doc, [2, 0], tmp_path / "auszug.pdf")
    result = open_document(out)
    assert labels(result) == ["Seite 3", "Seite 1"]
    result.close()
    assert doc.page_count == 3


def test_crop_pages(doc):
    w, h = doc[0].rect.width, doc[0].rect.height
    crop_pages(doc, [0], 10 * MM, 20 * MM, 0, 0)
    r = doc[0].rect
    assert r.width == pytest.approx(w - 10 * MM, abs=0.5)
    assert r.height == pytest.approx(h - 20 * MM, abs=0.5)
    reset_crop(doc, [0])
    assert doc[0].rect.width == pytest.approx(w)


def test_crop_rotated_page_uses_visual_margins(doc):
    rotate_pages(doc, [0], 90)
    vis_w, vis_h = doc[0].rect.width, doc[0].rect.height  # quer
    crop_pages(doc, [0], 0, 100, 0, 0)  # oben 100 pt, wie angezeigt
    r = doc[0].rect
    assert r.width == pytest.approx(vis_w, abs=0.5)
    assert r.height == pytest.approx(vis_h - 100, abs=0.5)


def test_crop_too_large(doc):
    with pytest.raises(PageRangeError):
        crop_pages(doc, [0], 400, 0, 400, 0)


def test_crop_removes_visible_text(doc):
    # Die Überschrift steht bei y≈90; 150 pt oben abschneiden blendet sie aus
    crop_pages(doc, [0], 0, 150, 0, 0)
    assert "Seite 1" not in doc[0].get_text(clip=doc[0].rect)


def test_merge_pdfs(fixtures, tmp_path):
    out = merge_pdfs([fixtures / "text.pdf", fixtures / "other.pdf"], tmp_path / "m.pdf")
    merged = open_document(out)
    assert labels(merged) == ["Seite 1", "Seite 2", "Seite 3", "Anhang 1", "Anhang 2"]
    merged.close()


def test_merge_with_password(fixtures, tmp_path):
    enc = (fixtures / "encrypted.pdf").resolve()
    with pytest.raises(PasswordRequiredError) as exc:
        merge_pdfs([fixtures / "text.pdf", enc], tmp_path / "m.pdf")
    assert exc.value.path == enc
    out = merge_pdfs([fixtures / "text.pdf", enc], tmp_path / "m.pdf", {enc: "geheim"})
    merged = open_document(out)
    assert merged.page_count == 4
    merged.close()


def test_split_every(doc, tmp_path):
    parts = split_pdf(doc, plan_split_every(doc.page_count, 2), tmp_path, "test")
    assert [p.path.name for p in parts] == ["test_Teil1.pdf", "test_Teil2.pdf"]
    a = open_document(parts[0].path)
    b = open_document(parts[1].path)
    assert labels(a) == ["Seite 1", "Seite 2"]
    assert labels(b) == ["Seite 3"]
    a.close()
    b.close()


def test_split_ranges(doc, tmp_path):
    plan = plan_split_ranges("1; 2-3", doc.page_count)
    assert plan == [[0], [1, 2]]
    parts = split_pdf(doc, plan, tmp_path, "x")
    assert len(parts) == 2


def test_split_missing_folder(doc, tmp_path):
    with pytest.raises(SaveError):
        split_pdf(doc, [[0]], tmp_path / "gibtsnicht", "x")
