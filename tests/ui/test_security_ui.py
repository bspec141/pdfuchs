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
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from pdfuchs.core import forms, ocr
from pdfuchs.core import security as sec
from pdfuchs.ui import security_dialogs as sd
from pdfuchs.ui.main_window import MainWindow
from pdfuchs.ui.settings import Settings


@pytest.fixture
def win(qtbot, monkeypatch):
    errors: list[str] = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, exc: errors.append(exc.user_message))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    w = MainWindow(Settings())
    w.errors = errors
    w.resize(1300, 900)
    w.show()
    qtbot.waitExposed(w)
    try:
        yield w
    finally:
        for tab in w.document_tabs():
            tab.session.dirty = False
        w.close()
        w.deleteLater()


def _open(win, fixtures, tmp_path, name):
    p = tmp_path / name
    shutil.copy(fixtures / name, p)
    (t,) = win.open_paths([p])
    t.view.set_zoom(1.0)
    t.view.go_to_page(0)
    return t


def vp(tab, x, y, page=0) -> QPoint:
    c = tab.view.visual_to_content(page, x, y)
    return QPoint(
        round(c.x() - tab.view.horizontalScrollBar().value()),
        round(c.y() - tab.view.verticalScrollBar().value()),
    )


def drag(tab, a, b):
    w = tab.view.viewport()
    pa, pb = vp(tab, *a), vp(tab, *b)
    QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pa)
    for i in range(1, 7):
        QTest.mouseMove(w, pa + (pb - pa) * (i / 6))
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pb)


def text(tab, page=0) -> str:
    with tab.session.lock:
        return tab.session.doc[page].get_text().replace("\xa0", " ")


@pytest.fixture(scope="module")
def pfx_path(tmp_path_factory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "UI Tester")])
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
    data = pkcs12.serialize_key_and_certificates(
        b"ui", key, cert, None, serialization.BestAvailableEncryption(b"pw")
    )
    p = tmp_path_factory.mktemp("pfx") / "ui.pfx"
    p.write_bytes(data)
    return p


def test_redact_tool_and_apply(win, fixtures, tmp_path):
    tab = _open(win, fixtures, tmp_path, "edit.pdf")
    win.set_tool("redact")
    assert "endgültig" in tab.annot_panel.subtitle.text()
    drag(tab, (70, 70), (300, 96))  # Überschrift "Angebot Nr. 42"
    with tab.session.lock:
        assert sec.pending_redactions(tab.session.doc) == 1
    assert "Nr. 42" in text(tab)  # nur markiert
    win.act_apply_redactions.trigger()
    assert "Nr. 42" not in text(tab)
    assert "Mit freundlichen" in text(tab)
    win.act_undo.trigger()
    assert "Nr. 42" in text(tab)
    win.act_redo.trigger()
    win.save()
    assert "Nr. 42" not in pymupdf.open(tab.session.path)[0].get_text()
    assert not win.errors


def test_redact_search_dialog(win, fixtures, tmp_path, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "edit.pdf")

    def fake_exec(self):
        self.term.setText("Franken")
        return True

    monkeypatch.setattr(sd.RedactSearchDialog, "exec", fake_exec)
    win.act_redact_search.trigger()
    with tab.session.lock:
        assert sec.pending_redactions(tab.session.doc) == 1
    win.act_apply_redactions.trigger()
    assert "Franken" not in text(tab)
    assert not win.errors


def test_scrub_and_password(win, fixtures, tmp_path, monkeypatch):
    tab = _open(win, fixtures, tmp_path, "text.pdf")
    with tab.session.lock:
        tab.session.doc.set_metadata({"author": "Geheim Person"})
    monkeypatch.setattr(sd.ScrubDialog, "exec", lambda self: True)
    win.act_scrub.trigger()

    def pw_exec(self):
        self.user_pw.setText("lesen")
        self.user_pw2.setText("lesen")
        self.owner_pw.setText("chef")
        self.owner_pw2.setText("chef")
        self.perms["copy"].setChecked(False)
        return True

    monkeypatch.setattr(sd.PasswordDialog, "exec", pw_exec)
    win.act_password.trigger()
    assert tab.session.dirty and tab.title.startswith("●")
    assert win.save()
    data = tab.session.path.read_bytes()
    assert b"Geheim Person" not in data
    d = pymupdf.open("pdf", data)
    assert d.needs_pass and d.authenticate("lesen")
    assert not d.permissions & pymupdf.PDF_PERM_COPY
    # Rückgängig nach dem Verschlüsseln funktioniert weiter
    win.rotate_pages(90)
    win.act_undo.trigger()
    assert not win.errors


