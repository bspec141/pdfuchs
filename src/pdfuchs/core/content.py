"""Seiteninhalt ergänzen: Bilder, Links, Kopf-/Fusszeilen, Seitenzahlen, Bates-Nummern,
Wasserzeichen. Positionen sind sichtbare Koordinaten (wie auf der evtl. gedrehten Seite)."""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import FuchsError
from pdfuchs.core.pages import MM
from pdfuchs.core.text_edit import FontChoice, new_text_font, write_text

# ---- Bilder ------------------------------------------------------------------------


@dataclass
class ImageInfo:
    page: int
    xref: int
    bbox: tuple[float, float, float, float]  # unrotiert
    width: int
    height: int


def load_pixmap(source: str | Path | bytes) -> pymupdf.Pixmap:
    try:
        pix = pymupdf.Pixmap(source if isinstance(source, bytes) else str(source))
    except Exception as exc:
        raise FuchsError(
            "Das Bild kann nicht gelesen werden. Unterstützt werden PNG, JPG, BMP, GIF und TIFF.",
            detail=str(exc),
        ) from exc
    if pix.colorspace and pix.colorspace.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)  # CMYK o. ä. → RGB
    return pix


def page_images(page: pymupdf.Page) -> list[ImageInfo]:
    out = []
    for info in page.get_image_info(xrefs=True):
        xref = info.get("xref", 0)
        if xref <= 0:
            continue  # Inline-Bild: nicht ersetzbar
        if info["width"] <= 1 and info["height"] <= 1:
            continue  # Platzhalter eines gelöschten Bildes
        out.append(ImageInfo(page.number, xref, tuple(info["bbox"]), info["width"], info["height"]))
    return out


def image_at(page: pymupdf.Page, point: tuple[float, float]) -> ImageInfo | None:
    p = pymupdf.Point(point)
    hits = [i for i in page_images(page) if pymupdf.Rect(i.bbox).contains(p)]
    if not hits:
        return None
    return min(hits, key=lambda i: (i.bbox[2] - i.bbox[0]) * (i.bbox[3] - i.bbox[1]))


def fit_rect(visual_rect, img_w: int, img_h: int) -> pymupdf.Rect:
    """Rechteck mit dem Seitenverhältnis des Bildes, zentriert im gezogenen Rahmen."""
    r = pymupdf.Rect(visual_rect).normalize()
    if img_w <= 0 or img_h <= 0 or r.is_empty:
        return r
    scale = min(r.width / img_w, r.height / img_h)
    w, h = img_w * scale, img_h * scale
    x0 = r.x0 + (r.width - w) / 2
    y0 = r.y0 + (r.height - h) / 2
    return pymupdf.Rect(x0, y0, x0 + w, y0 + h)


def insert_image(
    page: pymupdf.Page,
    visual_rect,
    source: str | Path | bytes | pymupdf.Pixmap,
    keep_proportion: bool = True,
    overlay: bool = True,
) -> int:
    """Bild einfügen; gibt die xref zurück."""
    pix = source if isinstance(source, pymupdf.Pixmap) else load_pixmap(source)
    vis = (
        fit_rect(visual_rect, pix.width, pix.height)
        if keep_proportion
        else pymupdf.Rect(visual_rect).normalize()
    )
    if vis.is_empty or vis.width < 1 or vis.height < 1:
        raise FuchsError("Der Bereich für das Bild ist zu klein.")
    r = vis * page.derotation_matrix
    return page.insert_image(
        r, pixmap=pix, rotate=page.rotation, keep_proportion=False, overlay=overlay
    )


