from __future__ import annotations

import pytest

from pdfuchs.core import (
    DamagedPdfError,
    FileMissingError,
    FuchsError,
    NotAPdfError,
    PasswordRequiredError,
    WrongPasswordError,
    document_info,
    open_document,
)


def test_open_valid_pdf(fixtures):
    doc = open_document(fixtures / "text.pdf")
    info = document_info(doc)
    assert info.page_count == 3
    assert info.title == "Testdokument"
    assert info.author == "PDFuchs Tests"
    assert not info.encrypted
    assert "Seite 2" in doc[1].get_text()
    doc.close()


def test_open_from_bytes(fixtures):
    doc = open_document((fixtures / "text.pdf").read_bytes())
    assert doc.page_count == 3
    doc.close()


def test_missing_file(tmp_path):
    with pytest.raises(FileMissingError) as exc:
        open_document(tmp_path / "gibtsnicht.pdf")
    assert "nicht gefunden" in exc.value.user_message


def test_not_a_pdf(fixtures):
    with pytest.raises(NotAPdfError) as exc:
        open_document(fixtures / "not_a_pdf.pdf")
    assert "keine PDF-Datei" in exc.value.user_message


def test_empty_file(fixtures):
    with pytest.raises(NotAPdfError) as exc:
        open_document(fixtures / "empty.pdf")
    assert "leer" in exc.value.user_message


def test_empty_bytes():
    with pytest.raises(NotAPdfError):
        open_document(b"")


def test_broken_pdf_raises_damaged(fixtures):
    with pytest.raises(DamagedPdfError) as exc:
        open_document(fixtures / "broken.pdf")
    assert "beschädigt" in exc.value.user_message or "keine lesbaren" in exc.value.user_message


def test_truncated_pdf_is_repaired(fixtures):
    doc = open_document(fixtures / "truncated.pdf")
    assert doc.page_count >= 1
    assert document_info(doc).repaired
    doc.close()


def test_encrypted_requires_password(fixtures):
    with pytest.raises(PasswordRequiredError):
        open_document(fixtures / "encrypted.pdf")


def test_encrypted_wrong_password(fixtures):
    with pytest.raises(WrongPasswordError):
        open_document(fixtures / "encrypted.pdf", password="falsch")


def test_encrypted_correct_password(fixtures):
    doc = open_document(fixtures / "encrypted.pdf", password="geheim")
    assert "Geheimer Inhalt" in doc[0].get_text()
    assert document_info(doc).encrypted
    doc.close()


def test_all_errors_are_fuchs_errors():
    for cls in (
        DamagedPdfError,
        FileMissingError,
        NotAPdfError,
        PasswordRequiredError,
        WrongPasswordError,
    ):
        assert issubclass(cls, FuchsError)


def test_core_does_not_import_qt():
    import subprocess
    import sys

    code = (
        "import sys, pdfuchs.core; "
        "bad = [m for m in sys.modules if m.startswith(('PySide6', 'shiboken6'))]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
