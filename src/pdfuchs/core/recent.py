"""Liste der zuletzt geöffneten Dateien (reine Logik; gespeichert wird in der UI)."""

from __future__ import annotations

import os
from pathlib import Path

MAX_RECENT = 12


def _key(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def add_recent(entries: list[str], path: str | Path, limit: int = MAX_RECENT) -> list[str]:
    p = str(Path(path).resolve())
    k = _key(p)
    rest = [e for e in entries if _key(e) != k]
    return [p, *rest][:limit]


def remove_recent(entries: list[str], path: str | Path) -> list[str]:
    k = _key(str(path))
    return [e for e in entries if _key(e) != k]


def existing_only(entries: list[str]) -> list[str]:
    return [e for e in entries if Path(e).is_file()]
