"""Sicherheit: echtes Schwärzen, Metadaten entfernen, Passwortschutz, digitale Signaturen."""

from __future__ import annotations

import datetime as _dt
import io
import logging
import re
import ssl
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from pdfuchs.core.errors import FuchsError

REDACT_SUBJECT = "PDFuchs-Schwärzung"

# ---- Schwärzen ---------------------------------------------------------------------

PATTERNS = {
    "email": (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "E-Mail-Adressen"),
    "phone": (
        r"(?<!\d\s)(?:\+|\b00)\d{1,3}[\s/-]?(?:\(0\))?\d{2,4}(?:[\s/-]\d{2,4}){2,3}\b"
        r"|\b0\d{2}[\s/]\d{3}\s\d{2}\s\d{2}\b|\b0\d{2,4}[/-]\d{4,9}\b",
        "Telefonnummern",
    ),
    "iban": (r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b", "IBAN"),
    "date": (r"\b\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{4}|\d{2})\b", "Datumsangaben"),
}


def mark_redaction(page: pymupdf.Page, rect, fill=(0.0, 0.0, 0.0)) -> int:
    """Bereich (unrotiert) zum Schwärzen vormerken. Gibt die xref der Markierung zurück."""
    r = pymupdf.Rect(rect).normalize()
    if r.width < 1 or r.height < 1:
        raise FuchsError("Der Bereich zum Schwärzen ist zu klein.")
    annot = page.add_redact_annot(r, fill=fill, cross_out=False)
    annot.set_info(subject=REDACT_SUBJECT)
    annot.set_colors(stroke=(0.85, 0.1, 0.1))
    annot.update()
    return annot.xref


def find_text_rects(
    page: pymupdf.Page, pattern: str, regex: bool = False, case_sensitive: bool = False
) -> list[pymupdf.Rect]:
    """Fundstellen (unrotierte Rechtecke) eines Begriffs oder regulären Ausdrucks auf einer Seite.
    Gesucht wird zeilenweise, Treffer dürfen also Leerzeichen enthalten."""
    if not pattern.strip():
        raise FuchsError("Bitte einen Suchbegriff eingeben.")
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        rx = re.compile(pattern if regex else re.escape(pattern.strip()), flags)
    except re.error as exc:
        raise FuchsError(f"Der Suchausdruck ist ungültig: {exc}") from exc
    rects: list[pymupdf.Rect] = []
    raw = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            chars = [c for span in line["spans"] for c in span.get("chars", [])]
            text = "".join(c["c"] for c in chars).replace("\xa0", " ")
            for m in rx.finditer(text):
                if m.end() <= m.start():
                    continue
                boxes = [
                    pymupdf.Rect(c["bbox"]) for c in chars[m.start() : m.end()] if c["c"].strip()
                ]
                if not boxes:
                    continue
                r = boxes[0]
                for b in boxes[1:]:
                    r |= b
                rects.append(r)
    return rects


def mark_search_redactions(
    doc: pymupdf.Document,
    pattern: str,
    regex: bool = False,
    case_sensitive: bool = False,
    pages: list[int] | None = None,
) -> int:
    count = 0
    for pno in pages if pages is not None else range(doc.page_count):
        page = doc[pno]
        for r in find_text_rects(page, pattern, regex, case_sensitive):
            mark_redaction(page, r)
            count += 1
    return count


def pending_redactions(doc: pymupdf.Document) -> int:
    return sum(len(list(page.annots(types=[pymupdf.PDF_ANNOT_REDACT]))) for page in doc)


def apply_redactions(doc: pymupdf.Document) -> int:
    """Alle vorgemerkten Schwärzungen anwenden: Text darunter wird entfernt, Bildpixel werden
    überschrieben, Vektorgrafik im Bereich wird entfernt. Gibt die Anzahl zurück."""
    total = 0
    for page in doc:
        n = len(list(page.annots(types=[pymupdf.PDF_ANNOT_REDACT])))
        if not n:
            continue
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
            text=pymupdf.PDF_REDACT_TEXT_REMOVE,
        )
        total += n
    if total == 0:
        raise FuchsError("Es sind keine Schwärzungen vorgemerkt.")
    return total