def _swap_image(page: pymupdf.Page, xref: int, pix: pymupdf.Pixmap) -> None:
    """Bildobjekt ``xref`` durch ``pix`` ersetzen; Position und Grösse bleiben.

    Wie PyMuPDFs replace_image, entfernt aber zusätzlich den Hilfseintrag in den
    Seitenressourcen. Sonst bliebe ein Duplikat mit gleichem Inhalt zurück und
    get_image_info würde die falsche xref melden."""
    doc = page.parent
    if not doc.xref_is_image(xref):
        raise FuchsError("Das Bild wurde nicht gefunden.")
    known = {(img[0], img[7]) for img in doc.get_page_images(page.number, full=True)}
    new_xref = page.insert_image(page.rect, pixmap=pix)
    doc.xref_copy(new_xref, xref)
    doc.update_stream(page.get_contents()[-1], b" ")
    for img in doc.get_page_images(page.number, full=True):
        if img[0] == new_xref and (img[0], img[7]) not in known and img[9] == 0:
            doc.xref_set_key(page.xref, f"Resources/XObject/{img[7]}", "null")


def replace_image(page: pymupdf.Page, xref: int, source: str | Path | bytes) -> None:
    """Bild ersetzen (alle Stellen, die dieses Bild verwenden)."""
    pix = load_pixmap(source)
    try:
        _swap_image(page, xref, pix)
    except FuchsError:
        raise
    except Exception as exc:
        raise FuchsError("Das Bild konnte nicht ersetzt werden.", detail=str(exc)) from exc


def delete_image(page: pymupdf.Page, xref: int) -> None:
    """Bild entfernen (wird durch ein unsichtbares 1×1-Bild ersetzt)."""
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 1, 1), 1)
    pix.clear_with()
    try:
        _swap_image(page, xref, pix)
    except FuchsError:
        raise
    except Exception as exc:
        raise FuchsError("Das Bild konnte nicht gelöscht werden.", detail=str(exc)) from exc


# ---- Links -------------------------------------------------------------------------


@dataclass
class LinkInfo:
    page: int
    index: int
    rect: tuple[float, float, float, float]  # unrotiert
    kind: str  # "uri", "page", "other"
    uri: str = ""
    target: int = -1

    @property
    def description(self) -> str:
        if self.kind == "uri":
            return self.uri
        if self.kind == "page":
            return f"Seite {self.target + 1}"
        return "Link"


def page_links(page: pymupdf.Page) -> list[LinkInfo]:
    out = []
    for i, ln in enumerate(page.get_links()):
        rect = pymupdf.Rect(ln["from"]) * page.derotation_matrix
        kind = ln.get("kind")
        if kind == pymupdf.LINK_URI:
            out.append(LinkInfo(page.number, i, tuple(rect), "uri", uri=ln.get("uri", "")))
        elif kind in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED) and ln.get("page", -1) >= 0:
            out.append(LinkInfo(page.number, i, tuple(rect), "page", target=ln["page"]))
        else:
            out.append(LinkInfo(page.number, i, tuple(rect), "other"))
    return out


def link_at(page: pymupdf.Page, point: tuple[float, float]) -> LinkInfo | None:
    p = pymupdf.Point(point)
    for ln in page_links(page):
        if pymupdf.Rect(ln.rect).contains(p):
            return ln
    return None


def normalize_uri(uri: str) -> str:
    u = uri.strip()
    if not u:
        raise FuchsError("Bitte eine Adresse angeben.")
    if "@" in u and "://" not in u and not u.startswith("mailto:"):
        return "mailto:" + u
    if "://" not in u and not u.startswith("mailto:"):
        return "https://" + u
    return u


def add_link(
    page: pymupdf.Page, visual_rect, uri: str | None = None, target_page: int | None = None
) -> None:
    r = pymupdf.Rect(visual_rect).normalize()
    if r.width < 2 or r.height < 2:
        raise FuchsError("Der Linkbereich ist zu klein.")
    if uri is not None:
        link = {"kind": pymupdf.LINK_URI, "from": r, "uri": normalize_uri(uri)}
    elif target_page is not None:
        if not 0 <= target_page < page.parent.page_count:
            raise FuchsError(f"Die Seite {target_page + 1} gibt es nicht.")
        link = {
            "kind": pymupdf.LINK_GOTO,
            "from": r,
            "page": target_page,
            "to": pymupdf.Point(0, 0),
        }
    else:
        raise FuchsError("Bitte eine Adresse oder eine Seite angeben.")
    # insert_link erwartet unrotierte Koordinaten (get_links liefert sichtbare)
    link["from"] = r * page.derotation_matrix
    page.insert_link(link)


