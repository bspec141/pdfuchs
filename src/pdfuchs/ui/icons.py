"""Lädt die eigenen SVG-Icons und färbt sie passend zum Theme ein."""

from __future__ import annotations

from functools import cache
from importlib import resources

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SIZES = (16, 20, 24, 32, 48)


@cache
def _svg_source(name: str) -> str:
    return (resources.files("pdfuchs.ui") / "icons" / f"{name}.svg").read_text(encoding="utf-8")


def available_icons() -> list[str]:
    folder = resources.files("pdfuchs.ui") / "icons"
    return sorted(p.name[:-4] for p in folder.iterdir() if p.name.endswith(".svg"))


def render_svg(name: str, size: int, color: str, accent: str | None = None) -> QPixmap:
    svg = _svg_source(name).replace("currentColor", color)
    if accent:
        svg = svg.replace("var(--accent)", accent)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pix


def icon(
    name: str, color: str, active_color: str | None = None, accent: str | None = None
) -> QIcon:
    """Icon in ``color``; im gedrückten/aktiven Zustand optional in ``active_color``."""
    result = QIcon()
    for size in _SIZES:
        result.addPixmap(render_svg(name, size, color, accent), QIcon.Mode.Normal, QIcon.State.Off)
        if active_color:
            on = render_svg(name, size, active_color, accent)
            result.addPixmap(on, QIcon.Mode.Normal, QIcon.State.On)
            result.addPixmap(on, QIcon.Mode.Active, QIcon.State.On)
    return result
