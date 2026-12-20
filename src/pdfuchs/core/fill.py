"""Ausfüllbare Stellen in „flachen“ PDFs erkennen (Kästchen, Linien, Tabellenzellen,
Unterstrich-Reihen, Ankreuzfelder) und dort echte Formularfelder mit dem Wert anlegen.

Erkannt wird aus der Seitengrafik (Rechtecke und Linien) und dem Text: ein Bereich gilt
als ausfüllbar, wenn er leer ist oder nur eine Beschriftung (z. B. „Name:“) am Rand hat.
Alle Koordinaten sind unrotierte Seitenkoordinaten (wie bei PyMuPDF üblich)."""

from __future__ import annotations

from dataclasses import dataclass

import pymupdf

from pdfuchs.core import forms

Rect = tuple[float, float, float, float]

MAX_PATHS = 6000  # Seiten mit mehr Grafik (Pläne, Karten) werden nicht untersucht
MIN_W = 10.0
MIN_H = 7.0
LINE_MIN = 30.0
SNAP = 1.6  # Toleranz für „gleiche“ Koordinate


@dataclass(frozen=True)
class FillArea:
    page: int
    rect: Rect
    kind: str  # "text" | "multiline" | "checkbox" | "comb"
    cells: int = 1  # Anzahl Kästchen bei "comb"
    source: str = "box"  # "box" | "line" | "underscore" | "shade"

    @property
    def width(self) -> float:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> float:
        return self.rect[3] - self.rect[1]

    def contains(self, pt: tuple[float, float], pad: float = 0.0) -> bool:
        x0, y0, x1, y1 = self.rect
        return x0 - pad <= pt[0] <= x1 + pad and y0 - pad <= pt[1] <= y1 + pad


def font_size_for(area: FillArea) -> float:
    """Schriftgrösse, die in den Bereich passt (ein- oder mehrzeilig)."""
    if area.kind == "multiline":
        return 10.0
    if area.kind == "comb":
        cell = area.width / max(1, area.cells)
        return round(max(6.0, min(12.0, area.height * 0.62, cell * 0.9)), 1)
    return round(max(6.0, min(11.0, area.height * 0.62)), 1)


# ---- Grafik in Segmente zerlegen ------------------------------------------------------


@dataclass
class _Seg:
    pos: float  # y bei horizontal, x bei vertikal
    a: float  # Beginn (x bzw. y)
    b: float  # Ende
    used: bool = False


def _segments(page: pymupdf.Page):
    """Horizontale/vertikale Kanten aus Linien und Rechtecken, dazu helle Flächen
    (hinterlegte Eingabefelder ohne Rahmen)."""
    hs: list[_Seg] = []
    vs: list[_Seg] = []
    shades: list[Rect] = []
    try:
        paths = page.get_drawings()
    except Exception:
        return hs, vs, shades
    if len(paths) > MAX_PATHS:
        return hs, vs, shades
    pw, ph = page.rect.width, page.rect.height

    def add_rect(r: pymupdf.Rect, stroked: bool, fill) -> None:
        if r.width < 0.5 and r.height < 0.5:
            return
        if r.height <= 2.2 and r.width >= 4:  # dünne Fläche = Linie (so zeichnet z. B. Word)
            hs.append(_Seg((r.y0 + r.y1) / 2, r.x0, r.x1))
            return
        if r.width <= 2.2 and r.height >= 4:
            vs.append(_Seg((r.x0 + r.x1) / 2, r.y0, r.y1))
            return
        if fill is not None and not _light(fill):
            return  # farbige Fläche: Grafik, kein Eingabefeld
        if stroked:
            hs.extend([_Seg(r.y0, r.x0, r.x1), _Seg(r.y1, r.x0, r.x1)])
            vs.extend([_Seg(r.x0, r.y0, r.y1), _Seg(r.x1, r.y0, r.y1)])
        elif (
            fill is not None
            and r.width < pw * 0.9
            and r.height < ph * 0.5
            and min(fill[:3]) < 0.995
        ):
            shades.append((r.x0, r.y0, r.x1, r.y1))  # helle, aber sichtbare Hinterlegung

    for p in paths:
        stroked = p.get("color") is not None and p.get("type") in ("s", "fs")
        fill = p.get("fill") if p.get("type") in ("f", "fs") else None
        for it in p.get("items", []):
            op = it[0]
            if op == "re":
                add_rect(pymupdf.Rect(it[1]), stroked, fill)
            elif op == "qu":
                q = it[1]
                if q.is_rectangular:
                    add_rect(q.rect, stroked, fill)
            elif op == "l" and stroked:
                p1, p2 = it[1], it[2]
                if abs(p1.y - p2.y) <= 0.6 and abs(p1.x - p2.x) >= 4:
                    hs.append(_Seg((p1.y + p2.y) / 2, min(p1.x, p2.x), max(p1.x, p2.x)))
                elif abs(p1.x - p2.x) <= 0.6 and abs(p1.y - p2.y) >= 4:
                    vs.append(_Seg((p1.x + p2.x) / 2, min(p1.y, p2.y), max(p1.y, p2.y)))
    return _merge(hs), _merge(vs), shades


