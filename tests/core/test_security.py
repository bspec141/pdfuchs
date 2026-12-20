from __future__ import annotations

import datetime as dt
import shutil

import pymupdf
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from pdfuchs.core import forms
from pdfuchs.core import security as sec
from pdfuchs.core.errors import FuchsError
from pdfuchs.core.session import DocumentSession


@pytest.fixture(scope="module")
def pfx_bytes() -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Signierer")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    pfx = pkcs12.serialize_key_and_certificates(
        b"test", key, cert, None, serialization.BestAvailableEncryption(b"geheim")
    )
    return pfx, cert.public_bytes(serialization.Encoding.DER)


@pytest.fixture
def pfx_file(tmp_path, pfx_bytes):
    p = tmp_path / "test.pfx"
    p.write_bytes(pfx_bytes[0])
    return p


def _all_text(doc) -> str:
    return "".join(p.get_text() for p in doc)


# ---- Schwärzen ---------------------------------------------------------------------------


def test_redaction_removes_text_really(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "edit.pdf")
    page = doc[0]
    hits = sec.find_text_rects(page, "Schweizer Franken")
    assert len(hits) == 1
    sec.mark_redaction(page, hits[0])
    assert sec.pending_redactions(doc) == 1
    assert "Schweizer" in page.get_text()  # vorgemerkt ist noch nichts entfernt
    assert sec.apply_redactions(doc) == 1
    out = tmp_path / "r.pdf"
    doc.save(out, garbage=3)
    again = pymupdf.open(out)
    text = _all_text(again)
    assert "Schweizer" not in text and "Franken" not in text
    assert "Mehrwertsteuer" in text  # der Rest bleibt
    # auch in den Rohdaten nicht mehr vorhanden
    raw = b"".join(again.xref_stream(x) or b"" for x in range(1, again.xref_length()))
    assert b"Schweizer" not in raw
    # schwarzer Balken sichtbar
    pix = again[0].get_pixmap(clip=hits[0] + (2, 2, -2, -2))
    assert max(pix.samples) < 60


