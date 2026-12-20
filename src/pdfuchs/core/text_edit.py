"""Text direkt im Seiteninhalt hinzufügen und bestehenden Text bearbeiten.

So funktioniert das Bearbeiten:
1. Der Absatz (MuPDF-Textblock) wird mit Schrift, Grösse, Farbe und Ausrichtung gelesen.
2. Seine Zeichen werden per Redaction entfernt; nur Text, Bilder und Linien bleiben unberührt.
3. Der neue Text wird mit einer passenden Schrift an derselben Stelle neu gesetzt und im
   Absatz umbrochen.

Grenzen (werden in der Oberfläche angezeigt):
- Eingebettete PDF-Schriften sind fast immer Teilmengen ohne Zeichentabelle und lassen sich nicht
  wiederverwenden. PDFuchs nimmt die gleichnamige Windows-Schrift oder eine ähnliche Ersatzschrift.
- Gemischte Formatierung innerhalb eines Absatzes (z. B. ein fettes Wort) wird vereinheitlicht.
- Wird der Absatz länger, verschiebt sich nachfolgender Inhalt nicht.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import FuchsError

FLAG_ITALIC = 2
FLAG_SERIF = 4
FLAG_MONO = 8
FLAG_BOLD = 16

# Familie → Dateien (normal, fett, kursiv, fett-kursiv) im Windows-Schriftordner
SYSTEM_FAMILIES: dict[str, tuple[str, tuple[str | None, str | None, str | None, str | None]]] = {
    "arial": ("Arial", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
    "helvetica": ("Arial", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
    "timesnewroman": ("Times New Roman", ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf")),
    "times": ("Times New Roman", ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf")),
    "couriernew": ("Courier New", ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf")),
    "courier": ("Courier New", ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf")),
    "calibri": ("Calibri", ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf")),
    "cambria": ("Cambria", ("cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf")),
    "verdana": ("Verdana", ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf")),
    "tahoma": ("Tahoma", ("tahoma.ttf", "tahomabd.ttf", None, None)),
    "georgia": ("Georgia", ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf")),
    "segoeui": ("Segoe UI", ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf")),
    "trebuchet": ("Trebuchet MS", ("trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf")),
    "consolas": ("Consolas", ("consola.ttf", "consolab.ttf", "consolai.ttf", "consolaz.ttf")),
    "garamond": ("Garamond", ("GARA.TTF", "GARABD.TTF", "GARAIT.TTF", None)),
    "palatino": ("Palatino Linotype", ("pala.ttf", "palab.ttf", "palai.ttf", "palabi.ttf")),
    "bookantiqua": ("Book Antiqua", ("BKANT.TTF", "ANTQUAB.TTF", "ANTQUAI.TTF", "ANTQUABI.TTF")),
    "centurygothic": (
        "Century Gothic",
        ("GOTHIC.TTF", "GOTHICB.TTF", "GOTHICI.TTF", "GOTHICBI.TTF"),
    ),
    "lucidaconsole": ("Lucida Console", ("lucon.ttf", None, None, None)),
    "comicsans": ("Comic Sans MS", ("comic.ttf", "comicbd.ttf", "comici.ttf", "comicz.ttf")),
}
# Eingebaute Schriften (immer vorhanden): normal, fett, kursiv, fett-kursiv
BASE14 = {
    "sans": ("Helvetica", ("helv", "hebo", "heit", "hebi")),
    "serif": ("Times", ("tiro", "tibo", "tiit", "tibi")),
    "mono": ("Courier", ("cour", "cobo", "coit", "cobi")),
}
# Für neue Texte angebotene Familien (Reihenfolge = Auswahl in der Oberfläche)
NEW_TEXT_FAMILIES = [
    "arial",
    "timesnewroman",
    "couriernew",
    "calibri",
    "segoeui",
    "verdana",
    "georgia",
    "cambria",
]
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_BASE14_NAMES = {
    "Helvetica",
    "Helvetica-Bold",
    "Helvetica-Oblique",
    "Helvetica-BoldOblique",
    "Times-Roman",
    "Times-Bold",
    "Times-Italic",
    "Times-BoldItalic",
    "Courier",
    "Courier-Bold",
    "Courier-Oblique",
    "Courier-BoldOblique",
}


def font_dirs() -> list[Path]:
    dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    return dirs


@lru_cache(maxsize=256)
def _find_font_file(filename: str) -> str | None:
    for d in font_dirs():
        p = d / filename
        if p.is_file():
            return str(p)
        # Gross-/Kleinschreibung kann abweichen
        if d.is_dir():
            low = filename.lower()
            for q in d.iterdir():
                if q.name.lower() == low:
                    return str(q)
    return None


@lru_cache(maxsize=64)
def _load_font(key: str) -> pymupdf.Font:
    """``key`` ist entweder ein Dateipfad oder ein Base-14-Kürzel."""
    if len(key) <= 4 and "." not in key:
        return pymupdf.Font(key)
    return pymupdf.Font(fontfile=key)


@dataclass(frozen=True)
class FontChoice:
    key: str  # Dateipfad oder Base-14-Kürzel
    display: str  # z. B. "Arial fett"
    exact: bool  # True: gleiche Familie wie im Original
    original: str = ""

    @property
    def font(self) -> pymupdf.Font:
        return _load_font(self.key)

    @property
    def note(self) -> str:
        if self.exact or not self.original:
            return f"Schrift: {self.display}"
        return f"Schrift: {self.display} (Ersatz für „{self.original}“)"


def _style_index(bold: bool, italic: bool) -> int:
    return (1 if bold else 0) + (2 if italic else 0)


def _style_suffix(bold: bool, italic: bool) -> str:
    return {0: "", 1: " fett", 2: " kursiv", 3: " fett kursiv"}[_style_index(bold, italic)]


def normalize_font_name(name: str) -> tuple[str, bool, bool]:
    """'ABCDEF+TimesNewRomanPS-BoldItalicMT' → ('timesnewroman', fett, kursiv)."""
    n = _SUBSET.sub("", name or "").lower()
    bold = any(t in n for t in ("bold", "black", "heavy", "semibold", "demi")) or bool(
        re.search(r"[-,]bd\b", n)
    )
    italic = "italic" in n or "oblique" in n or bool(re.search(r"[-,](it|bi)\b", n))
    n = re.sub(r"[^a-z]", "", n)
    changed = True
    while changed:
        changed = False
        for token in (
            "psmt",
            "mt",
            "ps",
            "regular",
            "bolditalic",
            "boldoblique",
            "bold",
            "italic",
            "oblique",
            "semibold",
            "black",
            "light",
            "medium",
            "narrow",
            "condensed",
        ):
            if n.endswith(token) and len(n) > len(token) + 2:
                n = n[: -len(token)]
                changed = True
    return n, bold, italic


def system_font(family: str, bold: bool = False, italic: bool = False) -> FontChoice | None:
    entry = SYSTEM_FAMILIES.get(family)
    if not entry:
        return None
    display, files = entry
    order = [_style_index(bold, italic), _style_index(bold, False), 0]
    for idx in order:
        fname = files[idx]
        path = _find_font_file(fname) if fname else None
        if path:
            b, i = bool(idx & 1), bool(idx & 2)
            return FontChoice(path, display + _style_suffix(b, i), True)
    return None


def base14_font(kind: str, bold: bool = False, italic: bool = False) -> FontChoice:
    display, keys = BASE14[kind]
    return FontChoice(
        keys[_style_index(bold, italic)], display + _style_suffix(bold, italic), False
    )


def resolve_font(original: str, flags: int = 0) -> FontChoice:
    """Möglichst gleiche Schrift für einen Text in ``original`` finden."""
    norm, bold, italic = normalize_font_name(original)
    bold = bold or bool(flags & FLAG_BOLD)
    italic = italic or bool(flags & FLAG_ITALIC)
    clean = _SUBSET.sub("", original or "")
    for fam in sorted(SYSTEM_FAMILIES, key=len, reverse=True):
        if norm.startswith(fam):
            choice = system_font(fam, bold, italic)
            if choice:
                return FontChoice(choice.key, choice.display, True, clean)
    if flags & FLAG_MONO or "mono" in norm or "cour" in norm:
        kind, fam = "mono", "couriernew"
    elif flags & FLAG_SERIF or ("serif" in norm and "sans" not in norm):
        kind, fam = "serif", "timesnewroman"
    else:
        kind, fam = "sans", "arial"
    choice = system_font(fam, bold, italic) or base14_font(kind, bold, italic)
    return FontChoice(choice.key, choice.display, False, clean)


def new_text_font(family: str, bold: bool = False, italic: bool = False) -> FontChoice:
    """Schrift für neuen Text; fällt ohne Windows-Schriften auf die eingebauten zurück."""
    choice = system_font(family, bold, italic)
    if choice:
        return choice
    kind = {
        "timesnewroman": "serif",
        "georgia": "serif",
        "cambria": "serif",
        "couriernew": "mono",
    }.get(family, "sans")
    return base14_font(kind, bold, italic)


def font_family_key(choice: FontChoice) -> tuple[str, bool, bool]:
    """(Familienschlüssel, fett, kursiv) einer Schriftwahl, z. B. für die Auswahl im Panel.
    Unbekannte Originalschriften liefern 'orig:<Name>'."""
    display = choice.display
    bold = " fett" in display
    italic = " kursiv" in display
    base = display.replace(" fett", "").replace(" kursiv", "")
    for key, (name, _files) in SYSTEM_FAMILIES.items():
        if name == base and key in NEW_TEXT_FAMILIES:
            return key, bold, italic
    base14 = {"Helvetica": "arial", "Times": "timesnewroman", "Courier": "couriernew"}
    if base in base14:
        return base14[base], bold, italic
    return f"orig:{base}", bold, italic


def available_new_text_families() -> list[tuple[str, str]]:
    """(Schlüssel, Anzeigename) der Familien, die sich auf diesem Rechner verwenden lassen."""
    out = []
    for fam in NEW_TEXT_FAMILIES:
        display = SYSTEM_FAMILIES[fam][0]
        if system_font(fam) or fam in ("arial", "timesnewroman", "couriernew"):
            out.append((fam, display))
    return out


# ---- Textblöcke lesen --------------------------------------------------------------


@dataclass
class TextLine:
    text: str
    origin: tuple[float, float]  # Grundlinie, unrotierte Seitenkoordinaten
    bbox: tuple[float, float, float, float]
    char_boxes: list[tuple[float, float, float, float]]
    all_boxes: list[tuple[float, float, float, float]] = field(default_factory=list)


@dataclass
class TextBlock:
    page: int
    bbox: tuple[float, float, float, float]
    lines: list[TextLine]
    font: str
    size: float
    color: tuple[float, float, float]
    flags: int
    direction: tuple[float, float]
    mixed: bool = False  # verschiedene Schriften/Grössen/Farben im Block
    align: str = "left"
    paragraph: bool = False  # Zeilen gehören zu einem umbrochenen Absatz
    fonts: set[str] = field(default_factory=set)

    @property
    def angle(self) -> float:
        """Drehung des Textes in Grad (gegen den Uhrzeigersinn, PDF-Konvention)."""
        dx, dy = self.direction
        return round(math.degrees(math.atan2(-dy, dx)), 3) % 360

    @property
    def line_height(self) -> float:
        if len(self.lines) >= 2:
            steps = [
                _dist(a.origin, b.origin) for a, b in zip(self.lines, self.lines[1:], strict=False)
            ]
            steps = [s for s in steps if s > 0.5]
            if steps:
                steps.sort()
                return steps[len(steps) // 2]
        return self.size * 1.2

    @property
    def text(self) -> str:
        """Text zum Bearbeiten: umbrochene Absätze als eine Zeile, sonst Zeile für Zeile."""
        if not self.paragraph:
            return "\n".join(ln.text for ln in self.lines)
        out = ""
        for ln in self.lines:
            t = ln.text.strip()
            if not out:
                out = t
            elif out.endswith("-") and len(out) > 1 and out[-2].isalpha() and t[:1].islower():
                out = out[:-1] + t  # Silbentrennung zurücknehmen
            else:
                out += " " + t
        return out

    def font_choice(self) -> FontChoice:
        return resolve_font(self.font, self.flags)


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _rgb(color: int) -> tuple[float, float, float]:
    return (((color >> 16) & 255) / 255, ((color >> 8) & 255) / 255, (color & 255) / 255)


def _to_text_space(block_angle: float, pt: tuple[float, float]) -> tuple[float, float]:
    """Punkt in ein Koordinatensystem drehen, in dem der Text waagrecht läuft."""
    a = math.radians(block_angle)
    x, y = pt
    return (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))


def text_blocks(page: pymupdf.Page) -> list[TextBlock]:
    raw = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    blocks: list[TextBlock] = []
    for b in raw["blocks"]:
        if b.get("type") != 0:
            continue
        lines: list[TextLine] = []
        spans_info: list[dict] = []
        direction = None
        for ln in b["lines"]:
            text = ""
            boxes = []
            all_boxes = []
            origin = None
            for sp in ln["spans"]:
                chars = sp.get("chars", [])
                text += "".join(c["c"] for c in chars).replace("\xa0", " ")
                boxes += [tuple(c["bbox"]) for c in chars if c["c"].strip()]
                all_boxes += [tuple(c["bbox"]) for c in chars]
                if origin is None and chars:
                    origin = tuple(chars[0]["origin"])
                if any(c["c"].strip() for c in chars):
                    spans_info.append(sp)
            if not text.strip() or origin is None:
                continue
            direction = direction or tuple(ln["dir"])
            lines.append(TextLine(text.rstrip(), origin, tuple(ln["bbox"]), boxes, all_boxes))
        if not lines or not spans_info:
            continue
        main = max(spans_info, key=lambda s: len(s.get("chars", [])))
        fonts = {s["font"] for s in spans_info}
        sizes = {round(s["size"], 1) for s in spans_info}
        colors = {s["color"] for s in spans_info}
        blk = TextBlock(
            page=page.number,
            bbox=tuple(b["bbox"]),
            lines=lines,
            font=main["font"],
            size=main["size"],
            color=_rgb(main["color"]),
            flags=main["flags"],
            direction=direction or (1.0, 0.0),
            mixed=len(fonts) > 1 or len(sizes) > 1 or len(colors) > 1,
            fonts=fonts,
        )
        _analyze_layout(blk)
        blocks.append(blk)
    return blocks


def _analyze_layout(blk: TextBlock) -> None:
    """Ausrichtung und Absatz-Eigenschaft aus den Zeilenpositionen schätzen."""
    if len(blk.lines) < 2:
        return
    ang = blk.angle
    starts, ends = [], []
    for ln in blk.lines:
        xs = [_to_text_space(ang, (c[0], c[1]))[0] for c in ln.char_boxes] + [
            _to_text_space(ang, (c[2], c[3]))[0] for c in ln.char_boxes
        ]
        if not xs:
            return
        starts.append(min(xs))
        ends.append(max(xs))
    tol = max(1.5, blk.size * 0.15)
    same_start = max(starts) - min(starts) <= tol
    same_end = max(ends) - min(ends) <= tol
    centers = [(a + b) / 2 for a, b in zip(starts, ends, strict=True)]
    if same_start:
        blk.align = "left"
    elif same_end:
        blk.align = "right"
    elif max(centers) - min(centers) <= tol:
        blk.align = "center"
    # Absatz: gleichmässiger Zeilenabstand und die Zeilen (ausser der letzten) füllen die Breite
    width = max(ends) - min(starts)
    full = [e - s >= width * 0.7 for s, e in zip(starts[:-1], ends[:-1], strict=True)]
    lh = blk.line_height
    regular = all(
        abs(_dist(a.origin, b.origin) - lh) <= lh * 0.25
        for a, b in zip(blk.lines, blk.lines[1:], strict=False)
    )
    blk.paragraph = regular and all(full) and lh <= blk.size * 2.2


def block_at(
    page: pymupdf.Page, point: tuple[float, float], tolerance: float = 2.0
) -> TextBlock | None:
    """Textblock an einem Punkt (unrotierte Koordinaten)."""
    p = pymupdf.Point(point)
    best = None
    for blk in text_blocks(page):
        r = pymupdf.Rect(blk.bbox) + (-tolerance, -tolerance, tolerance, tolerance)
        if r.contains(p):
            area = r.width * r.height
            if best is None or area < best[0]:
                best = (area, blk)
    return best[1] if best else None


# ---- Text setzen -------------------------------------------------------------------


def wrap_text(text: str, font: pymupdf.Font, size: float, width: float | None) -> list[str]:
    """Absätze (durch \\n getrennt) auf ``width`` umbrechen; None = nicht umbrechen."""
    lines: list[str] = []
    for para in text.split("\n"):
        if width is None or width <= 0:
            lines.append(para)
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            trial = w if not cur else cur + " " + w
            if cur and font.text_length(trial, size) > width:
                lines.append(cur)
                cur = w
            else:
                cur = trial
            # einzelnes Wort länger als die Breite: hart trennen
            while font.text_length(cur, size) > width and len(cur) > 1:
                cut = len(cur)
                while cut > 1 and font.text_length(cur[:cut], size) > width:
                    cut -= 1
                lines.append(cur[:cut])
                cur = cur[cut:]
        lines.append(cur)
    return lines


def write_text(
    page: pymupdf.Page,
    lines: list[str],
    origin: tuple[float, float],
    font: pymupdf.Font,
    size: float,
    color: tuple[float, float, float] = (0, 0, 0),
    angle: float = 0.0,
    line_height: float | None = None,
    align: str = "left",
    width: float | None = None,
    opacity: float = 1.0,
    overlay: bool = True,
) -> pymupdf.Rect:
    """Zeilen ab ``origin`` (erste Grundlinie, unrotiert) in Richtung ``angle`` setzen.

    Wörter werden einzeln gesetzt, damit Leerzeichen beim Extrahieren echte Leerzeichen
    bleiben (manche Schriften würden sonst geschützte Leerzeichen liefern)."""
    lh = line_height or size * 1.2
    o = pymupdf.Point(origin)
    # TextWriter erwartet das sichtbare Seitenrechteck (sonst Versatz auf gedrehten Seiten)
    tw = pymupdf.TextWriter(page.rect)
    space = font.text_length(" ", size)
    max_w = 0.0
    for i, line in enumerate(lines):
        y = i * lh
        total = font.text_length(line, size)
        max_w = max(max_w, total)
        if align == "center" and width:
            x = (width - total) / 2
        elif align == "right" and width:
            x = width - total
        else:
            x = 0.0
        for j, word in enumerate(line.split(" ")):
            if j:
                x += space
            if word:
                tw.append(o + (x, y), word, font=font, fontsize=size)
                x += font.text_length(word, size)
    if not tw.text_rect.is_empty:
        morph = (o, pymupdf.Matrix(angle)) if angle % 360 else None
        tw.write_text(page, color=color, opacity=opacity, overlay=overlay, morph=morph)
        if font.name not in _BASE14_NAMES:
            fix_tounicode(page, font)
    asc = font.ascender * size
    desc = -font.descender * size
    w = width if width and align != "left" else max_w
    return pymupdf.Rect(o.x, o.y - asc, o.x + w, o.y + (len(lines) - 1) * lh + desc)


# Zeichen, die MuPDF beim Einbetten von TrueType-Schriften fälschlich für gemeinsam genutzte
# Glyphen einträgt (Leerzeichen → geschütztes Leerzeichen, Bindestrich → weiches Trennzeichen)
_BAD_UNICODE = {0x0020: {0x00A0}, 0x002D: {0x00AD, 0x2010, 0x2011}}
_BFCHAR = re.compile(rb"<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]{4})>")


def fix_tounicode(page: pymupdf.Page, font: pymupdf.Font) -> int:
    """Korrigiert die ToUnicode-Tabelle der auf ``page`` verwendeten Kopien von ``font``, damit
    Suche und Kopieren normale Leerzeichen und Bindestriche liefern. Gibt die Anzahl der
    korrigierten Einträge zurück."""
    targets = {}
    for good, bad in _BAD_UNICODE.items():
        gid = font.has_glyph(good)
        if gid:
            targets[gid] = (good, bad)
    if not targets:
        return 0
    doc = page.parent
    fixed = 0
    name = font.name
    for f in page.get_fonts(full=True):
        xref, basename = f[0], _SUBSET.sub("", f[3] or "")
        if basename != name or f[2] != "Type0":
            continue
        tu = doc.xref_get_key(xref, "ToUnicode")
        if tu[0] != "xref":
            continue
        txref = int(tu[1].split()[0])
        data = doc.xref_stream(txref)
        changed = 0

        def repl(m: re.Match, _targets=targets) -> bytes:
            nonlocal changed
            gid = int(m.group(1), 16)
            uni = int(m.group(2), 16)
            t = _targets.get(gid)
            if t and uni in t[1]:
                changed += 1
                return b"<" + m.group(1) + b"> <" + f"{t[0]:04x}".encode() + b">"
            return m.group(0)

        new = _BFCHAR.sub(repl, data)
        if changed:
            doc.update_stream(txref, new)
            fixed += changed
    return fixed


@dataclass
class EditResult:
    font: FontChoice
    lines: int
    overflow: bool  # neuer Text ist länger als der alte Block


def apply_own_redactions(page: pymupdf.Page, rects, **kwargs) -> None:
    """Nur die eigenen Redactions anwenden; bereits vorhandene (vom Nutzer markierte, noch
    nicht angewendete) Schwärzungen bleiben unverändert erhalten."""
    pending = []
    for a in list(page.annots(types=[pymupdf.PDF_ANNOT_REDACT])):
        info = {
            "rect": pymupdf.Rect(a.rect),
            "vertices": a.vertices,
            "info": a.info,
            "fill": a.colors.get("fill"),
            "stroke": a.colors.get("stroke"),
        }
        pending.append(info)
        page.delete_annot(a)
    for r in rects:
        page.add_redact_annot(r, fill=False, cross_out=False)
    page.apply_redactions(**kwargs)
    for info in pending:
        quads = None
        v = info["vertices"]
        if v and len(v) >= 4:
            quads = [pymupdf.Quad(v[i : i + 4]) for i in range(0, len(v) - 3, 4)]
        annot = page.add_redact_annot(
            quads[0] if quads and len(quads) == 1 else info["rect"],
            fill=info["fill"] or False,
            cross_out=False,
        )
        if info["stroke"]:
            annot.set_colors(stroke=info["stroke"])
        annot.set_info(info["info"])
        annot.update()


def _redact_block(page: pymupdf.Page, blk: TextBlock) -> None:
    """Nur die Zeichen des Blocks entfernen: je Zeichen ein verkleinertes Rechteck."""
    rects = []
    for ln in blk.lines:
        for x0, y0, x1, y1 in ln.all_boxes or ln.char_boxes:
            w, h = x1 - x0, y1 - y0
            r = pymupdf.Rect(x0 + w * 0.3, y0 + h * 0.3, x1 - w * 0.3, y1 - h * 0.3)
            if r.is_empty:
                r = pymupdf.Rect(x0, y0, x1, y1)
            rects.append(r)
    apply_own_redactions(
        page,
        rects,
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )


def _block_width(blk: TextBlock) -> tuple[float, float]:
    """(Startversatz, Breite) des Blocks in Textrichtung relativ zur ersten Grundlinie."""
    ang = blk.angle
    o = _to_text_space(ang, blk.lines[0].origin)
    xs = []
    for ln in blk.lines:
        for c in ln.char_boxes:
            xs.append(_to_text_space(ang, (c[0], c[1]))[0])
            xs.append(_to_text_space(ang, (c[2], c[3]))[0])
    if not xs:
        return 0.0, 0.0
    return min(xs) - o[0], max(xs) - min(xs)


def edit_block(
    page: pymupdf.Page,
    blk: TextBlock,
    new_text: str,
    font: FontChoice | None = None,
    size: float | None = None,
    color: tuple[float, float, float] | None = None,
) -> EditResult:
    """Ersetzt den Text eines Blocks. Leerer Text löscht den Block."""
    choice = font or blk.font_choice()
    size = size or blk.size
    color = blk.color if color is None else color
    # Inhalt vor dem Entfernen festhalten
    first = blk.lines[0]
    start_off, width = _block_width(blk)
    _redact_block(page, blk)
    text = new_text.replace("\r\n", "\n").rstrip("\n")
    if not text.strip():
        return EditResult(choice, 0, False)
    fnt = choice.font
    page_w = page.rect.width if blk.angle in (0, 180) else page.rect.height
    if blk.paragraph or len(blk.lines) >= 2:
        wrap_w = max(width, size * 4)
    else:
        # Einzelzeile: nur umbrechen, wenn sie über den Seitenrand hinausliefe
        wrap_w = max(width, page_w - abs(_to_text_space(blk.angle, first.origin)[0]) - 18)
    lines = wrap_text(text, fnt, size, wrap_w)
    # Ausrichtung relativ zum Blockanfang: Ursprung auf den linken Rand des Blocks setzen
    ang = blk.angle
    o = _to_text_space(ang, first.origin)
    a = math.radians(-ang)
    start_x = o[0] + start_off
    ox = start_x * math.cos(a) - o[1] * math.sin(a)
    oy = start_x * math.sin(a) + o[1] * math.cos(a)
    write_text(
        page,
        lines,
        (ox, oy),
        fnt,
        size,
        color,
        ang,
        blk.line_height,
        blk.align,
        width if blk.align != "left" else None,
    )
    return EditResult(choice, len(lines), len(lines) > len(blk.lines))


def add_text(
    page: pymupdf.Page,
    top_left_visual: tuple[float, float],
    text: str,
    font: FontChoice,
    size: float,
    color: tuple[float, float, float] = (0, 0, 0),
    width: float | None = None,
    align: str = "left",
    line_height: float | None = None,
) -> pymupdf.Rect:
    """Neuen Text in den Seiteninhalt schreiben. Position = linke obere Ecke, so wie der Text
    auf der (evtl. gedrehten) Seite sichtbar ist. Gibt den sichtbaren Bereich zurück."""
    text = text.replace("\r\n", "\n").rstrip("\n")
    if not text.strip():
        raise FuchsError("Der Text ist leer.")
    fnt = font.font
    lines = wrap_text(text, fnt, size, width)
    x, y = top_left_visual
    baseline_vis = pymupdf.Point(x, y + fnt.ascender * size)
    origin = baseline_vis * page.derotation_matrix
    rect = write_text(
        page,
        lines,
        (origin.x, origin.y),
        fnt,
        size,
        color,
        angle=page.rotation,
        line_height=line_height,
        align=align,
        width=width,
    )
    h = rect.height
    w = rect.width
    return pymupdf.Rect(x, y, x + w, y + h)
