"""Konvertieren: PDF → Bilder (PNG/JPG/TIFF), Bilder → PDF, PDF → Text, Komprimieren."""

from __future__ import annotations

import contextlib
import io
import os
import struct
import tempfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import FuchsError

IMAGE_FORMATS = {"png": "PNG", "jpg": "JPG", "tiff": "TIFF"}
IMAGE_INPUT_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".bmp",
    ".gif",
    ".jxr",
    ".pnm",
    ".pgm",
    ".ppm",
    ".pbm",
    ".pam",
    ".psd",
    ".webp",
}
PAGE_SIZES = {"a4": (595.28, 841.89), "letter": (612.0, 792.0), "a5": (419.53, 595.28)}

Progress = Callable[[int, int], None] | None
Cancelled = Callable[[], bool] | None


# ---- TIFF schreiben (Baseline-TIFF mit Deflate, mehrseitig) ---------------------------


def _tiff_ifd(
    entries: list[tuple[int, int, int, bytes | int]], next_ifd_pos: int, ifd_pos: int
) -> tuple[bytes, bytes]:
    """Baut ein IFD. entries: (Tag, Typ, Anzahl, Wert-Bytes oder int). Werte > 4 Bytes
    landen direkt hinter dem IFD. Gibt (IFD, Zusatzdaten) zurück."""
    entries = sorted(entries, key=lambda e: e[0])
    ifd_size = 2 + 12 * len(entries) + 4
    extra = bytearray()
    out = bytearray(struct.pack("<H", len(entries)))
    for tag, typ, count, value in entries:
        if isinstance(value, int):
            raw = struct.pack("<HH", value, 0) if typ == 3 else struct.pack("<I", value)
            out += struct.pack("<HHI", tag, typ, count) + raw
        else:
            if len(value) <= 4:
                out += struct.pack("<HHI", tag, typ, count) + value.ljust(4, b"\0")
            else:
                if len(extra) % 2:
                    extra += b"\0"
                off = ifd_pos + ifd_size + len(extra)
                out += struct.pack("<HHII", tag, typ, count, off)
                extra += value
    out += struct.pack("<I", next_ifd_pos)
    return bytes(out), bytes(extra)


