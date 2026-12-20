"""Seitenoperationen: einfügen, löschen, verschieben, drehen, extrahieren, zuschneiden,
zusammenführen und teilen. Alle Seitenindizes sind 0-basiert."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from pdfuchs.core.document import open_document
from pdfuchs.core.errors import FuchsError, PageRangeError, SaveError

MM = 72 / 25.4  # Punkte pro Millimeter


# ---- Seitenbereiche ---------------------------------------------------------------


def parse_page_ranges(text: str, page_count: int) -> list[int]:
    """Wandelt „1-3, 5, 8-“ in 0-basierte Indizes (Reihenfolge bleibt, Doppelte entfallen)."""
    text = text.strip()
    if not text:
        raise PageRangeError("Bitte Seiten angeben, z. B. „1-3, 5“.")
    result: list[int] = []
    seen: set[int] = set()
    for raw in re.split(r"[,;]", text):
        part = raw.strip().replace(" ", "")
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not m:
            raise PageRangeError(f"„{raw.strip()}“ ist keine gültige Seitenangabe.")
        if m.group(3):
            start = end = int(m.group(3))
        else:
            if not m.group(1) and not m.group(2):
                raise PageRangeError(f"„{raw.strip()}“ ist keine gültige Seitenangabe.")
            start = int(m.group(1)) if m.group(1) else 1
            end = int(m.group(2)) if m.group(2) else page_count
        if start < 1 or end > page_count or start > end:
            raise PageRangeError(
                f"„{raw.strip()}“ liegt ausserhalb des Dokuments (Seiten 1–{page_count})."
            )
        for p in range(start - 1, end):
            if p not in seen:
                seen.add(p)
                result.append(p)
    if not result:
        raise PageRangeError("Bitte Seiten angeben, z. B. „1-3, 5“.")
    return result


def format_page_ranges(indices: Iterable[int]) -> str:
    """Gegenstück zu :func:`parse_page_ranges`: [0,1,2,4] → „1-3, 5“."""
    nums = sorted(set(indices))
    parts: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        a, b = nums[i] + 1, nums[j] + 1
        parts.append(str(a) if a == b else f"{a}-{b}")
        i = j + 1
    return ", ".join(parts)


def _check_indices(doc: pymupdf.Document, indices: Iterable[int]) -> list[int]:
    out = sorted(set(indices))
    if not out:
        raise PageRangeError("Keine Seiten ausgewählt.")
    for i in out:
        if not 0 <= i < doc.page_count:
            raise PageRangeError(f"Seite {i + 1} existiert nicht.")
    return out


# ---- Einzelne Operationen ---------------------------------------------------------


def delete_pages(doc: pymupdf.Document, indices: Iterable[int]) -> None:
    idx = _check_indices(doc, indices)
    if len(idx) >= doc.page_count:
        raise PageRangeError("Ein PDF muss mindestens eine Seite behalten.")
    doc.delete_pages(idx)


def rotate_pages(doc: pymupdf.Document, indices: Iterable[int], delta: int) -> None:
    if delta % 90:
        raise ValueError("Drehung nur in 90°-Schritten")
    for i in _check_indices(doc, indices):
        page = doc[i]
        page.set_rotation((page.rotation + delta) % 360)


def move_pages(doc: pymupdf.Document, indices: Sequence[int], target: int) -> list[int]:
    """Verschiebt die Seiten ``indices`` vor die Seite, die vorher an Position ``target`` stand
    (``target == page_count`` = ans Ende). Gibt die neuen Positionen der verschobenen Seiten
    zurück."""
    idx = _check_indices(doc, indices)
    n = doc.page_count
    if not 0 <= target <= n:
        raise PageRangeError("Ungültige Zielposition.")
    moving = set(idx)
    before = [p for p in range(target) if p not in moving]
    after = [p for p in range(target, n) if p not in moving]
    order = before + idx + after
    if order != list(range(n)):
        doc.select(order)
    return list(range(len(before), len(before) + len(idx)))


def insert_blank_page(
    doc: pymupdf.Document, at: int, width: float | None = None, height: float | None = None
) -> int:
    """Fügt eine leere Seite an Position ``at`` ein; Grösse wie die Nachbarseite."""
    at = max(0, min(at, doc.page_count))
    if width is None or height is None:
        ref = doc[min(at, doc.page_count - 1)].rect
        width, height = ref.width, ref.height
    doc.new_page(pno=at, width=width, height=height)
    return at


def insert_pdf_pages(
    doc: pymupdf.Document,
    source: str | Path | bytes,
    at: int,
    password: str | None = None,
    pages: Sequence[int] | None = None,
) -> int:
    """Fügt Seiten aus einem anderen PDF an Position ``at`` ein; gibt die Anzahl zurück."""
    src = open_document(source, password)
    try:
        at = max(0, min(at, doc.page_count))
        sel = list(pages) if pages is not None else list(range(src.page_count))
        for offset, p in enumerate(sel):
            doc.insert_pdf(src, from_page=p, to_page=p, start_at=at + offset)
        return len(sel)
    finally:
        src.close()


def extract_pages(doc: pymupdf.Document, indices: Sequence[int], out: str | Path) -> Path:
    """Schreibt die angegebenen Seiten (in dieser Reihenfolge) in eine neue Datei."""
    if not indices:
        raise PageRangeError("Keine Seiten ausgewählt.")
    for i in indices:
        if not 0 <= i < doc.page_count:
            raise PageRangeError(f"Seite {i + 1} existiert nicht.")
    new = pymupdf.open()
    try:
        for i in indices:
            new.insert_pdf(doc, from_page=i, to_page=i)
        return _save_new(new, Path(out))
    finally:
        new.close()


def crop_pages(
    doc: pymupdf.Document,
    indices: Iterable[int],
    left: float,
    top: float,
    right: float,
    bottom: float,
) -> None:
    """Schneidet Ränder (in Punkt, so wie die Seite angezeigt wird) ab."""
    for i in _check_indices(doc, indices):
        page = doc[i]
        vis = page.rect  # sichtbare Grösse inkl. Drehung
        if left + right >= vis.width - 1 or top + bottom >= vis.height - 1:
            raise PageRangeError(f"Die Ränder sind zu gross für Seite {i + 1}.")
        new_vis = pymupdf.Rect(left, top, vis.width - right, vis.height - bottom)
        unrot = (new_vis * page.derotation_matrix).normalize()
        cb = page.cropbox
        page.set_cropbox(
            pymupdf.Rect(unrot.x0 + cb.x0, unrot.y0 + cb.y0, unrot.x1 + cb.x0, unrot.y1 + cb.y0)
        )


def reset_crop(doc: pymupdf.Document, indices: Iterable[int]) -> None:
    for i in _check_indices(doc, indices):
        page = doc[i]
        page.set_cropbox(page.mediabox)


# ---- Zusammenführen und Teilen ----------------------------------------------------


def merge_pdfs(
    sources: Sequence[str | Path],
    out: str | Path,
    passwords: dict[Path, str] | None = None,
) -> Path:
    if len(sources) < 2:
        raise FuchsError("Bitte mindestens zwei PDFs zum Zusammenführen wählen.")
    passwords = passwords or {}
    merged = pymupdf.open()
    try:
        for src_path in sources:
            p = Path(src_path).resolve()
            src = open_document(p, passwords.get(p))
            try:
                merged.insert_pdf(src)
            finally:
                src.close()
        return _save_new(merged, Path(out))
    finally:
        merged.close()


@dataclass(frozen=True)
class SplitPart:
    pages: list[int]
    path: Path


def plan_split_every(page_count: int, every: int) -> list[list[int]]:
    if every < 1:
        raise PageRangeError("Bitte mindestens 1 Seite pro Teil angeben.")
    return [list(range(s, min(s + every, page_count))) for s in range(0, page_count, every)]


def plan_split_ranges(text: str, page_count: int) -> list[list[int]]:
    """„1-3; 4-10; 11-“ → ein Teil pro durch Semikolon getrennter Gruppe."""
    groups = [g for g in text.split(";") if g.strip()]
    if not groups:
        raise PageRangeError("Bitte Bereiche angeben, z. B. „1-3; 4-10“.")
    return [parse_page_ranges(g, page_count) for g in groups]


def split_pdf(
    doc: pymupdf.Document, parts: Sequence[Sequence[int]], out_dir: str | Path, stem: str
) -> list[SplitPart]:
    out_dir = Path(out_dir)
    if not out_dir.is_dir():
        raise SaveError(f"Der Ordner „{out_dir}“ existiert nicht.")
    width = len(str(len(parts)))
    result: list[SplitPart] = []
    for n, pages in enumerate(parts, start=1):
        target = out_dir / f"{stem}_Teil{n:0{width}d}.pdf"
        extract_pages(doc, list(pages), target)
        result.append(SplitPart(list(pages), target))
    return result


def _save_new(doc: pymupdf.Document, out: Path) -> Path:
    out = out.resolve()
    try:
        doc.save(out, garbage=3, deflate=True)
    except Exception as exc:
        raise SaveError(
            f"„{out.name}“ konnte nicht gespeichert werden.", detail=str(exc), path=out
        ) from exc
    return out
