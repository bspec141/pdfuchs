"""Update-Suche über GitHub Releases. Es werden keine Daten über Benutzer gesendet: nur ein
anonymer GET auf die öffentliche Release-Liste und der Download des Installers."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pdfuchs.core.errors import FuchsError

REPO = "bspec141/pdfuchs"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
USER_AGENT = "PDFuchs-Updater"
TIMEOUT = 15


class UpdateError(FuchsError):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    installer_url: str
    installer_name: str
    size: int
    sha256_url: str | None
    notes: str
    page_url: str


def parse_version(text: str) -> tuple[int, ...]:
    m = re.match(r"v?(\d+(?:\.\d+)*)", text.strip())
    if not m:
        raise ValueError(f"Keine Versionsnummer: {text!r}")
    return tuple(int(p) for p in m.group(1).split("."))


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _get(url: str, accept: str = "application/vnd.github+json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read()
    except OSError as exc:
        raise UpdateError(
            "Die Update-Suche ist fehlgeschlagen (keine Verbindung?).", detail=str(exc)
        ) from exc


def parse_release(data: dict) -> UpdateInfo | None:
    """Liest die GitHub-API-Antwort; None, wenn kein Installer angehängt ist."""
    if data.get("draft") or data.get("prerelease"):
        return None
    assets = data.get("assets") or []
    installer = next(
        (a for a in assets if re.fullmatch(r"PDFuchs-Setup-[\d.]+\.exe", a.get("name", ""))), None
    )
    if installer is None:
        return None
    sha = next((a for a in assets if a.get("name") == installer["name"] + ".sha256"), None)
    return UpdateInfo(
        version=str(data.get("tag_name", "")).lstrip("v"),
        installer_url=installer["browser_download_url"],
        installer_name=installer["name"],
        size=int(installer.get("size") or 0),
        sha256_url=sha["browser_download_url"] if sha else None,
        notes=str(data.get("body") or ""),
        page_url=str(data.get("html_url") or ""),
    )


def check_for_update(current: str, api_url: str = API_URL) -> UpdateInfo | None:
    """Gibt Infos zur neueren Version zurück oder None, wenn PDFuchs aktuell ist."""
    try:
        data = json.loads(_get(api_url).decode("utf-8"))
    except ValueError as exc:
        raise UpdateError("Die Antwort des Update-Servers war ungültig.", detail=str(exc)) from exc
    info = parse_release(data)
    if info and is_newer(info.version, current):
        return info
    return None


def download_update(
    info: UpdateInfo,
    target_dir: Path,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Lädt den Installer herunter und prüft die SHA-256-Prüfsumme (falls veröffentlicht)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / info.installer_name
    part = target.with_suffix(".part")
    expected = None
    if info.sha256_url:
        expected = _get(info.sha256_url, "text/plain").decode("ascii", "replace").split()[0].lower()
    if target.exists() and expected and _sha256(target) == expected:
        return target  # schon vollständig geladen
    req = urllib.request.Request(info.installer_url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp, part.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or info.size or 0)
            done = 0
            while chunk := resp.read(256 * 1024):
                if cancelled and cancelled():
                    raise UpdateError("Download abgebrochen.")
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise UpdateError("Der Download des Updates ist fehlgeschlagen.", detail=str(exc)) from exc
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    if expected and digest.hexdigest() != expected:
        part.unlink(missing_ok=True)
        raise UpdateError("Das heruntergeladene Update ist beschädigt (Prüfsumme stimmt nicht).")
    part.replace(target)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def cleanup_old_installers(target_dir: Path, keep: str | None = None) -> None:
    if not target_dir.is_dir():
        return
    for f in target_dir.glob("PDFuchs-Setup-*"):
        if keep is None or f.name != keep:
            f.unlink(missing_ok=True)
