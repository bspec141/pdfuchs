"""Kommentare (PDF-Annotationen) anlegen, auflisten, ändern, verschieben und löschen.

Alle Koordinaten sind unrotierte PyMuPDF-Seitenkoordinaten (Punkt, Ursprung oben links), so wie
PyMuPDF sie für Text und Annotationen verwendet. Die Oberfläche rechnet sichtbare Koordinaten
mit :func:`visual_to_page` und :func:`page_to_visual` um.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

import pymupdf

from pdfuchs.core.errors import FuchsError

Point = tuple[float, float]
Rect = tuple[float, float, float, float]
Color = tuple[float, float, float]


# ---- Darstellung --------------------------------------------------------------------

_FIRST_TD = re.compile(rb"(BT\s+(?:[^\n]*\n)*?)(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?) Td")


def fix_freetext_appearance(annot: pymupdf.Annot) -> None:
    """MuPDF setzt die erste Zeile eines Textfelds so hoch, dass die Punkte von Ä, Ö und Ü
    am oberen Rand abgeschnitten werden. Den Text etwas nach unten rücken."""
    if annot.type[1] != "FreeText":
        return
    doc = annot.get_parent().parent
    kind, ref = doc.xref_get_key(annot.xref, "AP/N")
    if kind != "xref":
        return
    ap = int(ref.split()[0])
    stream = doc.xref_stream(ap)
    if stream is None:
        return
    shift = 0.18 * _freetext_fontsize(annot) + 0.8

    def move(m: re.Match) -> bytes:
        y = float(m.group(3)) - shift
        return m.group(1) + m.group(2) + b" " + f"{y:.2f}".encode() + b" Td"

    fixed, n = _FIRST_TD.subn(move, stream, count=1)
    if n:
        doc.update_stream(ap, fixed)


def _update(annot: pymupdf.Annot, **kwargs) -> None:
    """annot.update() plus Korrektur der Textfeld-Darstellung."""
    annot.update(**kwargs)
    fix_freetext_appearance(annot)


TYPE_NAMES = {
    "Highlight": "Hervorhebung",
    "Underline": "Unterstreichung",
    "StrikeOut": "Durchstreichung",
    "Squiggly": "Wellenlinie",
    "Text": "Notiz",
    "FreeText": "Textfeld",
    "Ink": "Freihand",
    "Square": "Rechteck",
    "Circle": "Ellipse",
    "Line": "Linie",
    "PolyLine": "Polylinie",
    "Polygon": "Fläche",
    "Stamp": "Stempel",
    "Redact": "Schwärzung (vorgemerkt)",
    "FileAttachment": "Dateianhang",
    "Caret": "Einfügemarke",
}
IGNORED_TYPES = {"Link", "Widget", "Popup"}
TEXT_MARKUP = {"Highlight", "Underline", "StrikeOut", "Squiggly"}
MEASURE_PREFIX = "pdfuchs-measure:"
#: Messungen aus der Zeit, als PDFuchs noch „PDFuchs“ hiess
LEGACY_MEASURE_PREFIXES = ("blatt-measure:",)


def _is_measure(subject: str) -> bool:
    return subject.startswith((MEASURE_PREFIX, *LEGACY_MEASURE_PREFIXES))


@dataclass
class Style:
    color: Color = (0.88, 0.51, 0.24)
    fill: Color | None = None
    width: float = 1.5
    opacity: float = 1.0
    fontsize: float = 12.0
    author: str = ""


@dataclass(frozen=True)
class AnnotInfo:
    page: int
    xref: int
    kind: str  # PDF-Typ, z. B. "Highlight"
    label: str  # deutscher Name
    author: str
    content: str
    modified: str
    rect: Rect
    color: Color | None
    opacity: float
    width: float
    group: str = ""  # gemeinsame Messung


@dataclass(frozen=True)
class Word:
    rect: Rect
    text: str
    block: int
    line: int
    index: int


# ---- Koordinaten --------------------------------------------------------------------


def visual_to_page(page: pymupdf.Page, x: float, y: float) -> Point:
    p = pymupdf.Point(x, y) * page.derotation_matrix
    return (p.x, p.y)


def page_to_visual(page: pymupdf.Page, rect: Rect) -> Rect:
    r = (pymupdf.Rect(rect) * page.rotation_matrix).normalize()
    return (r.x0, r.y0, r.x1, r.y1)


def _rect(r) -> Rect:
    r = pymupdf.Rect(r)
    return (r.x0, r.y0, r.x1, r.y1)


_NO_RECT = {"Highlight", "Underline", "StrikeOut", "Squiggly", "Ink", "Line", "Polygon", "PolyLine"}


def _arect(a: pymupdf.Annot) -> pymupdf.Rect:
    """Umgebendes Rechteck; manche Typen haben in PyMuPDF 2.x kein /Rect mehr."""
    if a.type[1] in _NO_RECT:
        b = a.bounds
        return pymupdf.Rect(b() if callable(b) else b)
    return pymupdf.Rect(a.rect)


# ---- Text unter dem Mauszeiger ------------------------------------------------------


def page_words(page: pymupdf.Page) -> list[Word]:
    words = page.get_text("words", sort=False)
    out = [Word((w[0], w[1], w[2], w[3]), w[4], w[5], w[6], w[7]) for w in words]
    out.sort(key=lambda w: (w.block, w.line, w.index))
    return out


def _nearest(words: Sequence[Word], pt: Point) -> int:
    best, best_d = 0, math.inf
    for i, w in enumerate(words):
        x0, y0, x1, y1 = w.rect
        dx = max(x0 - pt[0], 0, pt[0] - x1)
        dy = max(y0 - pt[1], 0, pt[1] - y1)
        d = dx * dx + dy * dy * 4  # vertikaler Abstand zählt mehr: Zeile zuerst treffen
        if d < best_d:
            best, best_d = i, d
    return best


def words_between(page: pymupdf.Page, start: Point, end: Point) -> list[Word]:
    """Wörter in Lesereihenfolge vom Wort am Startpunkt bis zum Wort am Endpunkt."""
    words = page_words(page)
    if not words:
        return []
    a, b = _nearest(words, start), _nearest(words, end)
    if a > b:
        a, b = b, a
    return words[a : b + 1]


def line_rects(words: Sequence[Word]) -> list[Rect]:
    """Fasst Wörter derselben Zeile zu einem Rechteck zusammen (für Markierungen)."""
    rects: list[Rect] = []
    key = None
    for w in words:
        k = (w.block, w.line)
        if k != key:
            rects.append(w.rect)
            key = k
        else:
            x0, y0, x1, y1 = rects[-1]
            rects[-1] = (
                min(x0, w.rect[0]),
                min(y0, w.rect[1]),
                max(x1, w.rect[2]),
                max(y1, w.rect[3]),
            )
    return rects


def words_text(words: Sequence[Word]) -> str:
    parts: list[str] = []
    key = None
    for w in words:
        k = (w.block, w.line)
        if key is not None:
            parts.append(" " if k == key else "\n")
        parts.append(w.text)
        key = k
    return "".join(parts)


# ---- Anlegen ------------------------------------------------------------------------


def _finish(
    annot: pymupdf.Annot,
    style: Style,
    content: str = "",
    subject: str = "",
    stroke: bool = True,
    fill: bool = False,
) -> int:
    colors: dict = {}
    if stroke:
        colors["stroke"] = style.color
    if fill and style.fill is not None:
        colors["fill"] = style.fill
    if colors:
        annot.set_colors(**colors)
    if style.opacity < 1:
        annot.set_opacity(style.opacity)
    info = {"title": style.author, "content": content}
    if subject:
        info["subject"] = subject
    annot.set_info(**info)
    _update(annot)
    return annot.xref


def add_text_markup(
    page: pymupdf.Page, kind: str, rects: Sequence[Rect], style: Style, content: str = ""
) -> int:
    if not rects:
        raise FuchsError("Bitte über Text ziehen, um ihn zu markieren.")
    quads = [pymupdf.Rect(r).quad for r in rects]
    adders = {
        "Highlight": page.add_highlight_annot,
        "Underline": page.add_underline_annot,
        "StrikeOut": page.add_strikeout_annot,
        "Squiggly": page.add_squiggly_annot,
    }
    annot = adders[kind](quads)
    return _finish(annot, style, content)


def add_note(page: pymupdf.Page, point: Point, text: str, style: Style) -> int:
    annot = page.add_text_annot(pymupdf.Point(point), text, icon="Comment")
    return _finish(annot, style, text)


def add_textbox(page: pymupdf.Page, rect: Rect, text: str, style: Style) -> int:
    annot = page.add_freetext_annot(
        pymupdf.Rect(rect),
        text,
        fontsize=style.fontsize,
        fontname="helv",
        text_color=style.color,
        fill_color=style.fill,
        border_width=style.width if style.width > 0 else 0,
        opacity=style.opacity,
    )
    annot.set_info(title=style.author, content=text)
    _update(annot, fontsize=style.fontsize, text_color=style.color, fill_color=style.fill)
    return annot.xref


def add_ink(page: pymupdf.Page, strokes: Sequence[Sequence[Point]], style: Style) -> int:
    strokes = [list(s) for s in strokes if len(s) >= 2]
    if not strokes:
        raise FuchsError("Die Freihandlinie ist zu kurz.")
    annot = page.add_ink_annot(strokes)
    annot.set_border(width=style.width)
    return _finish(annot, style)


def add_shape(page: pymupdf.Page, kind: str, rect: Rect, style: Style) -> int:
    r = pymupdf.Rect(rect).normalize()
    if r.width < 2 or r.height < 2:
        raise FuchsError("Die Form ist zu klein.")
    annot = page.add_rect_annot(r) if kind == "Square" else page.add_circle_annot(r)
    annot.set_border(width=style.width)
    return _finish(annot, style, fill=True)


def add_line(
    page: pymupdf.Page,
    p1: Point,
    p2: Point,
    style: Style,
    arrow: bool = False,
    content: str = "",
    subject: str = "",
    both_ends: bool = False,
) -> int:
    if math.dist(p1, p2) < 2:
        raise FuchsError("Die Linie ist zu kurz.")
    annot = page.add_line_annot(pymupdf.Point(p1), pymupdf.Point(p2))
    annot.set_border(width=style.width)
    if arrow or both_ends:
        start = pymupdf.PDF_ANNOT_LE_OPEN_ARROW if both_ends else pymupdf.PDF_ANNOT_LE_NONE
        annot.set_line_ends(start, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
    return _finish(annot, style, content, subject, fill=True)


def add_stamp_image(
    page: pymupdf.Page, rect: Rect, image: pymupdf.Pixmap | bytes, style: Style, name: str = ""
) -> int:
    pix = image if isinstance(image, pymupdf.Pixmap) else pymupdf.Pixmap(image)
    annot = page.add_stamp_annot(pymupdf.Rect(rect), stamp=pix)
    if style.opacity < 1:
        annot.set_opacity(style.opacity)
    annot.set_info(title=style.author, content=name, subject="Stempel")
    _update(annot)
    return annot.xref


# ---- Stempel ------------------------------------------------------------------------


@dataclass(frozen=True)
class TextStamp:
    text: str
    color: Color = (0.78, 0.12, 0.12)
    with_date: bool = False


def _hex(c: Color) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(round(v * 255) for v in c))


def render_text_stamp(
    stamp: TextStamp, author: str = "", when: datetime | None = None, dpi: int = 220
) -> pymupdf.Pixmap:
    """Zeichnet einen Stempel (Rahmen + Text) als Bild mit transparentem Hintergrund."""
    when = when or datetime.now()
    lines = [stamp.text]
    if stamp.with_date:
        sub = when.strftime("%d.%m.%Y %H:%M")
        if author:
            sub = f"{author}, {sub}"
        lines.append(sub)
    width = max(120.0, 14.0 * len(stamp.text) + 30, 6.5 * len(lines[-1]) + 30)
    height = 46.0 if len(lines) == 1 else 62.0
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    r = page.rect + (2, 2, -2, -2)
    page.draw_rect(r, color=stamp.color, width=2.6, radius=0.18)
    html = f"<div style='text-align:center;color:{_hex(stamp.color)};font-family:sans-serif'>"
    html += f"<b style='font-size:20px;letter-spacing:1px'>{_esc(stamp.text)}</b>"
    if len(lines) > 1:
        html += f"<br><span style='font-size:9px'>{_esc(lines[1])}</span>"
    html += "</div>"
    page.insert_htmlbox(r + (4, 8, -4, -2), html)
    pix = page.get_pixmap(dpi=dpi, alpha=True)
    doc.close()
    return pix


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def stamp_rect(center: Point, pix: pymupdf.Pixmap, dpi: int = 220, scale: float = 1.0) -> Rect:
    w = pix.width * 72 / dpi * scale
    h = pix.height * 72 / dpi * scale
    return (center[0] - w / 2, center[1] - h / 2, center[0] + w / 2, center[1] + h / 2)


# ---- Messen -------------------------------------------------------------------------


@dataclass(frozen=True)
class MeasureScale:
    """Massstab: ``paper_mm`` auf dem Papier entsprechen ``real`` Einheiten ``unit``."""

    paper_mm: float = 1.0
    real: float = 1.0
    unit: str = "mm"

    def convert(self, points: float) -> float:
        return points * 25.4 / 72 / self.paper_mm * self.real

    def convert_area(self, points2: float) -> float:
        f = 25.4 / 72 / self.paper_mm * self.real
        return points2 * f * f

    @property
    def label(self) -> str:
        return f"{_num(self.paper_mm)} mm = {_num(self.real)} {self.unit}"


def _num(v: float, digits: int = 2) -> str:
    text = f"{v:,.{digits}f}".replace(",", "'").replace(".", ",")
    if "," in text:
        text = text.rstrip("0").rstrip(",")
    return text


def polygon_area(points: Sequence[Point]) -> float:
    n = len(points)
    s = 0.0
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def polygon_perimeter(points: Sequence[Point]) -> float:
    n = len(points)
    return sum(math.dist(points[i], points[(i + 1) % n]) for i in range(n))


def format_distance(points: float, scale: MeasureScale) -> str:
    return f"{_num(scale.convert(points))} {scale.unit}"


def format_area(points2: float, scale: MeasureScale) -> str:
    return f"{_num(scale.convert_area(points2))} {scale.unit}²"


def _label(page: pymupdf.Page, at: Point, text: str, style: Style, group: str) -> int:
    fs = max(7.0, min(style.fontsize, 14.0))
    w = fs * 0.55 * len(text) + 8
    h = fs + 6
    r = pymupdf.Rect(at[0] - w / 2, at[1] - h / 2, at[0] + w / 2, at[1] + h / 2)
    annot = page.add_freetext_annot(
        r,
        text,
        fontsize=fs,
        fontname="helv",
        text_color=style.color,
        fill_color=(1, 1, 1),
        border_width=0,
    )
    annot.set_info(title=style.author, content=text, subject=group)
    _update(annot)
    return annot.xref


def add_distance(
    page: pymupdf.Page, p1: Point, p2: Point, scale: MeasureScale, style: Style
) -> tuple[int, int, str]:
    text = format_distance(math.dist(p1, p2), scale)
    group = MEASURE_PREFIX + uuid.uuid4().hex[:12]
    line = add_line(
        page,
        p1,
        p2,
        style,
        content=f"Abstand: {text} ({scale.label})",
        subject=group,
        both_ends=True,
    )
    mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 - style.fontsize)
    label = _label(page, mid, text, style, group)
    return line, label, text


def add_area(
    page: pymupdf.Page, points: Sequence[Point], scale: MeasureScale, style: Style
) -> tuple[int, int, str]:
    if len(points) < 3:
        raise FuchsError("Für eine Fläche bitte mindestens drei Punkte setzen.")
    area = polygon_area(points)
    if area < 4:
        raise FuchsError("Die Fläche ist zu klein.")
    text = format_area(area, scale)
    perim = format_distance(polygon_perimeter(points), scale)
    group = MEASURE_PREFIX + uuid.uuid4().hex[:12]
    annot = page.add_polygon_annot([pymupdf.Point(p) for p in points])
    annot.set_border(width=style.width)
    fill_style = Style(
        style.color,
        style.fill or style.color,
        style.width,
        style.opacity if style.fill else min(style.opacity, 0.35),
        style.fontsize,
        style.author,
    )
    xref = _finish(
        annot, fill_style, f"Fläche: {text}, Umfang: {perim} ({scale.label})", group, fill=True
    )
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    label = _label(page, (cx, cy), text, style, group)
    return xref, label, text


# ---- Auflisten und ändern -----------------------------------------------------------


def _annot_by_xref(page: pymupdf.Page, xref: int) -> pymupdf.Annot:
    for a in page.annots():
        if a.xref == xref:
            return a
    raise FuchsError("Der Kommentar wurde nicht gefunden.")


def _info(page_no: int, a: pymupdf.Annot) -> AnnotInfo:
    kind = a.type[1]
    info = a.info or {}
    colors = a.colors or {}
    stroke = colors.get("stroke") or colors.get("fill")
    border = a.border or {}
    subject = info.get("subject") or ""
    return AnnotInfo(
        page=page_no,
        xref=a.xref,
        kind=kind,
        label=TYPE_NAMES.get(kind, kind),
        author=info.get("title") or "",
        content=info.get("content") or "",
        modified=info.get("modDate") or "",
        rect=_rect(_arect(a)),
        color=tuple(stroke[:3]) if stroke and len(stroke) >= 3 else None,
        opacity=a.opacity if a.opacity is not None and a.opacity >= 0 else 1.0,
        width=float(border.get("width") or 0) if border.get("width", -1) >= 0 else 0.0,
        group=subject if _is_measure(subject) else "",
    )


def list_annotations(doc: pymupdf.Document) -> list[AnnotInfo]:
    out: list[AnnotInfo] = []
    for page in doc:
        for a in page.annots():
            if a.type[1] not in IGNORED_TYPES:
                out.append(_info(page.number, a))
    return out


def page_annotations(page: pymupdf.Page) -> list[AnnotInfo]:
    return [_info(page.number, a) for a in page.annots() if a.type[1] not in IGNORED_TYPES]


def get_annotation(page: pymupdf.Page, xref: int) -> AnnotInfo:
    return _info(page.number, _annot_by_xref(page, xref))


def annotation_at(page: pymupdf.Page, point: Point, tolerance: float = 3.0) -> int | None:
    """Oberster Kommentar unter dem Punkt (xref) oder None."""
    hit = None
    for a in page.annots():
        if a.type[1] in IGNORED_TYPES:
            continue
        r = _arect(a) + (-tolerance, -tolerance, tolerance, tolerance)
        if r.contains(pymupdf.Point(point)):
            hit = a.xref  # spätere Annotationen liegen oben
    return hit


def _group_members(page: pymupdf.Page, xref: int) -> list[int]:
    a = _annot_by_xref(page, xref)
    subject = (a.info or {}).get("subject") or ""
    if not _is_measure(subject):
        return [xref]
    return [b.xref for b in page.annots() if (b.info or {}).get("subject") == subject]


def delete_annotation(page: pymupdf.Page, xref: int) -> int:
    """Löscht den Kommentar (bei Messungen auch die zugehörige Beschriftung)."""
    members = _group_members(page, xref)
    for x in members:
        page.delete_annot(_annot_by_xref(page, x))
    return len(members)


def set_content(page: pymupdf.Page, xref: int, text: str) -> int:
    """Ändert den Text; gibt die (bei Textfeldern neue) xref zurück."""
    a = _annot_by_xref(page, xref)
    a.set_info(content=text)
    if a.type[1] == "FreeText":
        # FreeText zeigt den Inhalt selbst an: mit gleichem Stil neu anlegen
        info = _info(page.number, a)
        rect = a.rect
        style = Style(
            color=info.color or (0, 0, 0),
            opacity=info.opacity,
            width=info.width,
            author=info.author,
        )
        fontsize = _freetext_fontsize(a)
        fill = (a.colors or {}).get("fill")
        page.delete_annot(a)
        style.fontsize = fontsize
        style.fill = tuple(fill[:3]) if fill else None
        return add_textbox(page, _rect(rect), text, style)
    _update(a)
    return xref


def _freetext_fontsize(a: pymupdf.Annot) -> float:
    """Schriftgrösse aus dem /DA-Eintrag (PyMuPDF bietet dafür kein öffentliches API)."""
    try:
        doc = a.get_parent().parent
        raw = doc.xref_get_key(a.xref, "DA")[1]
        parts = raw.split()
        idx = parts.index("Tf")
        return float(parts[idx - 1])
    except (ValueError, IndexError, AttributeError):
        return 12.0


def set_style(
    page: pymupdf.Page,
    xref: int,
    color: Color | None = None,
    opacity: float | None = None,
    width: float | None = None,
) -> None:
    for x in _group_members(page, xref):
        a = _annot_by_xref(page, x)
        kind = a.type[1]
        if color is not None:
            if kind == "FreeText":
                _update(a, text_color=color)
            elif kind != "Stamp":
                a.set_colors(stroke=color)
                fill = (a.colors or {}).get("fill")
                if kind == "Polygon" and fill:
                    a.set_colors(stroke=color, fill=color)
        if opacity is not None:
            a.set_opacity(max(0.05, min(1.0, opacity)))
        if width is not None and kind not in TEXT_MARKUP | {"Text", "Stamp"} and x == xref:
            a.set_border(width=max(0.0, width))
        _update(a)


def move_annotation(page: pymupdf.Page, xref: int, dx: float, dy: float) -> int:
    """Verschiebt einen Kommentar; gibt die (evtl. neue) xref zurück."""
    first = xref
    for x in _group_members(page, xref):
        a = _annot_by_xref(page, x)
        kind = a.type[1]
        if kind in TEXT_MARKUP:
            raise FuchsError("Textmarkierungen bleiben am Text und lassen sich nicht verschieben.")
        if kind in ("Line", "Ink", "Polygon", "PolyLine"):
            new = _recreate_shifted(page, a, dx, dy)
            if x == xref:
                first = new
        else:
            a.set_rect(pymupdf.Rect(a.rect) + (dx, dy, dx, dy))
            _update(a)
    return first


def _recreate_shifted(page: pymupdf.Page, a: pymupdf.Annot, dx: float, dy: float) -> int:
    kind = a.type[1]
    info = dict(a.info or {})
    colors = a.colors or {}
    border = a.border or {}
    opacity = a.opacity
    line_ends = a.line_ends
    verts = a.vertices
    page.delete_annot(a)
    if kind == "Ink":
        strokes = [[(p[0] + dx, p[1] + dy) for p in s] for s in verts]
        new = page.add_ink_annot(strokes)
    elif kind == "Line":
        (x1, y1), (x2, y2) = verts[0], verts[1]
        new = page.add_line_annot(pymupdf.Point(x1 + dx, y1 + dy), pymupdf.Point(x2 + dx, y2 + dy))
    elif kind == "Polygon":
        new = page.add_polygon_annot([pymupdf.Point(p[0] + dx, p[1] + dy) for p in verts])
    else:
        new = page.add_polyline_annot([pymupdf.Point(p[0] + dx, p[1] + dy) for p in verts])
    c = {k: v for k, v in colors.items() if v}
    if c:
        new.set_colors(**c)
    if border.get("width", -1) >= 0:
        new.set_border(width=border["width"])
    if line_ends and kind in ("Line", "PolyLine"):
        new.set_line_ends(*line_ends)
    if opacity is not None and 0 <= opacity < 1:
        new.set_opacity(opacity)
    new.set_info(
        title=info.get("title", ""),
        content=info.get("content", ""),
        subject=info.get("subject", ""),
    )
    _update(new)
    return new.xref


@dataclass
class ToolStyles:
    """Zuletzt benutzte Stile je Werkzeug (die UI speichert sie)."""

    styles: dict[str, Style] = field(default_factory=dict)

    def get(self, tool: str) -> Style:
        if tool not in self.styles:
            self.styles[tool] = default_style(tool)
        return self.styles[tool]


def default_style(tool: str) -> Style:
    yellow = (1.0, 0.85, 0.1)
    red = (0.86, 0.15, 0.15)
    blue = (0.15, 0.4, 0.86)
    return {
        "highlight": Style(color=yellow, opacity=0.5),
        "underline": Style(color=blue),
        "strikeout": Style(color=red),
        "note": Style(color=yellow),
        "textbox": Style(color=(0.1, 0.1, 0.1), width=0, fontsize=12),
        "ink": Style(color=blue, width=2),
        "rect": Style(color=red, width=1.5),
        "circle": Style(color=red, width=1.5),
        "line": Style(color=red, width=1.5),
        "arrow": Style(color=red, width=1.5),
        "distance": Style(color=(0.85, 0.1, 0.5), width=1, fontsize=9),
        "area": Style(color=(0.85, 0.1, 0.5), width=1, fontsize=9),
        "stamp": Style(),
    }.get(tool, Style())