def _light(fill) -> bool:
    """Weiss oder zart getönt (typische Hinterlegung von Eingabefeldern)."""
    r, g, b = (list(fill) + [0, 0, 0])[:3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return lum >= 0.8 and max(r, g, b) - min(r, g, b) <= 0.25


def _merge(segs: list[_Seg]) -> list[_Seg]:
    """Kollineare, sich berührende Segmente zusammenfassen."""
    segs = sorted(segs, key=lambda s: (round(s.pos / SNAP), s.a))
    out: list[_Seg] = []
    for s in segs:
        if out and abs(out[-1].pos - s.pos) <= SNAP / 2 and s.a <= out[-1].b + SNAP:
            out[-1].b = max(out[-1].b, s.b)
        else:
            out.append(_Seg(s.pos, s.a, s.b))
    return out


def _covers(segs: list[_Seg], pos: float, a: float, b: float) -> _Seg | None:
    for s in segs:
        if abs(s.pos - pos) <= SNAP and s.a <= a + SNAP and s.b >= b - SNAP:
            return s
    return None


def _cells(hs: list[_Seg], vs: list[_Seg]) -> list[Rect]:
    """Kleinste geschlossene Rechtecke aus horizontalen und vertikalen Kanten."""
    if len(hs) * len(vs) > 60000:
        return []
    out: list[Rect] = []
    vs_sorted = sorted(vs, key=lambda s: s.pos)
    for top in hs:
        for left in vs_sorted:
            if not (top.a - SNAP <= left.pos <= top.b + SNAP):
                continue
            if not (left.a <= top.pos + SNAP and left.b > top.pos + MIN_H / 2):
                continue
            # rechte Kante: nächste vertikale Linie, die oben anschliesst
            for right in vs_sorted:
                if right.pos <= left.pos + MIN_W / 2 or right.pos > top.b + SNAP:
                    continue
                if not (right.a <= top.pos + SNAP and right.b > top.pos + MIN_H / 2):
                    continue
                bottom_y = _bottom(hs, top.pos, left, right)
                if bottom_y is not None:
                    out.append((left.pos, top.pos, right.pos, bottom_y))
                    break
    return _dedupe(out)


def _bottom(hs: list[_Seg], y0: float, left: _Seg, right: _Seg) -> float | None:
    limit = min(left.b, right.b) + SNAP
    best = None
    for h in hs:
        if h.pos <= y0 + MIN_H / 2 or h.pos > limit:
            continue
        if h.a <= left.pos + SNAP and h.b >= right.pos - SNAP and (best is None or h.pos < best):
            best = h.pos
    return best


def _dedupe(rects: list[Rect]) -> list[Rect]:
    out: list[Rect] = []
    for r in sorted(rects, key=lambda r: (r[1], r[0])):
        if any(_iou(r, o) > 0.85 for o in out):
            continue
        out.append(r)
    return out


def _iou(a: Rect, b: Rect) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area


def _overlap(a: Rect, b: Rect) -> float:
    """Anteil von a, der von b bedeckt wird."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


# ---- Text -----------------------------------------------------------------------------


class _Word(tuple):
    """Wortrechteck (x0, y0, x1, y1) mit dem Wort als Attribut."""

    text: str


def _words(page: pymupdf.Page) -> list[_Word]:
    """Wortrechtecke ohne Unterstrich-Reihen (die sind selbst Eingabelinien)."""
    out = []
    for w in page.get_text("words"):
        text = w[4]
        if not text.strip("_.…"):
            continue
        word = _Word((w[0], w[1], w[2], w[3]))
        word.text = text
        out.append(word)
    return out


def _underscore_runs(page: pymupdf.Page) -> list[Rect]:
    """„Name: ________“ – Reihen aus mindestens 4 Unterstrichen (oder Punkten)."""
    runs: list[Rect] = []
    raw = page.get_text("rawdict", flags=0)
    for b in raw.get("blocks", []):
        for ln in b.get("lines", []):
            if tuple(ln.get("dir", (1, 0))) != (1.0, 0.0):
                continue
            for sp in ln.get("spans", []):
                chars = sp.get("chars", [])
                size = sp.get("size", 10)
                i = 0
                while i < len(chars):
                    if chars[i]["c"] in "_…":
                        j = i
                        while j + 1 < len(chars) and chars[j + 1]["c"] in "_…":
                            j += 1
                        dots = j - i + 1
                        if dots >= 4 or (chars[i]["c"] == "…" and dots >= 2):
                            base = chars[i]["origin"][1]
                            x0, x1 = chars[i]["bbox"][0], chars[j]["bbox"][2]
                            h = max(MIN_H + 2, min(16.0, size * 1.35))
                            runs.append((x0, base + 1.5 - h, x1, base + 1.5))
                        i = j + 1
                    else:
                        i += 1
    return runs


def _free_part(cell: Rect, words: list[_Word]) -> Rect | None:
    """Freier Teil einer Zelle: ganz leer, rechts neben „Beschriftung:“ oder unter einer
    Beschriftung am oberen Rand. None, wenn die Zelle schon Text enthält."""
    x0, y0, x1, y1 = cell
    inner = (x0 + 1.2, y0 + 1.2, x1 - 1.2, y1 - 1.2)
    inside = [w for w in words if _overlap(w, inner) > 0.5]
    if not inside:
        return inner
    tx0 = min(w[0] for w in inside)
    ty0 = min(w[1] for w in inside)
    tx1 = max(w[2] for w in inside)
    ty1 = max(w[3] for w in inside)
    # Beschriftung oben (z. B. kleine Überschrift „Name“), darunter Platz zum Schreiben
    if ty0 - y0 < (y1 - y0) * 0.45 and y1 - ty1 >= 13:
        return (x0 + 1.2, ty1 + 1.0, x1 - 1.2, y1 - 1.2)
    # Beschriftung „…:“ links, rechts frei (ohne Doppelpunkt eher eine Tabellen-Überschrift)
    last = max(inside, key=lambda w: w[2])
    if tx0 - x0 < (x1 - x0) * 0.4 and x1 - tx1 >= 40 and last.text.rstrip().endswith(":"):
        return (tx1 + 4, y0 + 1.2, x1 - 1.2, y1 - 1.2)
    return None


def _kind_for(r: Rect) -> str:
    w, h = r[2] - r[0], r[3] - r[1]
    if w <= 22 and h <= 22 and abs(w - h) <= max(2.0, 0.2 * w):
        return "checkbox"
    if h >= 34 and w >= 60:
        return "multiline"
    return "text"


# ---- Erkennung ------------------------------------------------------------------------


def detect_fill_areas(page: pymupdf.Page) -> list[FillArea]:
    """Alle ausfüllbaren Stellen der Seite in Lesereihenfolge."""
    pw, ph = page.rect.width, page.rect.height
    hs, vs, shades = _segments(page)
    words = _words(page)
    widgets = [tuple(w.rect) for w in page.widgets()]
    areas: list[FillArea] = []

    def taken(r: Rect) -> bool:
        if any(_overlap(r, w) > 0.3 for w in widgets):
            return True
        return any(_overlap(r, a.rect) > 0.5 or _overlap(a.rect, r) > 0.5 for a in areas)

    # 1) Kästchen und Tabellenzellen
    cells = [
        c
        for c in _cells(hs, vs)
        if c[2] - c[0] >= MIN_W - 4
        and c[3] - c[1] >= MIN_H
        and c[3] - c[1] <= 260
        and not (c[2] - c[0] > pw * 0.9 and c[3] - c[1] > ph * 0.3)
    ]
    # Rahmen, die andere Zellen umschliessen, sind keine Eingabefelder
    cells = [
        c
        for c in cells
        if not any(o is not c and _overlap(o, c) > 0.95 and _iou(o, c) < 0.85 for o in cells)
    ]
    # Linien, die Zellkanten sind, sind keine Schreiblinien
    for seg in hs:
        covered = sum(
            max(0.0, min(seg.b, c[2]) - max(seg.a, c[0]))
            for c in cells
            if abs(seg.pos - c[1]) <= SNAP or abs(seg.pos - c[3]) <= SNAP
        )
        seg.used = covered > 0.5 * (seg.b - seg.a)
    empty = []
    for c in cells:
        free = _free_part(c, words)
        if free is None or free[2] - free[0] < 6 or free[3] - free[1] < 6:
            continue
        empty.append((c, free, free == (c[0] + 1.2, c[1] + 1.2, c[2] - 1.2, c[3] - 1.2)))

    # Reihen gleich grosser, aneinanderstossender leerer Kästchen = Zeichenkästchen (Kamm)
    used: set[int] = set()
    by_row = sorted(range(len(empty)), key=lambda i: (round(empty[i][0][1]), empty[i][0][0]))
    i = 0
    while i < len(by_row):
        group = [by_row[i]]
        while i + 1 < len(by_row):
            a, b = empty[group[-1]][0], empty[by_row[i + 1]][0]
            same_row = abs(a[1] - b[1]) <= SNAP and abs(a[3] - b[3]) <= SNAP
            small = (b[2] - b[0]) <= 30 and abs((b[2] - b[0]) - (a[2] - a[0])) <= 2
            if same_row and small and 0 <= b[0] - a[2] <= 4 and empty[by_row[i + 1]][2]:
                group.append(by_row[i + 1])
                i += 1
            else:
                break
        i += 1
        if len(group) >= 3 and all(empty[g][2] for g in group):
            first, last = empty[group[0]][0], empty[group[-1]][0]
            r = (first[0], first[1], last[2], last[3])
            areas.append(FillArea(page.number, r, "comb", len(group), "box"))
            used.update(group)
    for idx, (c, free, whole) in enumerate(empty):
        if idx in used:
            continue
        kind = _kind_for(c) if whole else ("multiline" if free[3] - free[1] >= 34 else "text")
        r = c if kind == "checkbox" else free
        if kind != "checkbox" and (r[2] - r[0] < MIN_W or r[3] - r[1] < MIN_H):
            continue
        if not taken(r):
            areas.append(FillArea(page.number, r, kind, 1, "box"))

    # 2) Hinterlegte Felder ohne Rahmen
    for s in shades:
        if s[2] - s[0] < MIN_W or s[3] - s[1] < MIN_H or s[3] - s[1] > 200:
            continue
        free = _free_part(s, words)
        if free is not None and not taken(free):
            areas.append(FillArea(page.number, free, _kind_for(free), 1, "shade"))

    # 3) Schreiblinien (Linien, die keine Zellkante sind) und Unterstrich-Reihen
    lines = [s for s in hs if not s.used and s.b - s.a >= LINE_MIN]
    for s in lines:
        if not _is_input_line(s, words, lines, pw):
            continue  # Trennlinie, Kopf-/Fusszeilenstrich, Unterstreichung
        for r in _above_line(s, words, hs):
            if not taken(r):
                areas.append(FillArea(page.number, r, "text", 1, "line"))
    for r in _underscore_runs(page):
        if r[2] - r[0] >= 20 and not taken(r):
            areas.append(FillArea(page.number, r, "text", 1, "underscore"))

    areas.sort(key=lambda a: (round(a.rect[1] / 6), a.rect[0]))
    return areas


def _overlap_1d(a: _Seg, b: _Seg) -> float:
    inter = max(0.0, min(a.b, b.b) - max(a.a, b.a))
    return inter / max(1e-6, min(a.b - a.a, b.b - b.a))


def _is_input_line(s: _Seg, words: list[_Word], lines: list[_Seg], pw: float) -> bool:
    """Schreiblinie = Beschriftung links daneben/auf der Linie, Beschriftung direkt darunter
    (z. B. „Datum, Unterschrift“) oder mehrere Linien untereinander."""
    y = s.pos
    for w in words:
        same_row = w[3] > y - 14 and w[3] < y + 3
        if same_row and w[2] <= s.a + 2 and s.a - w[2] <= 110:
            return True  # „E-Mail ______“
        if same_row and w[0] <= s.a + 2 and w[2] > s.a + 2 and w[2] < s.b - LINE_MIN:
            return True  # Beschriftung steht am Anfang auf der Linie
    if s.b - s.a <= pw * 0.6:
        for w in words:
            if 0 <= w[1] - y <= 12 and w[0] < s.b and w[2] > s.a:
                return True  # Beschriftung unter der Linie
    stacked = [
        o
        for o in lines
        if o is not s and 10 <= abs(o.pos - s.pos) <= 40 and _overlap_1d(o, s) > 0.7
    ]
    return bool(stacked)


def _above_line(s: _Seg, words: list[_Word], hs: list[_Seg]) -> list[Rect]:
    """Schreibbereich über einer Linie; Wörter, die auf der Linie stehen (Beschriftung),
    werden ausgespart."""
    y = s.pos - 0.8
    # Abstand nach oben bis zum nächsten Hindernis (Text oder andere Linie)
    ceiling = y - 17.0
    for w in words:
        if w[2] > s.a and w[0] < s.b and w[3] <= y - 5 and w[3] > ceiling:
            ceiling = w[3] + 0.5
    for o in hs:
        if o is not s and o.pos < y - 4 and o.pos > ceiling and o.a < s.b and o.b > s.a:
            ceiling = o.pos + 0.8
    if y - ceiling < MIN_H + 1:
        return []
    on_line = sorted(
        (w for w in words if w[2] > s.a and w[0] < s.b and w[3] > y - 5 and w[1] < y),
        key=lambda w: w[0],
    )
    out: list[Rect] = []
    x = s.a
    for w in on_line:
        if w[0] - x >= LINE_MIN:
            out.append((x + 1, ceiling, w[0] - 3, y))
        x = max(x, w[2] + 3)
    if s.b - x >= LINE_MIN:
        out.append((x + 1, ceiling, s.b - 1, y))
    return out


# ---- Ausfüllen ------------------------------------------------------------------------


def _widget_base(kind_const: int, rect: Rect, name: str, fontsize: float) -> pymupdf.Widget:
    w = pymupdf.Widget()
    w.field_type = kind_const
    w.rect = pymupdf.Rect(rect)
    w.field_name = name
    w.border_width = 0
    w.border_color = None
    w.fill_color = None
    w.text_font = "Helv"
    w.text_fontsize = fontsize
    w.text_color = (0, 0, 0)
    return w


def text_rect(area: FillArea) -> Rect:
    """Feldrechteck für Text: etwas Luft links, damit die Schrift nicht am Rahmen klebt."""
    x0, y0, x1, y1 = area.rect
    if area.kind == "comb":
        return area.rect
    return (x0 + 1.5, y0, x1, y1)


def fill_text(page: pymupdf.Page, area: FillArea, value: str) -> int:
    """Legt an der Stelle ein Formularfeld mit dem Wert an; gibt dessen xref zurück."""
    value = value.replace("\r\n", "\n")
    if area.kind != "multiline":
        value = value.replace("\n", " ")
    if area.kind == "comb":
        value = value[: area.cells]
    name = forms.unique_name(page.parent, "text")
    w = _widget_base(pymupdf.PDF_WIDGET_TYPE_TEXT, text_rect(area), name, font_size_for(area))
    if area.kind == "multiline":
        w.field_flags = forms.FF_MULTILINE
    elif area.kind == "comb":
        w.field_flags = pymupdf.PDF_TX_FIELD_IS_COMB
        w.text_maxlen = area.cells
    w.field_value = value
    return page.add_widget(w).xref


def fill_checkbox(page: pymupdf.Page, area: FillArea, checked: bool = True) -> int:
    name = forms.unique_name(page.parent, "checkbox")
    w = _widget_base(pymupdf.PDF_WIDGET_TYPE_CHECKBOX, area.rect, name, 0)
    w.field_value = checked
    return page.add_widget(w).xref