# ---- Metadaten -----------------------------------------------------------------------


@dataclass
class ScrubOptions:
    metadata: bool = True
    xml_metadata: bool = True
    attachments: bool = True
    javascript: bool = True
    hidden_text: bool = False
    thumbnails: bool = True
    comment_replies: bool = True


def scrub(doc: pymupdf.Document, opts: ScrubOptions) -> None:
    """Metadaten und versteckte Inhalte entfernen."""
    try:
        doc.scrub(
            attached_files=opts.attachments,
            clean_pages=True,
            embedded_files=opts.attachments,
            hidden_text=opts.hidden_text,
            javascript=opts.javascript,
            metadata=opts.metadata,
            redactions=False,
            remove_links=False,
            reset_fields=False,
            reset_responses=opts.comment_replies,
            thumbnails=opts.thumbnails,
            xml_metadata=opts.xml_metadata,
        )
    except Exception as exc:
        raise FuchsError("Die Metadaten konnten nicht entfernt werden.", detail=str(exc)) from exc
    if opts.metadata:
        doc.set_metadata({})


# ---- Passwortschutz --------------------------------------------------------------------

PERMISSIONS = {
    "print": ("Drucken", pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ),
    "copy": ("Text und Bilder kopieren", pymupdf.PDF_PERM_COPY),
    "modify": ("Inhalt ändern", pymupdf.PDF_PERM_MODIFY),
    "annotate": ("Kommentieren", pymupdf.PDF_PERM_ANNOTATE),
    "forms": ("Formulare ausfüllen", pymupdf.PDF_PERM_FORM),
    "assemble": ("Seiten einfügen, drehen, löschen", pymupdf.PDF_PERM_ASSEMBLE),
    "accessibility": ("Barrierefreiheit (Vorlesen)", pymupdf.PDF_PERM_ACCESSIBILITY),
}


@dataclass
class Encryption:
    """Verschlüsselung beim Speichern. user_pw öffnet das Dokument, owner_pw erlaubt alles."""

    user_pw: str = ""
    owner_pw: str = ""
    allowed: set[str] = field(default_factory=lambda: set(PERMISSIONS))

    def validate(self) -> None:
        if not self.user_pw and not self.owner_pw:
            raise FuchsError("Bitte mindestens ein Passwort angeben.")
        if not self.owner_pw and self.allowed != set(PERMISSIONS):
            raise FuchsError(
                "Für eingeschränkte Berechtigungen ist ein Berechtigungs-Passwort nötig."
            )

    def permission_bits(self) -> int:
        bits = 0
        for key in self.allowed:
            bits |= PERMISSIONS[key][1]
        return bits

    def save_kwargs(self) -> dict:
        self.validate()
        owner = self.owner_pw or self.user_pw
        return {
            "encryption": pymupdf.PDF_ENCRYPT_AES_256,
            "owner_pw": owner,
            "user_pw": self.user_pw,
            "permissions": self.permission_bits(),
        }


def describe_permissions(doc: pymupdf.Document) -> list[tuple[str, bool]]:
    perms = doc.permissions
    return [(label, bool(perms & bits)) for label, bits in PERMISSIONS.values()]


# ---- Digitale Signaturen ----------------------------------------------------------------

for _name in ("pyhanko", "pyhanko_certvalidator"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)
# pyHanko importiert DSA-Typen; PDFuchs signiert nur mit RSA/ECDSA
warnings.filterwarnings("ignore", message="DSA is deprecated")


@dataclass
class SignRequest:
    pfx: Path
    password: str
    field_name: str  # vorhandenes leeres Feld oder Name des neuen Felds
    page: int = 0
    box: tuple[float, float, float, float] | None = None  # PDF-Koordinaten (to_pdf_box)
    reason: str = ""
    location: str = ""
    contact: str = ""
    visible: bool = True
    doc_password: str | None = None


