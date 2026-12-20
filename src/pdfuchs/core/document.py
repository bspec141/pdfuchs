"""Öffnen von PDF-Dateien mit sauberer Fehlerbehandlung."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import (
    DamagedPdfError,
    FileMissingError,
    FuchsError,
    NotAPdfError,
    PasswordRequiredError,
    WrongPasswordError,
)

_PDF_MAGIC = b"%PDF-"
# Die PDF-Norm erlaubt Müll vor dem Header; Acrobat sucht in den ersten 1024 Bytes.
_HEADER_SEARCH = 1024

# MuPDF schreibt Reparaturhinweise sonst auf stderr.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


@dataclass(frozen=True)
class DocumentInfo:
    page_count: int
    title: str
    author: str
    creator: str
    producer: str
    pdf_version: str
    encrypted: bool
    repaired: bool


def read_pdf_bytes(path: str | Path) -> bytes:
    """Liest eine Datei vollständig ein (danach ist sie nicht mehr gesperrt)."""
    path = Path(path)
    if not path.is_file():
        raise FileMissingError(f"Die Datei „{path.name}“ wurde nicht gefunden.", path=path)
    try:
        return path.read_bytes()
    except PermissionError as exc:
        raise FuchsError(
            f"Keine Berechtigung, „{path.name}“ zu lesen.", detail=str(exc), path=path
        ) from exc
    except OSError as exc:
        raise FuchsError(
            f"„{path.name}“ konnte nicht gelesen werden.", detail=str(exc), path=path
        ) from exc


def open_document(
    source: str | Path | bytes,
    password: str | None = None,
    *,
    name: str | None = None,
) -> pymupdf.Document:
    """Öffnet ein PDF aus einem Pfad oder aus Bytes.

    Wirft ausschliesslich :class:`FuchsError`-Unterklassen, nie rohe PyMuPDF-Ausnahmen.
    """
    path: Path | None = None
    if isinstance(source, bytes):
        data = source
        name = name or "Dokument"
    else:
        path = Path(source)
        name = name or path.name
        data = read_pdf_bytes(path)

    if not data:
        raise NotAPdfError(f"„{name}“ ist leer (0 Bytes).", path=path)
    if _PDF_MAGIC not in data[:_HEADER_SEARCH]:
        raise NotAPdfError(f"„{name}“ ist keine PDF-Datei.", path=path)

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF wirft je nach Schaden unterschiedliche Typen
        raise DamagedPdfError(
            f"„{name}“ ist beschädigt und kann nicht geöffnet werden.", detail=str(exc), path=path
        ) from exc

    if doc.needs_pass:
        if password is None:
            doc.close()
            raise PasswordRequiredError(f"„{name}“ ist passwortgeschützt.", path=path)
        if not doc.authenticate(password):
            doc.close()
            raise WrongPasswordError(f"Das Passwort für „{name}“ ist falsch.", path=path)

    try:
        page_count = doc.page_count
        if page_count:
            doc.load_page(0)
    except Exception as exc:
        doc.close()
        raise DamagedPdfError(
            f"„{name}“ ist beschädigt und kann nicht geöffnet werden.", detail=str(exc), path=path
        ) from exc
    if page_count == 0:
        doc.close()
        raise DamagedPdfError(f"„{name}“ enthält keine lesbaren Seiten.", path=path)
    return doc


def document_info(doc: pymupdf.Document) -> DocumentInfo:
    meta = doc.metadata or {}
    fmt = meta.get("format") or ""
    return DocumentInfo(
        page_count=doc.page_count,
        title=meta.get("title") or "",
        author=meta.get("author") or "",
        creator=meta.get("creator") or "",
        producer=meta.get("producer") or "",
        pdf_version=fmt.replace("PDF ", "") if fmt.startswith("PDF") else fmt,
        encrypted=bool(doc.is_encrypted or meta.get("encryption")),
        repaired=bool(doc.is_repaired),
    )
