"""Volltextsuche."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pymupdf


@dataclass(frozen=True)
class SearchHit:
    page: int
    # Rechteck in sichtbaren Seitenkoordinaten (Punkt, Ursprung oben links, inkl. Drehung)
    rect: tuple[float, float, float, float]


def search_page(page: pymupdf.Page, query: str) -> list[SearchHit]:
    """Sucht ohne Beachtung von Gross-/Kleinschreibung auf einer Seite."""
    query = query.strip()
    if not query:
        return []
    rot = page.rotation_matrix
    hits = []
    for r in page.search_for(query):
        v = (pymupdf.Rect(r) * rot).normalize()
        hits.append(SearchHit(page.number, (v.x0, v.y0, v.x1, v.y1)))
    return hits


def search_document(doc: pymupdf.Document, query: str, start: int = 0) -> Iterator[SearchHit]:
    """Liefert Treffer seitenweise, beginnend bei ``start`` und dann umlaufend."""
    n = doc.page_count
    for k in range(n):
        yield from search_page(doc[(start + k) % n], query)
