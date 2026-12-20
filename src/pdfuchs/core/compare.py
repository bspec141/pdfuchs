"""Zwei PDFs vergleichen: Textunterschiede wortweise finden und markieren."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field

import pymupdf

from pdfuchs.core.errors import FuchsError

REMOVED = (0.86, 0.16, 0.16)  # nur in A (entfernt)
ADDED = (0.13, 0.62, 0.26)  # nur in B (hinzugefügt)
CHANGED = (0.95, 0.6, 0.1)


@dataclass
class Word:
    text: str
    page: int
    rect: pymupdf.Rect  # sichtbare Koordinaten


@dataclass
class Change:
    kind: str  # "removed" | "added" | "changed"
    old: list[Word] = field(default_factory=list)
    new: list[Word] = field(default_factory=list)

    @property
    def old_text(self) -> str:
        return " ".join(w.text for w in self.old)

    @property
    def new_text(self) -> str:
        return " ".join(w.text for w in self.new)

    @property
    def summary(self) -> str:
        def cut(s: str) -> str:
            return s if len(s) <= 70 else s[:67] + "…"

        if self.kind == "removed":
            return f"Entfernt (S. {self.old[0].page + 1}): „{cut(self.old_text)}“"
        if self.kind == "added":
            return f"Hinzugefügt (S. {self.new[0].page + 1}): „{cut(self.new_text)}“"
        return (
            f"Geändert (S. {self.old[0].page + 1} → {self.new[0].page + 1}): "
            f"„{cut(self.old_text)}“ → „{cut(self.new_text)}“"
        )


@dataclass
class CompareResult:
    changes: list[Change]
    words_a: int
    words_b: int
    pages_a: int
    pages_b: int

    @property
    def identical(self) -> bool:
        return not self.changes


def _normalize(t: str) -> str:
    return t.replace("\xa0", " ").replace("\u00ad", "").replace("\u2010", "-").strip()


def extract_words(doc: pymupdf.Document) -> list[Word]:
    words: list[Word] = []
    for page in doc:
        rot = page.rotation_matrix
        for x0, y0, x1, y1, text, *_ in page.get_text("words", sort=True):
            t = _normalize(text)
            if t:
                words.append(Word(t, page.number, pymupdf.Rect(x0, y0, x1, y1) * rot))
    return words


def compare_documents(
    a: pymupdf.Document, b: pymupdf.Document, ignore_case: bool = False
) -> CompareResult:
    wa, wb = extract_words(a), extract_words(b)
    if not wa and not wb:
        raise FuchsError(
            "Beide Dokumente enthalten keinen Text (gescannt?). Bitte zuerst die "
            "Texterkennung ausführen."
        )
    key_a = [w.text.lower() if ignore_case else w.text for w in wa]
    key_b = [w.text.lower() if ignore_case else w.text for w in wb]
    sm = difflib.SequenceMatcher(None, key_a, key_b, autojunk=False)
    changes: list[Change] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        kind = {"delete": "removed", "insert": "added", "replace": "changed"}[tag]
        changes.append(Change(kind, wa[i1:i2], wb[j1:j2]))
    return CompareResult(changes, len(wa), len(wb), a.page_count, b.page_count)


def _merge_rects(words: list[Word]) -> dict[int, list[pymupdf.Rect]]:
    """Wörter einer Zeile zu durchgehenden Balken zusammenfassen."""
    out: dict[int, list[pymupdf.Rect]] = {}
    for w in words:
        rects = out.setdefault(w.page, [])
        r = pymupdf.Rect(w.rect)
        if rects:
            last = rects[-1]
            same_line = (
                abs(last.y0 - r.y0) < r.height * 0.5 and abs(last.y1 - r.y1) < r.height * 0.5
            )
            if same_line and -2 <= r.x0 - last.x1 <= r.height * 1.5:
                rects[-1] = last | r
                continue
        rects.append(r)
    return out


def build_report(
    a: pymupdf.Document, b: pymupdf.Document, result: CompareResult, name_a: str, name_b: str
) -> pymupdf.Document:
    """Bericht-PDF: Übersicht, dann Seitenpaare nebeneinander mit markierten Unterschieden
    (rot = nur links/alt, grün = nur rechts/neu, orange = geändert)."""
    out = pymupdf.open()
    font = pymupdf.Font("helv")
    bold = pymupdf.Font("hebo")
    # -- Übersicht
    lines = [
        (bold, 16, "Vergleich", (0.1, 0.1, 0.1)),
        (
            font,
            10,
            f"Links (alt): {name_a} – {result.pages_a} Seiten, {result.words_a} Wörter",
            (0.2, 0.2, 0.2),
        ),
        (
            font,
            10,
            f"Rechts (neu): {name_b} – {result.pages_b} Seiten, {result.words_b} Wörter",
            (0.2, 0.2, 0.2),
        ),
        (font, 10, "", (0, 0, 0)),
    ]
    if result.identical:
        lines.append((bold, 12, "Keine Textunterschiede gefunden.", ADDED))
    else:
        counts = {
            k: sum(1 for c in result.changes if c.kind == k)
            for k in ("removed", "added", "changed")
        }
        lines.append(
            (
                bold,
                11,
                f"{len(result.changes)} Unterschiede: {counts['changed']} "
                f"geändert, {counts['added']} hinzugefügt, {counts['removed']} entfernt",
                (0.1, 0.1, 0.1),
            )
        )
        lines.append(
            (
                font,
                9,
                "Rot = nur links (alt), Grün = nur rechts (neu), Orange = "
                "geändert. Verglichen wird nur Text, nicht Bilder oder Layout.",
                (0.35, 0.35, 0.35),
            )
        )
        lines.append((font, 10, "", (0, 0, 0)))
        color = {"removed": REMOVED, "added": ADDED, "changed": CHANGED}
        for c in result.changes:
            lines.append((font, 9, "• " + c.summary, color[c.kind]))
    w, h = 595.28, 841.89
    page = out.new_page(width=w, height=h)
    y = 56.0
    for fnt, size, text, col in lines:
        if y > h - 50:
            page = out.new_page(width=w, height=h)
            y = 56.0
        if text:
            tw = pymupdf.TextWriter(page.rect, color=col)
            # zu lange Zeilen kürzen
            while fnt.text_length(text, size) > w - 100 and len(text) > 10:
                text = text[:-2]
            tw.append((50, y), text, font=fnt, fontsize=size)
            tw.write_text(page)
        y += size * 1.6
    # -- Seitenpaare
    old_marks = _merge_rects([wd for c in result.changes for wd in c.old])
    new_marks = _merge_rects([wd for c in result.changes for wd in c.new])
    changed_old_pages = {wd.page for c in result.changes if c.kind == "changed" for wd in c.old}
    changed_new_pages = {wd.page for c in result.changes if c.kind == "changed" for wd in c.new}
    gap = 24.0
    for i in range(max(a.page_count, b.page_count)):
        ra = a[i].rect if i < a.page_count else None
        rb = b[i].rect if i < b.page_count else None
        wa = ra.width if ra else (rb.width if rb else 595)
        wb = rb.width if rb else wa
        hh = max(ra.height if ra else 0, rb.height if rb else 0)
        page = out.new_page(width=wa + wb + 3 * gap, height=hh + 2 * gap + 14)
        for side, src, rect, x, marks, label in (
            ("a", a, ra, gap, old_marks, f"Links (alt): {name_a} – Seite {i + 1}"),
            ("b", b, rb, 2 * gap + wa, new_marks, f"Rechts (neu): {name_b} – Seite {i + 1}"),
        ):
            tw = pymupdf.TextWriter(page.rect, color=(0.3, 0.3, 0.3))
            tw.append((x, gap), label if rect else label + " (fehlt)", font=font, fontsize=9)
            tw.write_text(page)
            if rect is None:
                continue
            target = pymupdf.Rect(x, gap + 8, x + rect.width, gap + 8 + rect.height)
            page.show_pdf_page(target, src, i)
            page.draw_rect(target, color=(0.75, 0.75, 0.75), width=0.5)
            base = REMOVED if side == "a" else ADDED
            changed_pages = changed_old_pages if side == "a" else changed_new_pages
            for r in marks.get(i, []):
                rr = pymupdf.Rect(r) + (target.x0, target.y0, target.x0, target.y0)
                rr += (-1, -1, 1, 1)
                col = CHANGED if i in changed_pages and _in_changed(result, side, i, r) else base
                annot = page.add_highlight_annot(rr)
                annot.set_colors(stroke=col)
                annot.set_opacity(0.45)
                annot.set_info(content="Unterschied", title="PDFuchs-Vergleich")
                annot.update()
    out.set_metadata({"title": f"Vergleich {name_a} ↔ {name_b}", "producer": "PDFuchs"})
    return out


def _in_changed(result: CompareResult, side: str, page: int, rect: pymupdf.Rect) -> bool:
    for c in result.changes:
        if c.kind != "changed":
            continue
        for wd in c.old if side == "a" else c.new:
            if wd.page == page and pymupdf.Rect(rect).intersects(wd.rect):
                return True
    return False
