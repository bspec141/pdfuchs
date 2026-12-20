"""Öffnen von PDF-Dateien mit sauberer Fehlerbehandlung."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from blatt.core.errors import (
    BlattError,
    DamagedPdfError,
    FileMissingError,
    NotAPdfError,
    PasswordRequiredError,
    WrongPasswordError,
)

_PDF_MAGIC = b"%PDF-"
# Die PDF-Norm erlaubt Müll vor dem Header; Acrobat sucht in den ersten 1024 Bytes.
_HEADER_SEARCH = 1024


@dataclass(frozen=True)
class DocumentInfo:
    page_count: int
    title: str
    author: str
    encrypted: bool
    repaired: bool


def _read_head(path: Path) -> bytes:
    try:
        with path.open("rb") as fh:
            return fh.read(_HEADER_SEARCH)
    except PermissionError as exc:
        raise BlattError(f"Keine Berechtigung, „{path.name}“ zu lesen.", detail=str(exc)) from exc
    except OSError as exc:
        raise BlattError(f"„{path.name}“ konnte nicht gelesen werden.", detail=str(exc)) from exc


def open_document(source: str | Path | bytes, password: str | None = None) -> pymupdf.Document:
    """Öffnet ein PDF aus einem Pfad oder aus Bytes.

    Wirft ausschliesslich :class:`BlattError`-Unterklassen, nie rohe PyMuPDF-Ausnahmen.
    """
    if isinstance(source, bytes):
        name = "Dokument"
        head = source[:_HEADER_SEARCH]
        if not source:
            raise NotAPdfError("Die Datei ist leer.")
    else:
        path = Path(source)
        name = path.name
        if not path.is_file():
            raise FileMissingError(f"Die Datei „{name}“ wurde nicht gefunden.")
        head = _read_head(path)
        if not head:
            raise NotAPdfError(f"„{name}“ ist leer (0 Bytes).")

    if _PDF_MAGIC not in head:
        raise NotAPdfError(f"„{name}“ ist keine PDF-Datei.")

    try:
        if isinstance(source, bytes):
            doc = pymupdf.open(stream=source, filetype="pdf")
        else:
            doc = pymupdf.open(Path(source), filetype="pdf")
    except Exception as exc:  # PyMuPDF wirft je nach Schaden unterschiedliche Typen
        raise DamagedPdfError(
            f"„{name}“ ist beschädigt und kann nicht geöffnet werden.", detail=str(exc)
        ) from exc

    if doc.needs_pass:
        if password is None:
            doc.close()
            raise PasswordRequiredError(f"„{name}“ ist passwortgeschützt.")
        if not doc.authenticate(password):
            doc.close()
            raise WrongPasswordError(f"Das Passwort für „{name}“ ist falsch.")

    try:
        page_count = doc.page_count
    except Exception as exc:
        doc.close()
        raise DamagedPdfError(
            f"„{name}“ ist beschädigt und kann nicht geöffnet werden.", detail=str(exc)
        ) from exc
    if page_count == 0:
        doc.close()
        raise DamagedPdfError(f"„{name}“ enthält keine lesbaren Seiten.")
    return doc


def document_info(doc: pymupdf.Document) -> DocumentInfo:
    meta = doc.metadata or {}
    return DocumentInfo(
        page_count=doc.page_count,
        title=meta.get("title") or "",
        author=meta.get("author") or "",
        encrypted=bool(doc.is_encrypted or meta.get("encryption")),
        repaired=bool(doc.is_repaired),
    )
