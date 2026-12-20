from __future__ import annotations

import shutil
import time

import pytest

from pdfuchs.core.document import open_document
from pdfuchs.core.errors import PasswordRequiredError, SaveError
from pdfuchs.core.pages import delete_pages, rotate_pages
from pdfuchs.core.session import DocumentSession


@pytest.fixture
def work_copy(fixtures, tmp_path):
    p = tmp_path / "arbeit.pdf"
    shutil.copy(fixtures / "text.pdf", p)
    return p


def test_open_and_display_name(work_copy):
    s = DocumentSession.open(work_copy)
    assert s.page_count == 3
    assert s.display_name == "arbeit.pdf"
    assert not s.dirty
    s.close()


def test_file_not_locked_after_open(work_copy):
    s = DocumentSession.open(work_copy)
    # Unter Windows wäre die Datei gesperrt, wenn PyMuPDF sie offen hielte.
    work_copy.rename(work_copy.with_name("umbenannt.pdf"))
    s.close()


def test_modify_undo_redo(work_copy):
    s = DocumentSession.open(work_copy)
    rev0 = s.revision
    s.modify("Seite löschen", lambda d: delete_pages(d, [0]))
    assert s.page_count == 2 and s.dirty and s.revision > rev0
    assert s.can_undo and s.undo_label == "Seite löschen"
    assert s.undo() == "Seite löschen"
    assert s.page_count == 3
    assert s.can_redo and not s.can_undo
    assert s.redo() == "Seite löschen"
    assert s.page_count == 2
    s.close()


def test_failed_modify_restores(work_copy):
    s = DocumentSession.open(work_copy)

    def broken(d):
        delete_pages(d, [0])
        raise RuntimeError("Absicht")

    with pytest.raises(RuntimeError):
        s.modify("kaputt", broken)
    assert s.page_count == 3
    assert not s.can_undo
    s.close()


def test_new_change_clears_redo(work_copy):
    s = DocumentSession.open(work_copy)
    s.modify("a", lambda d: rotate_pages(d, [0], 90))
    s.undo()
    s.modify("b", lambda d: rotate_pages(d, [1], 90))
    assert not s.can_redo
    s.close()


def test_save_in_place(work_copy):
    s = DocumentSession.open(work_copy)
    s.modify("löschen", lambda d: delete_pages(d, [1]))
    s.save()
    assert not s.dirty
    reopened = open_document(work_copy)
    assert reopened.page_count == 2
    reopened.close()
    # Keine Temp-Dateien zurückgelassen
    assert [p.name for p in work_copy.parent.iterdir()] == ["arbeit.pdf"]
    s.close()


def test_save_as(work_copy, tmp_path):
    s = DocumentSession.open(work_copy)
    target = tmp_path / "neu.pdf"
    s.save(target)
    assert s.path == target.resolve()
    assert target.exists()
    s.close()


def test_save_without_path_raises(fixtures):
    s = DocumentSession.from_bytes((fixtures / "text.pdf").read_bytes())
    with pytest.raises(SaveError):
        s.save()
    s.close()


def test_save_to_missing_folder(work_copy, tmp_path):
    s = DocumentSession.open(work_copy)
    with pytest.raises(SaveError):
        s.save(tmp_path / "gibtsnicht" / "x.pdf")
    s.close()


def test_encrypted_stays_encrypted_after_edit_undo_and_save(fixtures, tmp_path):
    p = tmp_path / "enc.pdf"
    shutil.copy(fixtures / "encrypted.pdf", p)
    s = DocumentSession.open(p, password="geheim")
    s.modify("drehen", lambda d: rotate_pages(d, [0], 90))
    s.undo()
    s.redo()
    s.save()
    with pytest.raises(PasswordRequiredError):
        open_document(p)
    d = open_document(p, password="geheim")
    assert d[0].rotation == 90
    d.close()
    s.close()


def test_large_document_opens_quickly(fixtures):
    t0 = time.perf_counter()
    s = DocumentSession.open(fixtures / "large.pdf")
    assert s.page_count == 600
    assert time.perf_counter() - t0 < 3.0
    s.close()


def test_save_subsets_added_fonts(fixtures, tmp_path):
    from pdfuchs.core import text_edit as te

    session = DocumentSession.open(fixtures / "text.pdf")
    session.modify(
        "Text", lambda d: te.add_text(d[0], (72, 300), "Neuer Text", te.new_text_font("arial"), 12)
    )
    session.fonts_added = True
    out = session.save(tmp_path / "out.pdf")
    assert out.stat().st_size < 120_000  # ohne Teilmenge wäre Arial allein ~600 KB
    import pymupdf

    with pymupdf.open(out) as d:
        assert "Neuer Text" in d[0].get_text()
    session.close()
