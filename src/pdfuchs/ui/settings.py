"""Einstellungen als INI-Datei unter %APPDATA%\\PDFuchs (keine Registry, sauber deinstallierbar)."""

from __future__ import annotations

import getpass
import json
import os
import shutil
from pathlib import Path

from PySide6.QtCore import QSettings

from pdfuchs.core.recent import add_recent, remove_recent

#: Unter diesem Namen hiess PDFuchs bis Version 1.2.
LEGACY_NAME = "Blatt"
MIGRATED_MARKER = "von-blatt-uebernommen"


def config_dir() -> Path:
    override = os.environ.get("PDFUCHS_CONFIG_DIR")
    base = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "PDFuchs"
    if not base.exists():
        migrate_legacy_config(base.parent / LEGACY_NAME, base)
    base.mkdir(parents=True, exist_ok=True)
    return base


def migrate_legacy_config(old: Path, new: Path) -> bool:
    """Übernimmt Einstellungen und eigene Stempel aus dem alten Blatt-Ordner (einmalig).

    Der alte Ordner bleibt unangetastet; der Deinstaller von PDFuchs fragt nur nach dem neuen.
    """
    if new.exists() or not (old / "settings.ini").is_file():
        return False
    try:
        shutil.copytree(old, new, ignore=shutil.ignore_patterns("updates"))
        (new / MIGRATED_MARKER).write_text("1", encoding="utf-8")
    except OSError:
        shutil.rmtree(new, ignore_errors=True)
        return False
    return True


def take_migration_notice() -> bool:
    """True genau einmal nach der Übernahme aus Blatt (für den Hinweis beim Start)."""
    marker = config_dir() / MIGRATED_MARKER
    if not marker.exists():
        return False
    marker.unlink(missing_ok=True)
    return True


class Settings:
    def __init__(self) -> None:
        self._s = QSettings(str(config_dir() / "settings.ini"), QSettings.Format.IniFormat)

    def _set(self, key: str, value) -> None:
        self._s.setValue(key, value)
        self._s.sync()

    @property
    def theme(self) -> str:
        value = self._s.value("ui/theme", "dark")
        return value if value in ("dark", "light") else "dark"

    @theme.setter
    def theme(self, value: str) -> None:
        self._set("ui/theme", value)

    def window_geometry(self) -> bytes | None:
        value = self._s.value("ui/geometry")
        return bytes(value) if value else None

    def set_window_geometry(self, data: bytes) -> None:
        self._set("ui/geometry", data)

    # ---- Zuletzt geöffnet -------------------------------------------------------

    @property
    def recent_files(self) -> list[str]:
        value = self._s.value("files/recent", [])
        if isinstance(value, str):  # QSettings liefert bei einem Eintrag einen String
            value = [value]
        return [str(v) for v in value or [] if v]

    def add_recent(self, path: str | Path) -> None:
        self._set("files/recent", add_recent(self.recent_files, path))

    def remove_recent(self, path: str | Path) -> None:
        self._set("files/recent", remove_recent(self.recent_files, path))

    def clear_recent(self) -> None:
        self._set("files/recent", [])

    @property
    def last_dir(self) -> str:
        return str(self._s.value("files/last_dir", str(Path.home() / "Documents")))

    @last_dir.setter
    def last_dir(self, value: str) -> None:
        self._set("files/last_dir", value)

    # ---- Ansicht ----------------------------------------------------------------

    @property
    def two_page(self) -> bool:
        return str(self._s.value("view/two_page", "false")).lower() == "true"

    @two_page.setter
    def two_page(self, value: bool) -> None:
        self._set("view/two_page", "true" if value else "false")

    @property
    def show_sidebar(self) -> bool:
        return str(self._s.value("view/sidebar", "true")).lower() == "true"

    @show_sidebar.setter
    def show_sidebar(self, value: bool) -> None:
        self._set("view/sidebar", "true" if value else "false")

    @property
    def show_properties(self) -> bool:
        return str(self._s.value("view/properties", "true")).lower() == "true"

    @show_properties.setter
    def show_properties(self, value: bool) -> None:
        self._set("view/properties", "true" if value else "false")

    # ---- Updates ----------------------------------------------------------------

    @property
    def auto_update(self) -> bool:
        return str(self._s.value("update/auto", "true")).lower() == "true"

    @auto_update.setter
    def auto_update(self, value: bool) -> None:
        self._set("update/auto", "true" if value else "false")

    # ---- Drucken ----------------------------------------------------------------

    @property
    def print_scaling(self) -> str:
        value = str(self._s.value("print/scaling", "fit"))
        return value if value in ("fit", "shrink", "actual") else "fit"

    @print_scaling.setter
    def print_scaling(self, value: str) -> None:
        self._set("print/scaling", value)

    @property
    def print_annots(self) -> bool:
        return str(self._s.value("print/annots", "true")).lower() == "true"

    @print_annots.setter
    def print_annots(self, value: bool) -> None:
        self._set("print/annots", "true" if value else "false")

    @property
    def print_auto_rotate(self) -> bool:
        return str(self._s.value("print/auto_rotate", "true")).lower() == "true"

    @print_auto_rotate.setter
    def print_auto_rotate(self, value: bool) -> None:
        self._set("print/auto_rotate", "true" if value else "false")

    # ---- Werkzeuge / Autor ------------------------------------------------------

    @property
    def author(self) -> str:
        value = str(self._s.value("comments/author", "") or "")
        if value:
            return value
        try:
            return getpass.getuser()
        except OSError:
            return ""

    @author.setter
    def author(self, value: str) -> None:
        self._set("comments/author", value)

    # ---- Öffnen / OCR ------------------------------------------------------------

    ZOOM_CHOICES = ("width", "page", "100")

    @property
    def default_zoom(self) -> str:
        value = str(self._s.value("view/default_zoom", "width") or "width")
        return value if value in self.ZOOM_CHOICES else "width"

    @default_zoom.setter
    def default_zoom(self, value: str) -> None:
        self._set("view/default_zoom", value if value in self.ZOOM_CHOICES else "width")

    @property
    def ocr_language(self) -> str:
        return str(self._s.value("ocr/language", "deu+eng") or "deu+eng")

    @ocr_language.setter
    def ocr_language(self, value: str) -> None:
        self._set("ocr/language", value)

    @property
    def last_pfx(self) -> str:
        return str(self._s.value("security/last_pfx", "") or "")

    @last_pfx.setter
    def last_pfx(self, value: str) -> None:
        self._set("security/last_pfx", value)

    def get_json(self, key: str) -> dict:
        try:
            return json.loads(str(self._s.value(key, "{}") or "{}"))
        except ValueError:
            return {}

    def set_json(self, key: str, data: dict) -> None:
        self._set(key, json.dumps(data, ensure_ascii=False))