def load_signer(pfx: Path | bytes, password: str):
    from pyhanko.sign import signers

    data = pfx if isinstance(pfx, bytes) else Path(pfx).read_bytes()
    try:
        signer = signers.SimpleSigner.load_pkcs12_data(
            data, other_certs=None, passphrase=password.encode("utf-8") if password else None
        )
    except Exception as exc:
        raise FuchsError(
            "Die Zertifikatsdatei konnte nicht geöffnet werden. Ist das Passwort richtig?",
            detail=str(exc),
        ) from exc
    if signer is None or signer.signing_cert is None:
        raise FuchsError("Die Datei enthält kein Zertifikat mit privatem Schlüssel.")
    return signer


def certificate_summary(signer) -> str:
    cert = signer.signing_cert
    subject = cert.subject.human_friendly
    until = cert["tbs_certificate"]["validity"]["not_after"].native
    return f"{subject} (gültig bis {until:%d.%m.%Y})"


def _fix_direct_encrypt_dict(writer) -> None:
    """MuPDF schreibt das /Encrypt-Wörterbuch direkt in den Trailer; pyHanko erwartet ein
    indirektes Objekt (Vergleich über ``idnum``). Ein direktes Wörterbuch ist nie ein
    eigenes Objekt, deshalb genügt eine Nummer, die kein Objekt hat."""
    from pyhanko.pdf_utils import generic

    enc = getattr(writer, "_encrypt", None)
    if isinstance(enc, generic.DictionaryObject) and not hasattr(enc, "idnum"):

        class _DirectEncrypt(generic.DictionaryObject):
            idnum = -1

        writer._encrypt = _DirectEncrypt(enc)


def to_pdf_box(page: pymupdf.Page, rect) -> tuple[float, float, float, float]:
    """Unrotiertes MuPDF-Rechteck → PDF-Koordinaten (Ursprung unten links, inkl. CropBox)."""
    r = (pymupdf.Rect(rect) * ~page.transformation_matrix).normalize()
    return (r.x0, r.y0, r.x1, r.y1)


def sign_pdf(data: bytes, req: SignRequest) -> bytes:
    """PDF-Bytes signieren (als inkrementelle Ergänzung, ältere Signaturen bleiben gültig)."""
    from pyhanko import stamp
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers

    signer = load_signer(req.pfx, req.password)
    try:
        writer = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
        if writer.prev.encrypted:
            if not req.doc_password:
                raise FuchsError(
                    "Das Dokument ist verschlüsselt; bitte zuerst das Passwort eingeben."
                )
            writer.encrypt(req.doc_password)
            _fix_direct_encrypt_dict(writer)
        existing = {name: filled for name, filled, _ref in fields.enumerate_sig_fields(writer)}
    except FuchsError:
        raise
    except Exception as exc:
        raise FuchsError("Das Dokument kann nicht signiert werden.", detail=str(exc)) from exc
    if existing.get(req.field_name):
        raise FuchsError(f"Das Feld „{req.field_name}“ ist bereits signiert.")
    new_field = None
    if req.field_name not in existing:
        box = req.box if (req.visible and req.box is not None) else (0, 0, 0, 0)
        new_field = fields.SigFieldSpec(req.field_name, on_page=req.page, box=box)
    meta = signers.PdfSignatureMetadata(
        field_name=req.field_name,
        reason=req.reason or None,
        location=req.location or None,
        contact_info=req.contact or None,
        md_algorithm="sha256",
    )
    style = stamp.TextStampStyle(
        stamp_text="Digital signiert von\n%(signer)s\n%(ts)s",
        timestamp_format="%d.%m.%Y %H:%M:%S %Z",
    )
    out = io.BytesIO()
    try:
        signers.PdfSigner(
            meta, signer=signer, stamp_style=style, new_field_spec=new_field
        ).sign_pdf(writer, output=out)
    except Exception as exc:
        raise FuchsError("Das Signieren ist fehlgeschlagen.", detail=str(exc)) from exc
    return out.getvalue()