def delete_link(page: pymupdf.Page, index: int) -> None:
    links = page.get_links()
    if not 0 <= index < len(links):
        raise FuchsError("Der Link wurde nicht gefunden.")
    page.delete_link(links[index])


# ---- Kopf-/Fusszeilen, Seitenzahlen, Bates -------------------------------------------

POSITIONS = ("top_left", "top_center", "top_right", "bottom_left", "bottom_center", "bottom_right")
POSITION_NAMES = {
    "top_left": "Oben links",
    "top_center": "Oben Mitte",
    "top_right": "Oben rechts",
    "bottom_left": "Unten links",
    "bottom_center": "Unten Mitte",
    "bottom_right": "Unten rechts",
}
TOKENS = {
    "{seite}": "Seitennummer",
    "{seiten}": "Seitenanzahl",
    "{datum}": "Heutiges Datum",
    "{datei}": "Dateiname",
    "{bates}": "Bates-Nummer",
}


@dataclass
class HeaderFooter:
    texts: dict[str, str] = field(default_factory=dict)  # Position → Vorlage
    fontsize: float = 9.0
    color: tuple[float, float, float] = (0.2, 0.2, 0.2)
    family: str = "arial"
    margin_mm: float = 10.0
    first_number: int = 1  # Nummer der ersten bearbeiteten Seite für {seite}
    bates_prefix: str = ""
    bates_suffix: str = ""
    bates_start: int = 1
    bates_digits: int = 6
    date: _dt.date | None = None

    def is_empty(self) -> bool:
        return not any(t.strip() for t in self.texts.values())


def render_template(
    template: str, *, number: int, total: int, filename: str, bates: str, date: _dt.date
) -> str:
    return (
        template.replace("{seite}", str(number))
        .replace("{seiten}", str(total))
        .replace("{datum}", date.strftime("%d.%m.%Y"))
        .replace("{datei}", filename)
        .replace("{bates}", bates)
    )


def bates_number(spec: HeaderFooter, index: int) -> str:
    return f"{spec.bates_prefix}{spec.bates_start + index:0{max(1, spec.bates_digits)}d}" + (
        spec.bates_suffix
    )


def apply_header_footer(
    doc: pymupdf.Document, spec: HeaderFooter, pages: list[int], filename: str = ""
) -> int:
    """Schreibt Kopf-/Fusszeilen als echten Text auf die Seiten. Gibt die Anzahl zurück."""
    if spec.is_empty():
        raise FuchsError("Bitte mindestens einen Text für Kopf- oder Fusszeile eingeben.")
    font: FontChoice = new_text_font(spec.family)
    fnt = font.font
    size = spec.fontsize
    margin = spec.margin_mm * MM
    total = doc.page_count
    date = spec.date or _dt.date.today()
    selected = sorted(set(pages))
    if not selected:
        raise FuchsError("Keine Seiten ausgewählt.")
    first = selected[0]
    for n, pno in enumerate(selected):
        page = doc[pno]
        vis = page.rect
        for pos, template in spec.texts.items():
            if not template.strip():
                continue
            # {seite}: echte Seitenposition, verschoben so dass die erste Seite first_number hat
            text = render_template(
                template,
                number=spec.first_number + pno - first,
                total=total,
                filename=filename,
                bates=bates_number(spec, n),
                date=date,
            )
            lines = text.split("\n")
            width = max(fnt.text_length(ln, size) for ln in lines)
            lh = size * 1.2
            height = (len(lines) - 1) * lh + (fnt.ascender - fnt.descender) * size
            vert, horiz = pos.split("_")
            if horiz == "left":
                x = margin
            elif horiz == "right":
                x = vis.width - margin - width
            else:
                x = (vis.width - width) / 2
            y = margin if vert == "top" else vis.height - margin - height
            baseline = pymupdf.Point(x, y + fnt.ascender * size) * page.derotation_matrix
            align = {"left": "left", "center": "center", "right": "right"}[horiz]
            write_text(
                page,
                lines,
                (baseline.x, baseline.y),
                fnt,
                size,
                spec.color,
                angle=page.rotation,
                line_height=lh,
                align=align,
                width=width,
            )
    return len(selected)