def test_redaction_overwrites_image_pixels(fixtures):
    doc = pymupdf.open(fixtures / "edit.pdf")
    page = doc[0]
    img = page.get_image_info()[0]["bbox"]
    left_half = pymupdf.Rect(img[0], img[1], (img[0] + img[2]) / 2, img[3])
    sec.mark_redaction(page, left_half)
    sec.apply_redactions(doc)
    xref = doc.get_page_images(0)[0][0]
    pix = pymupdf.Pixmap(doc, xref)
    left = pix.pixel(2, pix.height // 2)
    right = pix.pixel(pix.width - 3, pix.height // 2)
    assert right[0] > 150 and right[1] < 100  # rechts noch rot
    assert not (left[0] > 150 and left[1] < 100)  # links im Bild selbst überschrieben


def test_search_redaction_patterns(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Kontakt: anna.muster@example.ch oder +41 79 123 45 67")
    page.insert_text((72, 160), "Büro 044 123 45 67")
    page.insert_text((72, 130), "IBAN CH93 0076 2011 6238 5295 7, Termin 12.03.2025")
    assert sec.mark_search_redactions(doc, sec.PATTERNS["email"][0], regex=True) == 1
    assert sec.mark_search_redactions(doc, sec.PATTERNS["phone"][0], regex=True) == 2
    assert sec.mark_search_redactions(doc, sec.PATTERNS["iban"][0], regex=True) == 1
    assert sec.mark_search_redactions(doc, sec.PATTERNS["date"][0], regex=True) == 1
    sec.apply_redactions(doc)
    text = doc[0].get_text()
    for gone in ("example", "123 45", "6238", "12.03", "044"):
        assert gone not in text
    assert "Kontakt" in text and "Termin" in text and "Büro" in text


def test_redaction_errors():
    doc = pymupdf.open()
    page = doc.new_page()
    with pytest.raises(FuchsError):
        sec.apply_redactions(doc)
    with pytest.raises(FuchsError):
        sec.find_text_rects(page, "  ")
    with pytest.raises(FuchsError):
        sec.find_text_rects(page, "([", regex=True)
    with pytest.raises(FuchsError):
        sec.mark_redaction(page, (10, 10, 10.5, 50))


def test_apply_redactions_keeps_comments(fixtures):
    doc = pymupdf.open(fixtures / "edit.pdf")
    page = doc[0]
    page.add_text_annot((400, 500), "Notiz bleibt")
    sec.mark_redaction(page, sec.find_text_rects(page, "Angebot Nr")[0])
    sec.apply_redactions(doc)
    doc.reload_page(page)
    kinds = [a.type[1] for a in doc[0].annots()]
    assert kinds == ["Text"]


# ---- Metadaten ---------------------------------------------------------------------------


def test_scrub_metadata(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Inhalt")
    doc.set_metadata({"author": "Max Muster", "title": "Geheim", "producer": "X"})
    doc.set_xml_metadata("<x:xmpmeta xmlns:x='adobe:ns:meta/'>Max Muster</x:xmpmeta>")
    doc.embfile_add("notiz.txt", b"vertraulich")
    out = tmp_path / "s.pdf"
    sec.scrub(doc, sec.ScrubOptions())
    doc.save(out, garbage=3)
    again = pymupdf.open(out)
    assert not any(again.metadata.get(k) for k in ("author", "title", "subject", "keywords"))
    assert again.get_xml_metadata() == ""
    assert again.embfile_count() == 0
    assert b"Max Muster" not in out.read_bytes()
    assert "Inhalt" in again[0].get_text()


# ---- Passwortschutz ----------------------------------------------------------------------


def test_encryption_aes256_with_permissions(fixtures, tmp_path):
    src = tmp_path / "e.pdf"
    shutil.copy(fixtures / "text.pdf", src)
    s = DocumentSession.open(src)
    s.set_encryption(sec.Encryption("öffnen", "chef", {"print", "accessibility"}))
    assert s.dirty and s.is_encrypted
    s.save()
    d = pymupdf.open("pdf", src.read_bytes())
    assert d.needs_pass
    assert d.authenticate("öffnen")
    assert "AES" in d.metadata["encryption"] and "256" in d.metadata["encryption"]
    assert d.permissions & pymupdf.PDF_PERM_PRINT
    assert not d.permissions & pymupdf.PDF_PERM_COPY
    assert not d.permissions & pymupdf.PDF_PERM_MODIFY
    d2 = pymupdf.open("pdf", src.read_bytes())
    assert d2.authenticate("chef") > d.authenticate("öffnen") - 1  # Besitzer
    assert not pymupdf.open("pdf", src.read_bytes()).authenticate("falsch")
    # weiteres Speichern behält den Schutz, Rückgängig funktioniert weiter
    s.modify("Seite drehen", lambda doc: doc[0].set_rotation(90))
    s.undo()
    s.save()
    assert pymupdf.open("pdf", src.read_bytes()).needs_pass
    # Schutz entfernen
    s.set_encryption("none")
    s.save()
    assert not pymupdf.open("pdf", src.read_bytes()).needs_pass
    s.close()


def test_encryption_validation():
    with pytest.raises(FuchsError):
        sec.Encryption("", "").validate()
    with pytest.raises(FuchsError):
        sec.Encryption("abc", "", {"print"}).validate()
    sec.Encryption("", "owner", {"print"}).validate()  # nur Berechtigungen, frei lesbar
    kw = sec.Encryption("u", "o", set()).save_kwargs()
    assert kw["encryption"] == pymupdf.PDF_ENCRYPT_AES_256 and kw["permissions"] == 0


def test_owner_only_encryption_opens_without_password(fixtures, tmp_path):
    src = tmp_path / "o.pdf"
    shutil.copy(fixtures / "text.pdf", src)
    s = DocumentSession.open(src)
    s.set_encryption(sec.Encryption("", "chef", {"print"}))
    s.save()
    s.close()
    d = pymupdf.open("pdf", src.read_bytes())
    assert not d.needs_pass and "AES" in (d.metadata["encryption"] or "")
    assert not d.permissions & pymupdf.PDF_PERM_MODIFY
    perms = dict(sec.describe_permissions(d))
    assert perms["Drucken"] and not perms["Inhalt ändern"]


# ---- Digitale Signaturen ---------------------------------------------------------------


def _signable(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Vertrag über 1000 Franken", fontsize=16)
    forms.add_signature_field(page, (72, 600, 272, 660), "Unterschrift")
    path = tmp_path / "vertrag.pdf"
    doc.save(path)
    return path


def test_sign_existing_field_and_verify(tmp_path, pfx_file, pfx_bytes):
    path = _signable(tmp_path)
    req = sec.SignRequest(pfx_file, "geheim", "Unterschrift", reason="Genehmigt", location="Bern")
    signed = sec.sign_pdf(path.read_bytes(), req)
    assert signed.startswith(path.read_bytes()[:20])
    st = sec.verify_signatures(signed)
    assert len(st) == 1
    s = st[0]
    assert s.field_name == "Unterschrift" and "Test Signierer" in s.signer
    assert s.intact and s.valid and s.covers_all
    assert not s.trusted  # selbstsigniert
    assert s.reason == "Genehmigt" and s.location == "Bern"
    assert "nicht vertrauenswürdig" in s.summary
    from asn1crypto import x509 as ax

    trusted = sec.verify_signatures(signed, extra_roots=[ax.Certificate.load(pfx_bytes[1])])
    assert trusted[0].trusted and trusted[0].summary.startswith("Gültig · Zertifikat vertr")
    m = pymupdf.open("pdf", signed)
    assert [f.signed for f in forms.list_fields(m)] == [True]


def test_sign_new_visible_field_and_detect_tampering(tmp_path, pfx_file):
    path = _signable(tmp_path)
    data = path.read_bytes()
    with pymupdf.open("pdf", data) as d:
        box = sec.to_pdf_box(d[0], (300, 80, 500, 140))
    assert box == pytest.approx((300, 702, 500, 762))
    req = sec.SignRequest(pfx_file, "geheim", "Freigabe", page=0, box=box)
    signed = sec.sign_pdf(data, req)
    m = pymupdf.open("pdf", signed)
    f = next(x for x in forms.list_fields(m) if x.name == "Freigabe")
    assert f.signed
    r = pymupdf.Rect(f.rect)
    assert abs(r.y0 - 80) < 1 and abs(r.x1 - 500) < 1  # MuPDF-Koordinaten korrekt
    # zweite Signatur im vorhandenen Feld: die erste bleibt gültig
    signed2 = sec.sign_pdf(signed, sec.SignRequest(pfx_file, "geheim", "Unterschrift"))
    st = {s.field_name: s for s in sec.verify_signatures(signed2)}
    assert st["Freigabe"].intact and not st["Freigabe"].covers_all
    assert st["Unterschrift"].intact and st["Unterschrift"].covers_all
    # nachträgliche Manipulation im signierten Bereich wird erkannt
    bad = bytearray(signed)
    i = bad.find(b"/MediaBox")
    bad[i + 1 : i + 2] = b"N"
    broken = sec.verify_signatures(bytes(bad))
    assert broken and not (broken[0].intact and broken[0].valid)
    assert "UNGÜLTIG" in broken[0].summary or broken[0].error


def test_sign_errors(tmp_path, pfx_file):
    path = _signable(tmp_path)
    with pytest.raises(FuchsError, match="Passwort"):
        sec.sign_pdf(path.read_bytes(), sec.SignRequest(pfx_file, "falsch", "Unterschrift"))
    signed = sec.sign_pdf(path.read_bytes(), sec.SignRequest(pfx_file, "geheim", "Unterschrift"))
    with pytest.raises(FuchsError, match="bereits signiert"):
        sec.sign_pdf(signed, sec.SignRequest(pfx_file, "geheim", "Unterschrift"))
    junk = tmp_path / "junk.pfx"
    junk.write_bytes(b"kein zertifikat")
    with pytest.raises(FuchsError):
        sec.load_signer(junk, "x")


def test_session_adopts_signed_file(tmp_path, pfx_file):
    path = _signable(tmp_path)
    s = DocumentSession.open(path)
    assert not s.signed
    s.modify("x", lambda d: d[0].set_rotation(0))
    signed = sec.sign_pdf(s.file_bytes(), sec.SignRequest(pfx_file, "geheim", "Unterschrift"))
    s.adopt_signed_file(signed)
    assert s.signed and not s.dirty and not s.can_undo
    assert path.read_bytes() == signed
    assert sec.verify_signatures(s.file_bytes())[0].intact
    s.close()


def test_sign_encrypted_document(tmp_path, pfx_file):
    path = _signable(tmp_path)
    s = DocumentSession.open(path)
    s.set_encryption(sec.Encryption("pw", "pw"))
    s.save()
    s.close()
    data = path.read_bytes()
    with pytest.raises(FuchsError, match="verschlüsselt"):
        sec.sign_pdf(data, sec.SignRequest(pfx_file, "geheim", "Unterschrift"))
    signed = sec.sign_pdf(
        data, sec.SignRequest(pfx_file, "geheim", "Unterschrift", doc_password="pw")
    )
    st = sec.verify_signatures(signed, password="pw")
    assert st[0].intact and st[0].valid
    d = pymupdf.open("pdf", signed)
    assert d.needs_pass and d.authenticate("pw")


def test_certificate_summary(pfx_file):
    signer = sec.load_signer(pfx_file, "geheim")
    assert "Test Signierer" in sec.certificate_summary(signer)
