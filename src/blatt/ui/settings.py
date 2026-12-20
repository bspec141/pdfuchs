"""Einstellungen als INI-Datei unter %APPDATA%\\Blatt (keine Registry, sauber deinstallierbar)."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings


def config_dir() -> Path:
    override = os.environ.get("BLATT_CONFIG_DIR")
    base = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "Blatt"
    base.mkdir(parents=True, exist_ok=True)
    return base


class Settings:
    def __init__(self) -> None:
        self._s = QSettings(str(config_dir() / "settings.ini"), QSettings.Format.IniFormat)

    @property
    def theme(self) -> str:
        value = self._s.value("ui/theme", "dark")
        return value if value in ("dark", "light") else "dark"

    @theme.setter
    def theme(self, value: str) -> None:
        self._s.setValue("ui/theme", value)
        self._s.sync()

    def window_geometry(self) -> bytes | None:
        value = self._s.value("ui/geometry")
        return bytes(value) if value else None

    def set_window_geometry(self, data: bytes) -> None:
        self._s.setValue("ui/geometry", data)
        self._s.sync()
