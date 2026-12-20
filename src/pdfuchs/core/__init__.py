"""PDF-Logik von PDFuchs. Dieses Paket importiert bewusst kein Qt."""

from pdfuchs.core.document import DocumentInfo, document_info, open_document
from pdfuchs.core.errors import (
    DamagedPdfError,
    FileMissingError,
    FuchsError,
    NotAPdfError,
    PasswordRequiredError,
    WrongPasswordError,
)

__all__ = [
    "DamagedPdfError",
    "DocumentInfo",
    "FileMissingError",
    "FuchsError",
    "NotAPdfError",
    "PasswordRequiredError",
    "WrongPasswordError",
    "document_info",
    "open_document",
]
