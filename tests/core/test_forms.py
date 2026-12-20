from __future__ import annotations

import pymupdf
import pytest

from pdfuchs.core import forms
from pdfuchs.core.errors import FuchsError


def _reload(doc):
    return pymupdf.open("pdf", doc.tobytes())


@pytest.fixture
def form_doc():
    d = pymupdf.open()
    p = d.new_page()
    forms.add_text_field(p, (72, 72, 272, 92), "Name")
    forms.add_text_field(p, (72, 100, 272, 160), "Bemerkung", multiline=True)
    forms.add_checkbox(p, (72, 170, 86, 184), "Agb")
    for i, v in enumerate(["Rot", "Grün", "Blau"]):
        forms.add_radio_button(p, (72 + 30 * i, 200, 86 + 30 * i, 214), "Farbe", v)
    forms.add_combobox(p, (72, 230, 200, 250), "Land", ["Schweiz", "Deutschland", "Österreich"])
    forms.add_signature_field(p, (72, 270, 272, 320), "Unterschrift")
    d = _reload(d)
    yield d
    d.close()


def test_create_all_kinds(form_doc):
    fields = forms.list_fields(form_doc)
    kinds = [(f.name, f.kind) for f in fields]
    assert kinds == [
        ("Name", "text"),
        ("Bemerkung", "text"),
        ("Agb", "checkbox"),
        ("Farbe", "radio"),
        ("Farbe", "radio"),
        ("Farbe", "radio"),
        ("Land", "combobox"),
        ("Unterschrift", "signature"),
    ]
    radios = [f for f in fields if f.kind == "radio"]
    assert [r.on_state for r in radios] == ["Rot", "Gruen", "Blau"]
    assert not any(r.checked for r in radios)
    assert next(f for f in fields if f.name == "Bemerkung").multiline
    land = next(f for f in fields if f.name == "Land")
    assert land.options == ["Schweiz", "Deutschland", "Österreich"] and land.value == "Schweiz"
    assert not next(f for f in fields if f.kind == "signature").signed


def test_fill_text_checkbox_combobox(form_doc):
    p = form_doc[0]
    by = {f.name: f for f in forms.page_fields(p)}
    forms.set_value(p, by["Name"].xref, "Grüezi Müller")
    forms.set_value(p, by["Agb"].xref, True)
    forms.set_value(p, by["Land"].xref, "Österreich")
    d2 = _reload(form_doc)
    by2 = {f.name: f for f in forms.page_fields(d2[0])}
    assert by2["Name"].value == "Grüezi Müller"
    assert by2["Agb"].checked
    assert by2["Land"].value == "Österreich"
    forms.set_value(d2[0], by2["Agb"].xref, False)
    assert not {f.name: f for f in forms.page_fields(d2[0])}["Agb"].checked


def test_radio_selection_is_exclusive(form_doc):
    p = form_doc[0]
    radios = [f for f in forms.page_fields(p) if f.kind == "radio"]
    forms.set_value(p, radios[1].xref, True)
    p = form_doc.reload_page(p)
    states = [f.checked for f in forms.page_fields(p) if f.kind == "radio"]
    assert states == [False, True, False]
    forms.set_value(p, radios[2].xref, True)
    d2 = _reload(form_doc)
    states = [f.checked for f in forms.page_fields(d2[0]) if f.kind == "radio"]
    assert states == [False, False, True]


def test_field_at_and_names(form_doc):
    p = form_doc[0]
    f = forms.field_at(p, (100, 80))
    assert f is not None and f.name == "Name"
    assert forms.field_at(p, (500, 700)) is None
    assert forms.unique_name(form_doc, "text") == "Text1"
    with pytest.raises(FuchsError, match="gibt es schon"):
        forms.add_text_field(p, (300, 72, 400, 92), "Name")
    with pytest.raises(FuchsError, match="schon eine Option"):
        forms.add_radio_button(p, (300, 200, 314, 214), "Farbe", "Rot")
    with pytest.raises(FuchsError):
        forms.add_combobox(p, (300, 230, 400, 250), "Leer", [" ", ""])


def test_signature_field_cannot_be_filled(form_doc):
    p = form_doc[0]
    sig = next(f for f in forms.page_fields(p) if f.kind == "signature")
    with pytest.raises(FuchsError):
        forms.set_value(p, sig.xref, "x")


def test_rename_options_delete(form_doc):
    p = form_doc[0]
    by = {f.name: f for f in forms.page_fields(p)}
    # wie in der App: jede Änderung arbeitet mit einer frisch geladenen Seite
    forms.rename_field(p, by["Name"].xref, "Vorname")
    p = form_doc.reload_page(p)
    forms.set_options(p, by["Land"].xref, ["Italien", "Frankreich"])
    p = form_doc.reload_page(p)
    forms.delete_field(p, by["Agb"].xref)
    d2 = _reload(form_doc)
    by2 = {f.name: f for f in forms.page_fields(d2[0])}
    assert "Vorname" in by2 and "Name" not in by2 and "Agb" not in by2
    assert by2["Land"].options == ["Italien", "Frankreich"] and by2["Land"].value == "Italien"


def test_flatten_keeps_values_as_content(form_doc):
    p = form_doc[0]
    by = {f.name: f for f in forms.page_fields(p)}
    forms.set_value(p, by["Name"].xref, "Anna Beispiel")
    n = forms.flatten(form_doc)
    assert n == 8
    d2 = _reload(form_doc)
    assert forms.list_fields(d2) == []
    assert "Anna Beispiel" in d2[0].get_text()


def test_flatten_without_fields_raises():
    d = pymupdf.open()
    d.new_page()
    with pytest.raises(FuchsError):
        forms.flatten(d)
