"""Fehlerklassen mit verständlichen deutschen Meldungen für die Oberfläche."""

from __future__ import annotations


class BlattError(Exception):
    """Basisklasse: ``user_message`` ist für Menschen gedacht und kann direkt angezeigt werden."""

    def __init__(self, user_message: str, *, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


class FileMissingError(BlattError):
    pass


class NotAPdfError(BlattError):
    pass


class DamagedPdfError(BlattError):
    pass


class PasswordRequiredError(BlattError):
    pass


class WrongPasswordError(BlattError):
    pass
