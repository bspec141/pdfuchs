"""PDFuchs als Standard-App für PDFs: Windows erlaubt das nur über die Einstellungen-App."""

from __future__ import annotations

import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

REG_NAME = "PDFuchs"


def registration_scope() -> str | None:
    """'machine' oder 'user', je nachdem wo der Installer PDFuchs registriert hat; sonst None."""
    if sys.platform != "win32":
        return None
    import winreg

    for root, scope in ((winreg.HKEY_CURRENT_USER, "user"), (winreg.HKEY_LOCAL_MACHINE, "machine")):
        try:
            with winreg.OpenKey(root, r"Software\RegisteredApplications") as key:
                winreg.QueryValueEx(key, REG_NAME)
                return scope
        except OSError:
            continue
    return None


def settings_url(scope: str | None) -> str:
    if scope == "machine":
        return f"ms-settings:defaultapps?registeredAppMachine={REG_NAME}"
    if scope == "user":
        return f"ms-settings:defaultapps?registeredAppUser={REG_NAME}"
    return "ms-settings:defaultapps"


def open_default_app_settings() -> str | None:
    scope = registration_scope()
    QDesktopServices.openUrl(QUrl(settings_url(scope)))
    return scope
