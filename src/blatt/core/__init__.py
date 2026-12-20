"""PDF-Logik von Blatt. Dieses Paket importiert bewusst kein Qt."""

from blatt.core.document import DocumentInfo, document_info, open_document
from blatt.core.errors import (
    BlattError,
    DamagedPdfError,
    FileMissingError,
    NotAPdfError,
    PasswordRequiredError,
    WrongPasswordError,
)

__all__ = [
    "BlattError",
    "DamagedPdfError",
    "DocumentInfo",
    "FileMissingError",
    "NotAPdfError",
    "PasswordRequiredError",
    "WrongPasswordError",
    "document_info",
    "open_document",
]