@dataclass
class SignatureStatus:
    field_name: str
    signer: str
    signed_at: _dt.datetime | None
    intact: bool  # Inhalt seit dem Signieren unverändert (kryptografisch)
    valid: bool  # Signatur mathematisch gültig
    trusted: bool  # Zertifikat führt zu einer vertrauenswürdigen Stammzertifizierungsstelle
    covers_all: bool  # Signatur deckt die ganze Datei ab (danach nichts mehr geändert)
    modification: str  # Art späterer Änderungen
    reason: str = ""
    location: str = ""
    error: str = ""

    @property
    def summary(self) -> str:
        if self.error:
            return f"Prüfung nicht möglich: {self.error}"
        if not self.intact or not self.valid:
            return "UNGÜLTIG – das Dokument wurde nach dem Signieren verändert"
        parts = ["Gültig"]
        parts.append(
            "Zertifikat vertrauenswürdig"
            if self.trusted
            else "Zertifikat nicht vertrauenswürdig (z. B. selbstsigniert)"
        )
        if not self.covers_all:
            parts.append(f"danach geändert: {self.modification}")
        return " · ".join(parts)


MODIFICATION_NAMES = {
    "NONE": "keine",
    "LTA_UPDATES": "nur Langzeit-Validierungsdaten",
    "FORM_FILLING": "Formular ausgefüllt / weitere Signaturen",
    "ANNOTATIONS": "Kommentare hinzugefügt",
    "OTHER": "Inhalt verändert",
}


def windows_trust_roots() -> list:
    """Stammzertifikate aus dem Windows-Zertifikatsspeicher (leer auf anderen Systemen)."""
    from asn1crypto import x509 as ax

    roots = []
    enum = getattr(ssl, "enum_certificates", None)
    if enum is None:
        return roots
    for store in ("ROOT", "CA"):
        try:
            entries = enum(store)
        except OSError:
            continue
        for der, encoding, _trust in entries:
            if encoding != "x509_asn":
                continue
            try:
                roots.append(ax.Certificate.load(der))
            except Exception:
                continue
    return roots


def verify_signatures(
    data: bytes, extra_roots: list | None = None, password: str | None = None
) -> list[SignatureStatus]:
    """Alle Signaturen prüfen (offline; Sperrlisten werden nicht abgefragt)."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext

    try:
        reader = PdfFileReader(io.BytesIO(data), strict=False)
        if reader.encrypted and password:
            reader.decrypt(password)
        sigs = list(reader.embedded_signatures)
    except Exception as exc:
        raise FuchsError("Die Signaturen konnten nicht gelesen werden.", detail=str(exc)) from exc
    roots = windows_trust_roots() + list(extra_roots or [])
    vc = ValidationContext(trust_roots=roots, allow_fetching=False)
    out = []
    for sig in sigs:
        name = sig.field_name or "Signatur"
        try:
            st = validate_pdf_signature(sig, vc)
            mod = getattr(st.modification_level, "name", str(st.modification_level))
            cov = getattr(st.coverage, "name", str(st.coverage))
            sig_obj = sig.sig_object
            out.append(
                SignatureStatus(
                    field_name=name,
                    signer=st.signing_cert.subject.human_friendly if st.signing_cert else "?",
                    signed_at=st.signer_reported_dt,
                    intact=bool(st.intact),
                    valid=bool(st.valid),
                    trusted=bool(st.trusted),
                    covers_all=cov == "ENTIRE_FILE",
                    modification=MODIFICATION_NAMES.get(mod, mod),
                    reason=str(sig_obj.get("/Reason", "") or ""),
                    location=str(sig_obj.get("/Location", "") or ""),
                )
            )
        except Exception as exc:
            out.append(
                SignatureStatus(name, "?", None, False, False, False, False, "", error=str(exc))
            )
    return out


def has_signatures(doc: pymupdf.Document) -> bool:
    from pdfuchs.core.forms import list_fields

    return any(f.kind == "signature" and f.signed for f in list_fields(doc))
