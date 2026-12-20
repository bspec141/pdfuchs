"""Fehlerklassen mit verständlichen deutschen Meldungen für die Oberfläche."""

from __future__ import annotations

from pathlib import Path


class FuchsError(Exception):
    """Basisklasse: ``user_message`` ist für Menschen gedacht und kann direkt angezeigt werden."""

    def __init__(self, user_message: str, *, detail: str = "", path: Path | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail
        self.path = path


class FileMissingError(FuchsError):
    pass


class NotAPdfError(FuchsError):
    pass


class DamagedPdfError(FuchsError):
    pass


class PasswordRequiredError(FuchsError):
    pass


class WrongPasswordError(FuchsError):
    pass


class PageRangeError(FuchsError):
    pass


class SaveError(FuchsError):
    pass
