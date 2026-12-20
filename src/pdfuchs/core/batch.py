"""Stapelverarbeitung: OCR, Wasserzeichen und Komprimieren für alle PDFs eines Ordners."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from pdfuchs.core import content, convert, ocr
from pdfuchs.core.errors import FuchsError


@dataclass
class BatchJob:
    source: Path
    target: Path  # Ausgabeordner (darf nicht der Quellordner sein, ausser mit Suffix)
    recursive: bool = False
    do_ocr: bool = False
    ocr_languages: str = ocr.DEFAULT_LANGUAGES
    watermark: content.Watermark | None = None
    compress: str | None = None  # None oder Qualitätsstufe aus convert.QUALITY_PRESETS
    suffix: str = ""  # z. B. "_bearbeitet"; leer = gleicher Dateiname im Zielordner
    overwrite: bool = False

    def validate(self) -> None:
        if not (self.do_ocr or self.watermark or self.compress):
            raise FuchsError("Bitte mindestens einen Arbeitsschritt wählen.")
        if not self.source.is_dir():
            raise FuchsError(f"Der Ordner „{self.source}“ existiert nicht.")
        src, dst = self.source.resolve(), self.target.resolve()
        if src == dst and not self.suffix:
            raise FuchsError(
                "Ausgabe in den Quellordner nur mit Namenszusatz – die Originale "
                "werden nie überschrieben."
            )
        if self.recursive and dst != src and dst.is_relative_to(src):
            raise FuchsError("Der Ausgabeordner darf bei Unterordnern nicht im Quellordner liegen.")
        if self.compress is not None and self.compress not in convert.QUALITY_PRESETS:
            raise FuchsError("Unbekannte Komprimierungsstufe.")

    def steps(self) -> list[str]:
        out = []
        if self.do_ocr:
            out.append("Texterkennung")
        if self.watermark is not None:
            out.append("Wasserzeichen")
        if self.compress:
            out.append("Komprimieren")
        return out


@dataclass
class FileResult:
    source: Path
    target: Path | None = None
    error: str = ""
    skipped: str = ""
    before: int = 0
    after: int = 0
    ocr_words: int = 0


@dataclass
class BatchReport:
    results: list[FileResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def ok(self) -> list[FileResult]:
        return [r for r in self.results if r.target and not r.error]

    @property
    def failed(self) -> list[FileResult]:
        return [r for r in self.results if r.error]

    @property
    def skipped(self) -> list[FileResult]:
        return [r for r in self.results if r.skipped]

    def summary(self) -> str:
        parts = [f"{len(self.ok)} Datei{'en' if len(self.ok) != 1 else ''} verarbeitet"]
        if self.skipped:
            parts.append(f"{len(self.skipped)} übersprungen")
        if self.failed:
            parts.append(f"{len(self.failed)} mit Fehler")
        if self.cancelled:
            parts.append("abgebrochen")
        return ", ".join(parts)


def find_pdfs(folder: Path, recursive: bool) -> list[Path]:
    pattern = "**/*" if recursive else "*"
    return sorted(
        p
        for p in Path(folder).glob(pattern)
        if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.startswith(".pdfuchs-")
    )


def output_path(job: BatchJob, src: Path) -> Path:
    rel = src.resolve().relative_to(job.source.resolve())
    return job.target / rel.parent / f"{src.stem}{job.suffix}{src.suffix}"


def process_file(
    job: BatchJob, src: Path, cancelled: Callable[[], bool] | None = None
) -> FileResult:
    res = FileResult(src)
    dst = output_path(job, src)
    if dst.resolve() == src.resolve():
        res.skipped = "Ausgabe wäre das Original"
        return res
    if dst.exists() and not job.overwrite:
        res.skipped = "Zieldatei existiert bereits"
        return res
    try:
        data = src.read_bytes()
    except OSError as exc:
        res.error = f"nicht lesbar ({exc.strerror or exc})"
        return res
    res.before = len(data)
    try:
        doc = pymupdf.open("pdf", data)
    except Exception:
        res.error = "kein gültiges PDF oder beschädigt"
        return res
    try:
        if doc.needs_pass:
            res.skipped = "passwortgeschützt"
            return res
        changed = False
        if job.do_ocr:
            res.ocr_words = ocr.ocr_document(doc, languages=job.ocr_languages, cancelled=cancelled)
            changed = changed or res.ocr_words > 0
        if job.watermark is not None:
            content.apply_watermark(doc, job.watermark, list(range(doc.page_count)))
            changed = True
        out = doc.tobytes(garbage=3, deflate=True) if changed else data
        if job.compress:
            out = convert.compress_bytes(out, job.compress)
        convert.atomic_write(dst, out)
        res.target = dst
        res.after = len(out)
    except FuchsError as exc:
        res.error = exc.user_message
    except Exception as exc:
        res.error = f"Verarbeitung fehlgeschlagen ({exc})"
    finally:
        doc.close()
    return res


def run_batch(
    job: BatchJob,
    progress: Callable[[int, int, Path], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> BatchReport:
    job.validate()
    files = find_pdfs(job.source, job.recursive)
    if job.target.resolve() != job.source.resolve():
        tgt = job.target.resolve()
        files = [f for f in files if not f.resolve().is_relative_to(tgt)]
    if not files:
        raise FuchsError(f"Im Ordner „{job.source}“ wurden keine PDF-Dateien gefunden.")
    report = BatchReport()
    for i, f in enumerate(files):
        if cancelled and cancelled():
            report.cancelled = True
            break
        if progress:
            progress(i, len(files), f)
        report.results.append(process_file(job, f, cancelled))
    if progress and not report.cancelled:
        progress(len(files), len(files), files[-1])
    return report