# ---- Wasserzeichen -----------------------------------------------------------------


@dataclass
class Watermark:
    text: str = ""
    image: str = ""  # Pfad; wenn gesetzt, wird statt Text ein Bild verwendet
    fontsize: float = 60.0
    color: tuple[float, float, float] = (0.75, 0.1, 0.1)
    opacity: float = 0.25
    angle: float = 45.0  # Grad gegen den Uhrzeigersinn
    behind: bool = False  # hinter den Seiteninhalt legen
    family: str = "arial"
    bold: bool = True
    image_scale: float = 0.5  # Bildbreite relativ zur Seitenbreite


def _faded(pix: pymupdf.Pixmap, opacity: float) -> pymupdf.Pixmap:
    """Kopie mit um ``opacity`` abgeschwächter Deckkraft (vorhandene Transparenz bleibt).

    MuPDF speichert Pixmaps mit Alphakanal vormultipliziert; deshalb werden Farbe und Alpha
    gemeinsam skaliert."""
    if pix.alpha == 0:
        pix = pymupdf.Pixmap(pix, 1)
    table = bytes(round(v * opacity) for v in range(256))
    samples = bytes(pix.samples).translate(table)
    return pymupdf.Pixmap(pix.colorspace, pix.width, pix.height, samples, True)


def apply_watermark(doc: pymupdf.Document, wm: Watermark, pages: list[int]) -> int:
    if not wm.text.strip() and not wm.image:
        raise FuchsError("Bitte einen Text oder ein Bild für das Wasserzeichen angeben.")
    opacity = min(1.0, max(0.05, wm.opacity))
    if wm.image:
        pix = _faded(load_pixmap(wm.image), opacity)
        for pno in sorted(set(pages)):
            page = doc[pno]
            vis = page.rect
            w = vis.width * wm.image_scale
            h = w * pix.height / max(1, pix.width)
            r = pymupdf.Rect(
                (vis.width - w) / 2, (vis.height - h) / 2, (vis.width + w) / 2, (vis.height + h) / 2
            )
            insert_image(page, r, pix, keep_proportion=False, overlay=not wm.behind)
        return len(set(pages))
    fnt = new_text_font(wm.family, bold=wm.bold).font
    lines = wm.text.strip().split("\n")
    size = wm.fontsize
    lh = size * 1.15
    width = max(fnt.text_length(ln, size) for ln in lines)
    block_h = (len(lines) - 1) * lh
    for pno in sorted(set(pages)):
        page = doc[pno]
        vis = page.rect
        center = pymupdf.Point(vis.width / 2, vis.height / 2)
        # Text so setzen, dass seine Mitte im Seitenzentrum liegt, dann um das Zentrum drehen
        cap = fnt.ascender * size * 0.7
        start_vis = pymupdf.Point(center.x - width / 2, center.y - block_h / 2 + cap / 2)
        total_angle = (page.rotation + wm.angle) % 360
        c_unrot = center * page.derotation_matrix
        # Versatz Zentrum→Start im Textraum, gedreht wie der Text. Die Drehung von write_text
        # wirkt im PDF-Raum (y nach oben), in Seitenkoordinaten (y nach unten) also mit -Winkel.
        offset = pymupdf.Point(start_vis.x - center.x, start_vis.y - center.y) * pymupdf.Matrix(
            -total_angle
        )
        sx, sy = c_unrot.x + offset.x, c_unrot.y + offset.y
        write_text(
            page,
            lines,
            (sx, sy),
            fnt,
            size,
            wm.color,
            angle=total_angle,
            line_height=lh,
            align="center",
            width=width,
            opacity=opacity,
            overlay=not wm.behind,
        )
    return len(set(pages))