def test_password_dialog_validation(qtbot):
    dlg = sd.PasswordDialog(False)
    qtbot.addWidget(dlg)
    dlg.user_pw.setText("a")
    dlg.user_pw2.setText("b")
    with pytest.raises(sec.FuchsError, match="stimmen nicht"):
        dlg.result_encryption()
    dlg.user_pw2.setText("a")
    dlg.perms["print"].setChecked(False)
    with pytest.raises(sec.FuchsError, match="Berechtigungs-Passwort"):
        dlg.result_encryption()
    assert not dlg.remove.isEnabled()


def test_sign_new_field_by_drawing(win, fixtures, tmp_path, monkeypatch, pfx_path):
    tab = _open(win, fixtures, tmp_path, "edit.pdf")

    def sign_exec(self):
        assert self.new_field
        self.pfx.setText(str(pfx_path))
        self.password.setText("pw")
        self.reason.setText("Freigabe")
        return True

    monkeypatch.setattr(sd.SignDialog, "exec", sign_exec)
    win.set_tool("sign")
    drag(tab, (320, 600), (520, 660))
    assert not win.errors, win.errors
    assert tab.session.signed and not tab.session.dirty
    st = sec.verify_signatures(tab.session.path.read_bytes())
    assert st[0].intact and st[0].valid and st[0].reason == "Freigabe"
    assert win.settings.last_pfx == str(pfx_path)
    with tab.session.lock:
        f = next(x for x in forms.list_fields(tab.session.doc) if x.kind == "signature")
    r = pymupdf.Rect(f.rect)
    assert abs(r.x0 - 320) < 2 and abs(r.y1 - 660) < 2

    # Prüfdialog zeigt die Signatur
    shown = {}
    monkeypatch.setattr(
        sd.SignatureListDialog,
        "exec",
        lambda self: shown.setdefault("n", self.tree.topLevelItemCount()),
    )
    win.act_verify.trigger()
    assert shown["n"] == 1

    # Änderung + Speichern warnt; "Abbrechen" lässt die Datei unberührt
    before = tab.session.path.read_bytes()
    win.rotate_pages(90)
    monkeypatch.setattr(type(win), "confirm_save_signed", lambda self, t: False)
    assert not win.save()
    assert tab.session.path.read_bytes() == before


def test_sign_existing_field_by_click(win, fixtures, tmp_path, monkeypatch, pfx_path):
    src = tmp_path / "feld.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Bitte unterschreiben")
    forms.add_signature_field(page, (72, 300, 272, 360), "Kunde")
    doc.save(src)
    (tab,) = win.open_paths([src])
    tab.view.set_zoom(1.0)
    tab.view.go_to_page(0)

    def sign_exec(self):
        assert not self.new_field and self.field.currentText() == "Kunde"
        self.pfx.setText(str(pfx_path))
        self.password.setText("pw")
        return True

    monkeypatch.setattr(sd.SignDialog, "exec", sign_exec)
    win.set_tool("select")
    w = tab.view.viewport()
    QTest.mouseClick(
        w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(tab, 150, 330)
    )
    assert not win.errors, win.errors
    st = sec.verify_signatures(src.read_bytes())
    assert [s.field_name for s in st] == ["Kunde"] and st[0].intact


def test_sign_wrong_password_reprompts(win, fixtures, tmp_path, monkeypatch, pfx_path):
    tab = _open(win, fixtures, tmp_path, "edit.pdf")
    calls = []

    def sign_exec(self):
        calls.append(1)
        if len(calls) > 1:
            return False  # zweiter Versuch: Abbrechen
        self.pfx.setText(str(pfx_path))
        self.password.setText("falsch")
        return True

    monkeypatch.setattr(sd.SignDialog, "exec", sign_exec)
    assert not win.sign_document(tab, None, 0, pymupdf.Rect(300, 600, 500, 660))
    assert len(calls) == 2 and any("Passwort" in e for e in win.errors)
    assert not tab.session.signed


@pytest.mark.skipif("deu" not in ocr.available_languages(), reason="Sprachdaten fehlen")
def test_ocr_runs_in_background(win, fixtures, tmp_path, monkeypatch, qtbot):
    tab = _open(win, fixtures, tmp_path, "scan.pdf")
    monkeypatch.setattr(sd.OcrDialog, "exec", lambda self: True)
    assert "Zürich" not in text(tab)
    win.act_ocr.trigger()
    qtbot.waitUntil(lambda: getattr(win, "_ocr_job", None) is None, timeout=60000)
    assert not win.errors, win.errors
    assert "Zürich" in text(tab) and "Vertrag" in text(tab, 1)
    assert tab.session.undo_label == "Texterkennung"
    # Suche findet den erkannten Text
    with tab.session.lock:
        assert tab.session.doc[0].search_for("4711")
    win.act_undo.trigger()
    assert "Zürich" not in text(tab)


def test_new_menus_present(win):
    titles = [a.text() for a in win.menuBar().actions()]
    assert "&Sicherheit" in titles
    labels = [a.text() for a in win.security_menu.actions() if a.text()]
    assert "Schwärzen" in labels and "Texterkennung (&OCR) …" in labels
