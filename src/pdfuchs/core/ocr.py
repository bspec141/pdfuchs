"""Texterkennung (OCR) für gescannte Seiten → unsichtbare, durchsuchbare Textebene.

MuPDF enthält Tesseract bereits; gebraucht werden nur die Sprachdaten (``*.traineddata``).
Ablauf, damit die Oberfläche flüssig bleibt:
1. ``render_page`` (kurz, mit Dokumentsperre) erzeugt ein Bild der Seite,
2. ``recognize`` (lang, ohne Sperre, im Hintergrund) erkennt die Wörter,
3. ``add_text_layer`` schreibt die Wörter unsichtbar (Render-Modus 3) auf die Seite.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import FuchsError

DEFAULT_LANGUAGES = "deu+eng"
DEFAULT_DPI = 300
_FONT = None


def _font() -> pymupdf.Font:
    global _FONT
    if _FONT is None:
        _FONT = pymupdf.Font("helv")
    return _FONT


def tessdata_candidates() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("PDFUCHS_TESSDATA")
    if env:
        out.append(Path(env))
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        out += [
            base / "tesseract" / "tessdata",
            Path(sys.executable).parent / "tesseract" / "tessdata",
        ]
    repo = Path(__file__).resolve().parents[3]
    out.append(repo / ".tessdata")
    out.append(repo / "packaging" / "tesseract" / "tessdata")
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        out += [Path(prefix), Path(prefix) / "tessdata"]
    return out


def tessdata_dir(languages: str = DEFAULT_LANGUAGES) -> Path:
    needed = [lang for lang in languages.split("+") if lang]
    for d in tessdata_candidates():
        if all((d / f"{lang}.traineddata").is_file() for lang in needed):
            return d
    raise FuchsError(
        "Die Sprachdaten für die Texterkennung fehlen "
        f"({', '.join(f'{lang}.traineddata' for lang in needed)}). "
        "Bitte PDFuchs neu installieren."
    )


def available_languages() -> list[str]:
    langs: set[str] = set()
    for d in tessdata_candidates():
        if d.is_dir():
            langs.update(p.stem for p in d.glob("*.traineddata") if p.stem != "osd")
    return sorted(langs)


def page_has_text(page: pymupdf.Page, min_chars: int = 20) -> bool:
    return len(page.get_text().strip()) >= min_chars


@dataclass
class OcrWord:
    text: str
    rect: tuple[float, float, float, float]  # sichtbare Seitenkoordinaten


def render_page(page: pymupdf.Page, dpi: int = DEFAULT_DPI) -> pymupdf.Pixmap:
    """Seite (wie sichtbar, inkl. Drehung) als Bild für die Erkennung."""
    # RGB: mit Graustufenbildern liefert die eingebaute Tesseract-Anbindung keine Wörter
    return page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)


def recognize(
    pix: pymupdf.Pixmap,
    page_size: tuple[float, float],
    languages: str = DEFAULT_LANGUAGES,
    tessdata: Path | None = None,
) -> list[OcrWord]:
    """Wörter auf einem Seitenbild erkennen (ohne Dokumentzugriff, threadsicher)."""
    td = tessdata or tessdata_dir(languages)
    try:
        data = pix.pdfocr_tobytes(language=languages, tessdata=str(td))
    except Exception as exc:
        raise FuchsError("Die Texterkennung ist fehlgeschlagen.", detail=str(exc)) from exc
    with pymupdf.open("pdf", data) as ocr:
        page = ocr[0]
        sx = page_size[0] / page.rect.width
        sy = page_size[1] / page.rect.height
        words = []
        for x0, y0, x1, y1, text, *_ in page.get_text("words"):
            text = text.strip()
            if text:
                words.append(OcrWord(text, (x0 * sx, y0 * sy, x1 * sx, y1 * sy)))
    return words


def add_text_layer(page: pymupdf.Page, words: list[OcrWord]) -> int:
    """Erkannte Wörter unsichtbar auf die Seite schreiben (Suche, Markieren, Kopieren)."""
    if not words:
        return 0
    font = _font()
    rot = page.rotation
    tw = pymupdf.TextWriter(page.rect)
    pivot = pymupdf.Point(0, 0)
    turn = pymupdf.Matrix(rot)
    count = 0
    for w in words:
        x0, y0, x1, y1 = w.rect
        width, height = x1 - x0, y1 - y0
        unit = font.text_length(w.text, 1)
        if unit <= 0 or width <= 0 or height <= 0:
            continue
        size = width / unit  # Breite genau treffen (für passende Suchmarkierungen)
        size = max(height * 0.6, min(size, height * 1.6))
        baseline = pymupdf.Point(x0, y1 + font.descender * size)
        target = baseline * page.derotation_matrix
        pos = pivot + (target - pivot) * turn if rot else target
        try:
            tw.append(pos, w.text, font=font, fontsize=size)
        except Exception:
            continue  # Zeichen, die die Schrift nicht kennt
        count += 1
    if count:
        tw.write_text(page, render_mode=3, morph=(pivot, turn) if rot else None)
    return count


def ocr_page(
    page: pymupdf.Page,
    languages: str = DEFAULT_LANGUAGES,
    dpi: int = DEFAULT_DPI,
    tessdata: Path | None = None,
) -> int:
    """Erkennung und Textebene in einem Schritt (für Tests und Stapelverarbeitung)."""
    pix = render_page(page, dpi)
    words = recognize(pix, (page.rect.width, page.rect.height), languages, tessdata)
    return add_text_layer(page, words)


def ocr_document(
    doc: pymupdf.Document,
    pages: list[int] | None = None,
    languages: str = DEFAULT_LANGUAGES,
    dpi: int = DEFAULT_DPI,
    skip_text_pages: bool = True,
    progress=None,
    cancelled=None,
) -> int:
    """Ganze Seitenauswahl erkennen. Gibt die Anzahl erkannter Wörter zurück."""
    td = tessdata_dir(languages)
    todo = list(pages) if pages is not None else list(range(doc.page_count))
    total = 0
    for i, pno in enumerate(todo):
        if cancelled and cancelled():
            break
        page = doc[pno]
        if not (skip_text_pages and page_has_text(page)):
            total += ocr_page(page, languages, dpi, td)
        if progress:
            progress(i + 1, len(todo))
    return total
