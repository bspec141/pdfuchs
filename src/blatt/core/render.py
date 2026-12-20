"""Seiten rastern, ohne Qt. Die Oberfläche macht daraus ein QImage."""

from __future__ import annotations

from dataclasses import dataclass

import pymupdf


@dataclass(frozen=True)
class RenderedPage:
    width: int
    height: int
    stride: int
    samples: bytes  # RGB, 8 Bit pro Kanal


def page_size(doc: pymupdf.Document, index: int) -> tuple[float, float]:
    """Sichtbare Seitengrösse in Punkt (berücksichtigt die Seitendrehung)."""
    r = doc[index].rect
    return r.width, r.height


def all_page_sizes(doc: pymupdf.Document) -> list[tuple[float, float]]:
    return [page_size(doc, i) for i in range(doc.page_count)]


def render_page(
    doc: pymupdf.Document, index: int, scale: float, view_rotation: int = 0
) -> RenderedPage:
    """Rastert eine Seite. ``scale`` 1.0 = 72 dpi; ``view_rotation`` dreht nur die Anzeige."""
    page = doc[index]
    scale = max(0.02, min(scale, 16.0))
    matrix = pymupdf.Matrix(scale, scale).prerotate(view_rotation % 360)
    pix = page.get_pixmap(matrix=matrix, alpha=False, annots=True)
    return RenderedPage(pix.width, pix.height, pix.stride, bytes(pix.samples))


def rotate_rect(
    rect: tuple[float, float, float, float], w: float, h: float, rotation: int
) -> tuple[float, float, float, float]:
    """Dreht ein Rechteck einer Seite der Grösse w×h um ``rotation`` Grad im Uhrzeigersinn."""
    x0, y0, x1, y1 = rect
    rotation %= 360
    if rotation == 90:
        return (h - y1, x0, h - y0, x1)
    if rotation == 180:
        return (w - x1, h - y1, w - x0, h - y0)
    if rotation == 270:
        return (y0, w - x1, y1, w - x0)
    return rect


def rotate_point(x: float, y: float, w: float, h: float, rotation: int) -> tuple[float, float]:
    """Punkt einer Seite w×h, im Uhrzeigersinn um ``rotation`` gedreht (wie :func:`rotate_rect`)."""
    rotation %= 360
    if rotation == 90:
        return (h - y, x)
    if rotation == 180:
        return (w - x, h - y)
    if rotation == 270:
        return (y, w - x)
    return (x, y)


def unrotate_point(x: float, y: float, w: float, h: float, rotation: int) -> tuple[float, float]:
    """Umkehrung von :func:`rotate_point`; w×h ist die Grösse *vor* der Drehung."""
    rotation %= 360
    if rotation == 90:
        return (y, h - x)
    if rotation == 180:
        return (w - x, h - y)
    if rotation == 270:
        return (w - y, x)
    return (x, y)