def write_tiff(pixmaps: list[pymupdf.Pixmap], target: Path | io.BytesIO, dpi: int) -> None:
    """Pixmaps (RGB oder Grau, ohne Alpha) als ein- oder mehrseitiges TIFF speichern."""
    buf = bytearray(b"II*\0\0\0\0\0")  # Kopf; Offset des ersten IFD folgt
    first_ifd_ref = 4
    prev_next_ref = first_ifd_ref
    for pix in pixmaps:
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)
        if pix.n not in (1, 3):
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        rows_per_strip = max(1, 65536 // max(1, pix.stride))
        samples = pix.samples
        strips = []
        for y in range(0, pix.height, rows_per_strip):
            chunk = samples[y * pix.stride : min(pix.height, y + rows_per_strip) * pix.stride]
            strips.append(zlib.compress(chunk, 6))
        if len(buf) % 2:
            buf += b"\0"
        strip_offsets = []
        for s in strips:
            strip_offsets.append(len(buf))
            buf += s
            if len(buf) % 2:
                buf += b"\0"
        n = len(strips)
        res = struct.pack("<II", dpi, 1)
        bps = struct.pack("<HHH", 8, 8, 8) if pix.n == 3 else struct.pack("<HH", 8, 0)
        entries = [
            (256, 4, 1, pix.width),  # ImageWidth
            (257, 4, 1, pix.height),  # ImageLength
            (258, 3, pix.n, bps if pix.n == 3 else 8),  # BitsPerSample
            (259, 3, 1, 8),  # Compression: Deflate (Adobe)
            (262, 3, 1, 2 if pix.n == 3 else 1),  # Photometric: RGB / BlackIsZero
            (273, 4, n, struct.pack(f"<{n}I", *strip_offsets) if n > 1 else strip_offsets[0]),
            (277, 3, 1, pix.n),  # SamplesPerPixel
            (278, 4, 1, rows_per_strip),
            (279, 4, n, struct.pack(f"<{n}I", *map(len, strips)) if n > 1 else len(strips[0])),
            (282, 5, 1, res),  # XResolution
            (283, 5, 1, res),  # YResolution
            (284, 3, 1, 1),  # PlanarConfiguration: chunky
            (296, 3, 1, 2),  # ResolutionUnit: Zoll
        ]
        if len(buf) % 2:
            buf += b"\0"
        ifd_pos = len(buf)
        struct.pack_into("<I", buf, prev_next_ref, ifd_pos)
        ifd, extra = _tiff_ifd(entries, 0, ifd_pos)
        prev_next_ref = ifd_pos + len(ifd) - 4
        buf += ifd + extra
    if isinstance(target, io.BytesIO):
        target.write(bytes(buf))
    else:
        Path(target).write_bytes(bytes(buf))


# ---- PDF → Bilder -----------------------------------------------------------------------


@dataclass
class ImageExport:
    fmt: str = "png"  # png | jpg | tiff
    dpi: int = 150
    jpg_quality: int = 90
    gray: bool = False
    multipage_tiff: bool = True  # alle Seiten in eine TIFF-Datei


def _render(page: pymupdf.Page, opts: ImageExport) -> pymupdf.Pixmap:
    cs = pymupdf.csGRAY if opts.gray else pymupdf.csRGB
    return page.get_pixmap(dpi=opts.dpi, colorspace=cs, alpha=False, annots=True)


def pdf_to_images(
    doc: pymupdf.Document,
    pages: list[int],
    out_dir: Path,
    base: str,
    opts: ImageExport,
    progress: Progress = None,
    cancelled: Cancelled = None,
) -> list[Path]:
    """Seiten als Bilder speichern. Gibt die geschriebenen Dateien zurück."""
    if opts.fmt not in IMAGE_FORMATS:
        raise FuchsError(f"Unbekanntes Bildformat „{opts.fmt}“.")
    if not 36 <= opts.dpi <= 1200:
        raise FuchsError("Die Auflösung muss zwischen 36 und 1200 dpi liegen.")
    if not pages:
        raise FuchsError("Keine Seiten ausgewählt.")
    out_dir = Path(out_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise FuchsError(
            f"Der Ordner „{out_dir}“ kann nicht angelegt werden.", detail=str(exc)
        ) from exc
    width = len(str(max(pages) + 1))
    written: list[Path] = []
    tiff_pages: list[pymupdf.Pixmap] = []
    try:
        for i, pno in enumerate(pages):
            if cancelled and cancelled():
                break
            pix = _render(doc[pno], opts)
            if opts.fmt == "tiff" and opts.multipage_tiff:
                tiff_pages.append(pix)
            else:
                ext = {"png": "png", "jpg": "jpg", "tiff": "tif"}[opts.fmt]
                name = f"{base}.{ext}" if len(pages) == 1 else f"{base}_{pno + 1:0{width}d}.{ext}"
                path = out_dir / name
                if opts.fmt == "png":
                    pix.save(path)
                elif opts.fmt == "jpg":
                    pix.save(path, jpg_quality=opts.jpg_quality)
                else:
                    write_tiff([pix], path, opts.dpi)
                written.append(path)
            if progress:
                progress(i + 1, len(pages))
        if tiff_pages:
            path = out_dir / f"{base}.tif"
            write_tiff(tiff_pages, path, opts.dpi)
            written.append(path)
    except OSError as exc:
        raise FuchsError("Die Bilder konnten nicht gespeichert werden.", detail=str(exc)) from exc
    return written


# ---- Bilder → PDF -----------------------------------------------------------------------


@dataclass
class ImagesToPdf:
    page_size: str = "image"  # image | a4 | letter | a5
    margin_mm: float = 10.0
    landscape_auto: bool = True  # Querformat für breite Bilder


def images_to_pdf(
    paths: Iterable[Path],
    opts: ImagesToPdf | None = None,
    progress: Progress = None,
    cancelled: Cancelled = None,
) -> pymupdf.Document:
    """Bilder (auch mehrseitige TIFF) zu einem neuen PDF zusammenfügen."""
    opts = opts or ImagesToPdf()
    paths = [Path(p) for p in paths]
    if not paths:
        raise FuchsError("Bitte mindestens ein Bild auswählen.")
    out = pymupdf.open()
    margin = opts.margin_mm * 72 / 25.4
    for i, path in enumerate(paths):
        if cancelled and cancelled():
            break
        try:
            img = pymupdf.open(path)
            src = pymupdf.open("pdf", img.convert_to_pdf())
        except Exception as exc:
            out.close()
            raise FuchsError(f"„{path.name}“ ist kein lesbares Bild.", detail=str(exc)) from exc
        for pno in range(src.page_count):
            r = src[pno].rect
            if opts.page_size == "image":
                out.insert_pdf(src, from_page=pno, to_page=pno)
                continue
            w, h = PAGE_SIZES[opts.page_size]
            if opts.landscape_auto and r.width > r.height:
                w, h = h, w
            page = out.new_page(width=w, height=h)
            area = pymupdf.Rect(0, 0, w, h) + (margin, margin, -margin, -margin)
            page.show_pdf_page(area, src, pno, keep_proportion=True)
        if progress:
            progress(i + 1, len(paths))
    if out.page_count == 0:
        out.close()
        raise FuchsError("Es wurden keine Bilder übernommen.")
    return out


# ---- PDF → Text -------------------------------------------------------------------------


def pdf_to_text(
    doc: pymupdf.Document, pages: list[int], page_marks: bool = True, keep_layout: bool = False
) -> str:
    """Text aller gewählten Seiten in Lesereihenfolge."""
    parts = []
    for pno in pages:
        page = doc[pno]
        if keep_layout:
            try:
                txt = page.get_text(
                    "text",
                    sort=True,
                    flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP,
                )
            except Exception:
                txt = page.get_text("text", sort=True)
        else:
            txt = page.get_text("text", sort=True)
        txt = txt.replace("\xa0", " ").rstrip()
        if page_marks:
            parts.append(f"===== Seite {pno + 1} =====\n{txt}")
        else:
            parts.append(txt)
    return ("\n\n" if page_marks else "\n\f\n").join(parts) + "\n"


def write_text_file(text: str, target: Path) -> None:
    try:
        Path(target).write_text(text, encoding="utf-8-sig", newline="\r\n")
    except OSError as exc:
        raise FuchsError(
            f"„{Path(target).name}“ konnte nicht gespeichert werden.", detail=str(exc)
        ) from exc


# ---- Komprimieren -----------------------------------------------------------------------

QUALITY_PRESETS = {
    # Name: (Ziel-dpi, Schwelle-dpi, JPEG-Qualität)
    "high": (200, 250, 85),
    "medium": (150, 180, 70),
    "low": (96, 120, 50),
}
QUALITY_NAMES = {
    "high": "Hoch (200 dpi, wenig Verlust)",
    "medium": "Mittel (150 dpi, für Bildschirm und Druck)",
    "low": "Klein (96 dpi, nur Bildschirm)",
}


@dataclass
class CompressResult:
    before: int
    after: int

    @property
    def saved_percent(self) -> float:
        return 0.0 if self.before <= 0 else 100.0 * (1 - self.after / self.before)


def compress_bytes(
    data: bytes,
    quality: str = "medium",
    custom: tuple[int, int] | None = None,
    password: str | None = None,
) -> bytes:
    """PDF verkleinern: Bilder herunterrechnen/neu komprimieren, Schriften als Teilmenge,
    Objekte zusammenfassen. ``custom`` = (Ziel-dpi, JPEG-Qualität)."""
    if custom is not None:
        dpi, q = custom
        if not (36 <= dpi <= 600 and 10 <= q <= 100):
            raise FuchsError("Auflösung 36–600 dpi und Qualität 10–100 angeben.")
        target, threshold, jpg = dpi, int(dpi * 1.2), q
    else:
        target, threshold, jpg = QUALITY_PRESETS[quality]
    try:
        doc = pymupdf.open("pdf", data)
    except Exception as exc:
        raise FuchsError("Die Datei ist kein lesbares PDF.", detail=str(exc)) from exc
    try:
        if doc.needs_pass and (not password or not doc.authenticate(password)):
            raise FuchsError("Das PDF ist passwortgeschützt.")
        doc.rewrite_images(
            dpi_threshold=threshold,
            dpi_target=target,
            quality=jpg,
            lossy=True,
            lossless=True,
            bitonal=True,
            color=True,
            gray=True,
        )
        with contextlib.suppress(Exception):  # Teilmengen sind nur eine Zusatzersparnis
            doc.subset_fonts()
        out = doc.tobytes(
            garbage=4,
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            use_objstms=1,
            clean=True,
            encryption=pymupdf.PDF_ENCRYPT_KEEP,
        )
    except FuchsError:
        raise
    except Exception as exc:
        raise FuchsError("Das PDF konnte nicht komprimiert werden.", detail=str(exc)) from exc
    finally:
        doc.close()
    # Nie grösser machen
    return out if len(out) < len(data) else data


def compress_file(
    src: Path,
    target: Path,
    quality: str = "medium",
    custom: tuple[int, int] | None = None,
    password: str | None = None,
) -> CompressResult:
    try:
        data = Path(src).read_bytes()
    except OSError as exc:
        raise FuchsError(f"„{Path(src).name}“ kann nicht gelesen werden.", detail=str(exc)) from exc
    out = compress_bytes(data, quality, custom, password)
    atomic_write(target, out)
    return CompressResult(len(data), len(out))


def atomic_write(target: Path, data: bytes) -> None:
    target = Path(target)
    tmp = ""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".pdfuchs-", suffix=target.suffix, dir=str(target.parent))
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, target)
    except OSError as exc:
        raise FuchsError(
            f"„{target.name}“ konnte nicht gespeichert werden. Ist die Datei "
            "in einem anderen Programm geöffnet?",
            detail=str(exc),
        ) from exc
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
