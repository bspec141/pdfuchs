"""Ein geöffnetes Dokument mit Sperre, Änderungszähler, Undo/Redo und sicherem Speichern."""

from __future__ import annotations

import os
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import pymupdf

from pdfuchs.core.document import open_document, read_pdf_bytes
from pdfuchs.core.errors import SaveError

T = TypeVar("T")

MAX_UNDO_STEPS = 50
MAX_UNDO_BYTES = 512 * 1024 * 1024


@dataclass
class _Snapshot:
    label: str
    data: bytes


class DocumentSession:
    """Besitzt genau ein ``pymupdf.Document``.

    PyMuPDF ist nicht threadsicher: jeder Zugriff (auch Rendern aus Hintergrund-Threads)
    muss ``with session.lock:`` verwenden. ``revision`` steigt bei jeder Änderung, damit
    Caches veraltete Bilder erkennen.
    """

    def __init__(
        self,
        doc: pymupdf.Document,
        path: Path | None = None,
        password: str | None = None,
    ) -> None:
        self.doc = doc
        self.path = path
        self.password = password
        self.lock = threading.RLock()
        self.revision = 0
        self.dirty = False
        # True, sobald Text mit eingebetteten Schriften geschrieben wurde: beim Speichern werden
        # die Schriften auf die verwendeten Zeichen reduziert (sonst ~0,5 MB je Schrift)
        self.fonts_added = False
        # Verschlüsselung beim Speichern: None = unverändert, "none" = entfernen,
        # sonst eine security.Encryption (AES-256). Gilt für alle weiteren Speichervorgänge.
        self.encryption: object | None = None
        self.untitled_name = "Unbenannt.pdf"  # Anzeigename, solange es keine Datei gibt
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []

    # ---- Erzeugen ---------------------------------------------------------------

    @classmethod
    def open(cls, path: str | Path, password: str | None = None) -> DocumentSession:
        path = Path(path).resolve()
        data = read_pdf_bytes(path)
        doc = open_document(data, password, name=path.name)
        return cls(doc, path, password)

    @classmethod
    def from_bytes(
        cls, data: bytes, name: str = "Dokument", password: str | None = None
    ) -> DocumentSession:
        session = cls(open_document(data, password, name=name), None, password)
        if name and name != "Dokument":
            session.untitled_name = name if name.lower().endswith(".pdf") else name + ".pdf"
        return session

    # ---- Eigenschaften ----------------------------------------------------------

    @property
    def display_name(self) -> str:
        return self.path.name if self.path else self.untitled_name

    @property
    def page_count(self) -> int:
        with self.lock:
            return self.doc.page_count

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    # ---- Ändern -----------------------------------------------------------------

    def _snapshot_bytes(self) -> bytes:
        return self.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)

    def _trim_undo(self) -> None:
        while len(self._undo) > MAX_UNDO_STEPS:
            self._undo.pop(0)
        while len(self._undo) > 1 and sum(len(s.data) for s in self._undo) > MAX_UNDO_BYTES:
            self._undo.pop(0)

    def modify(self, label: str, fn: Callable[[pymupdf.Document], T]) -> T:
        """Führt ``fn(doc)`` als rückgängig machbare Änderung aus.

        Schlägt ``fn`` fehl, wird der vorherige Zustand wiederhergestellt.
        """
        with self.lock:
            before = self._snapshot_bytes()
            try:
                result = fn(self.doc)
            except BaseException:
                self._replace_doc(before)
                raise
            self._undo.append(_Snapshot(label, before))
            self._redo.clear()
            self._trim_undo()
            self.revision += 1
            self.dirty = True
            return result

    def _replace_doc(self, data: bytes) -> None:
        new_doc = pymupdf.open(stream=data, filetype="pdf")
        if new_doc.needs_pass and self.password is not None:
            new_doc.authenticate(self.password)
        old = self.doc
        self.doc = new_doc
        old.close()
        self.revision += 1

    def undo(self) -> str:
        with self.lock:
            if not self._undo:
                return ""
            snap = self._undo.pop()
            self._redo.append(_Snapshot(snap.label, self._snapshot_bytes()))
            self._replace_doc(snap.data)
            self.dirty = True
            return snap.label

    def redo(self) -> str:
        with self.lock:
            if not self._redo:
                return ""
            snap = self._redo.pop()
            self._undo.append(_Snapshot(snap.label, self._snapshot_bytes()))
            self._replace_doc(snap.data)
            self.dirty = True
            return snap.label

    # ---- Speichern --------------------------------------------------------------

    def save(self, path: str | Path | None = None) -> Path:
        """Speichert atomar: erst in eine temporäre Datei, dann ersetzen."""
        target = Path(path).resolve() if path else self.path
        if target is None:
            raise SaveError("Bitte einen Speicherort wählen.")
        tmp_name = ""
        try:
            with self.lock:
                fd, tmp_name = tempfile.mkstemp(
                    prefix=".pdfuchs-", suffix=".pdf", dir=str(target.parent)
                )
                os.close(fd)
                garbage = 1
                if self.fonts_added:
                    try:
                        self.doc.subset_fonts()
                        garbage = 3  # doppelte Schriftkopien zusammenführen
                    except Exception:  # Teilmengen sind nur eine Grössenoptimierung
                        garbage = 3
                    self.fonts_added = False
                self.doc.save(tmp_name, garbage=garbage, deflate=True, **self._encryption_kwargs())
            os.replace(tmp_name, target)
        except PermissionError as exc:
            raise SaveError(
                f"„{target.name}“ konnte nicht gespeichert werden. Ist die Datei in einem "
                "anderen Programm geöffnet oder schreibgeschützt?",
                detail=str(exc),
                path=target,
            ) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            raise SaveError(
                f"„{target.name}“ konnte nicht gespeichert werden.", detail=str(exc), path=target
            ) from exc
        finally:
            if tmp_name and os.path.exists(tmp_name):
                os.remove(tmp_name)
        self.path = target
        self.dirty = False
        enc = self.encryption
        if enc == "none":
            self.password = None
        elif enc is not None:
            # zum erneuten Öffnen (Rückgängig) und Signieren das stärkste Passwort merken
            self.password = enc.owner_pw or enc.user_pw
        return target

    @property
    def signed(self) -> bool:
        """Enthält das Dokument digitale Signaturen? (Vollständiges Speichern macht sie
        ungültig.)"""
        with self.lock:
            for page in self.doc:
                for w in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
                    parent = self.doc.xref_get_key(w.xref, "Parent")
                    xref = w.xref
                    if parent[0] == "xref":
                        xref = int(parent[1].split()[0])
                    if self.doc.xref_get_key(xref, "V")[0] not in ("null", ""):
                        return True
        return False

    def adopt_signed_file(self, data: bytes, target: str | Path | None = None) -> Path:
        """Fertig signierte Bytes unverändert speichern und neu laden. Rückgängig-Schritte
        verfallen, weil sie die Signatur entfernen würden."""
        target = Path(target).resolve() if target else self.path
        if target is None:
            raise SaveError("Bitte einen Speicherort wählen.")
        tmp_name = ""
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=".pdfuchs-", suffix=".pdf", dir=str(target.parent)
            )
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp_name, target)
        except OSError as exc:
            raise SaveError(
                f"„{target.name}“ konnte nicht gespeichert werden.", detail=str(exc), path=target
            ) from exc
        finally:
            if tmp_name and os.path.exists(tmp_name):
                os.remove(tmp_name)
        with self.lock:
            self._replace_doc(data)
            self._undo.clear()
            self._redo.clear()
            self.path = target
            self.dirty = False
            self.encryption = None
        return target

    def _encryption_kwargs(self) -> dict:
        enc = self.encryption
        if enc is None:
            return {"encryption": pymupdf.PDF_ENCRYPT_KEEP}
        if enc == "none":
            return {"encryption": pymupdf.PDF_ENCRYPT_NONE}
        return enc.save_kwargs()

    def set_encryption(self, enc) -> None:
        """Passwortschutz für das nächste Speichern festlegen (markiert das Dokument geändert)."""
        with self.lock:
            self.encryption = enc
            self.dirty = True
            self.revision += 1

    @property
    def is_encrypted(self) -> bool:
        if self.encryption == "none":
            return False
        return self.encryption is not None or bool(self.doc.is_encrypted or self.password)

    def file_bytes(self) -> bytes:
        """Inhalt der gespeicherten Datei (z. B. zum Signieren oder Prüfen von Signaturen)."""
        if self.path is None:
            raise SaveError("Das Dokument wurde noch nicht gespeichert.")
        try:
            return self.path.read_bytes()
        except OSError as exc:
            raise SaveError(
                f"„{self.path.name}“ konnte nicht gelesen werden.", detail=str(exc), path=self.path
            ) from exc

    def close(self) -> None:
        with self.lock:
            if not self.doc.is_closed:
                self.doc.close()
