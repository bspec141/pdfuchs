"""Druck-Logik ohne Qt: welche Seiten, wie gross, wie gedreht, in welcher Auflösung.

Die UI (``pdfuchs.ui.printing``) liefert nur die Masse des bedruckbaren Bereichs und malt die
hier gerasterten Seiten auf den Drucker.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import pymupdf

from pdfuchs.core.render import RenderedPage

#: Höher bringt auf Papier sichtbar nichts mehr, kostet aber Speicher und Zeit pro Seite.
MAX_PRINT_DPI = 300
MIN_PRINT_DPI = 150


class Scaling(Enum):
    FIT = "fit"  # auf den bedruckbaren Bereich einpassen (vergrössern und verkleinern)
    SHRINK = "shrink"  # nur zu grosse Seiten verkleinern, sonst Originalgrösse
    ACTUAL = "actual"  # immer Originalgrösse (kann abgeschnitten werden)


@dataclass(frozen=True)
class Placement:
    """Wo eine Seite auf dem Blatt landet, in Einheiten des bedruckbaren Bereichs."""

    rotate: bool  # Seite um 90° drehen, damit Quer- auf Hochformat passt (und umgekehrt)
    x: float
    y: float
    width: float
    height: float


def place_page(
    page_w: float,
    page_h: float,
    area_w: float,
    area_h: float,
    units_per_pt: float,
    scaling: Scaling = Scaling.FIT,
    auto_rotate: bool = True,
) -> Placement:
    """Zentriert eine Seite (Masse in pt) im bedruckbaren Bereich (Masse in Geräte-Einheiten).

    ``units_per_pt`` rechnet pt in Geräte-Einheiten um (Drucker mit 600 dpi: 600/72).
    """
    if page_w <= 0 or page_h <= 0 or area_w <= 0 or area_h <= 0:
        raise ValueError("Seiten- und Druckbereich müssen eine positive Grösse haben.")
    rotate = auto_rotate and (page_w > page_h) != (area_w > area_h) and page_w != page_h
    w, h = (page_h, page_w) if rotate else (page_w, page_h)
    natural = units_per_pt
    fit = min(area_w / w, area_h / h)
    if scaling is Scaling.FIT:
        scale = fit
    elif scaling is Scaling.SHRINK:
        scale = min(natural, fit)
    else:
        scale = natural
    out_w, out_h = w * scale, h * scale
    return Placement(rotate, (area_w - out_w) / 2, (area_h - out_h) / 2, out_w, out_h)


def print_dpi(printer_dpi: int) -> int:
    """Rasterauflösung für den Druck: Druckerauflösung, aber auf 150–300 dpi begrenzt."""
    return max(MIN_PRINT_DPI, min(MAX_PRINT_DPI, printer_dpi or MAX_PRINT_DPI))


def pages_to_print(
    page_count: int,
    first: int = 0,
    last: int = 0,
    current: int | None = None,
    selection: list[int] | None = None,
) -> list[int]:
    """0-basierte Seiten für einen Druckauftrag.

    ``first``/``last`` sind 1-basiert wie im Druckdialog (0 = nicht gesetzt). ``current``
    druckt nur diese Seite, ``selection`` genau diese Seiten. Werte ausserhalb des Dokuments
    werden auf das Dokument begrenzt.
    """
    if page_count <= 0:
        return []
    if selection:
        return [p for p in dict.fromkeys(selection) if 0 <= p < page_count]
    if current is not None:
        return [current] if 0 <= current < page_count else []
    if first <= 0 and last <= 0:
        return list(range(page_count))
    lo = max(1, first or 1)
    hi = min(page_count, last or page_count)
    return list(range(lo - 1, hi)) if lo <= hi else []


def render_for_print(
    doc: pymupdf.Document, index: int, dpi: int, rotate: bool = False, annots: bool = True
) -> RenderedPage:
    """Rastert eine Seite für den Drucker, mit Kommentaren und Formularwerten.

    Weisser Hintergrund, kein Alphakanal. ``rotate`` dreht um 90° im Uhrzeigersinn.
    """
    page = doc[index]
    zoom = dpi / 72
    matrix = pymupdf.Matrix(zoom, zoom)
    if rotate:
        matrix = matrix.prerotate(90)
    pix = page.get_pixmap(matrix=matrix, alpha=False, annots=annots)
    return RenderedPage(pix.width, pix.height, pix.stride, bytes(pix.samples))
