"""Formularfelder: lesen, ausfüllen, anlegen, löschen, reduzieren (flatten)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

from pdfuchs.core.errors import FuchsError

KINDS = {
    pymupdf.PDF_WIDGET_TYPE_TEXT: "text",
    pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
    pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "radio",
    pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "combobox",
    pymupdf.PDF_WIDGET_TYPE_LISTBOX: "listbox",
    pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "signature",
    pymupdf.PDF_WIDGET_TYPE_BUTTON: "button",
}
KIND_NAMES = {
    "text": "Textfeld",
    "checkbox": "Kontrollkästchen",
    "radio": "Optionsfeld",
    "combobox": "Auswahlliste",
    "listbox": "Liste",
    "signature": "Signaturfeld",
    "button": "Schaltfläche",
}
NAME_BASE = {
    "text": "Text",
    "checkbox": "Kontrollkaestchen",
    "radio": "Option",
    "combobox": "Auswahl",
    "signature": "Unterschrift",
}
FF_READONLY = 1
FF_MULTILINE = 1 << 12
FF_NO_TOGGLE_OFF = 1 << 14
FF_RADIO = 1 << 15
FF_COMB = 1 << 24


@dataclass
class FieldInfo:
    page: int
    xref: int
    name: str
    kind: str
    value: str
    rect: tuple[float, float, float, float]  # unrotiert
    options: list[str] = field(default_factory=list)
    on_state: str = ""
    readonly: bool = False
    multiline: bool = False
    signed: bool = False
    fontsize: float = 0.0  # 0 = automatisch
    comb: int = 0  # Zeichenkästchen (Kamm): Anzahl, sonst 0

    @property
    def label(self) -> str:
        return KIND_NAMES.get(self.kind, "Feld")

    @property
    def checked(self) -> bool:
        return self.kind in ("checkbox", "radio") and self.value not in ("", "Off", "None", "False")


def _info(page: pymupdf.Page, w: pymupdf.Widget) -> FieldInfo:
    kind = KINDS.get(w.field_type, "button")
    on = ""
    if kind in ("checkbox", "radio"):
        try:
            on = str(w.on_state() or "")
        except Exception:
            on = ""
    value = w.field_value
    if isinstance(value, bool):
        value = on if value else "Off"
    flags = w.field_flags or 0
    signed = False
    if kind == "signature":
        doc = page.parent
        signed = doc.xref_get_key(_field_xref(doc, w.xref), "V")[0] not in ("null", "")
    return FieldInfo(
        page=page.number,
        xref=w.xref,
        name=w.field_name or "",
        kind=kind,
        value="" if value is None else str(value),
        rect=tuple(w.rect),
        options=list(w.choice_values or []),
        on_state=on,
        readonly=bool(flags & FF_READONLY),
        multiline=bool(flags & FF_MULTILINE),
        signed=signed,
        fontsize=float(w.text_fontsize or 0),
        comb=int(w.text_maxlen or 0) if flags & FF_COMB else 0,
    )


def page_fields(page: pymupdf.Page) -> list[FieldInfo]:
    return [_info(page, w) for w in page.widgets()]


def list_fields(doc: pymupdf.Document) -> list[FieldInfo]:
    out: list[FieldInfo] = []
    if not doc.is_form_pdf:
        return out
    for page in doc:
        out.extend(page_fields(page))
    return out


def _widget(page: pymupdf.Page, xref: int) -> pymupdf.Widget:
    for w in page.widgets():
        if w.xref == xref:
            return w
    raise FuchsError("Das Formularfeld wurde nicht gefunden. Wurde es gelöscht?")


def field_at(page: pymupdf.Page, point: tuple[float, float]) -> FieldInfo | None:
    p = pymupdf.Point(point)
    hits = [w for w in page.widgets() if pymupdf.Rect(w.rect).contains(p)]
    if not hits:
        return None
    w = min(hits, key=lambda w: w.rect.width * w.rect.height)
    return _info(page, w)


def set_value(page: pymupdf.Page, xref: int, value: str | bool) -> FieldInfo:
    """Wert eines Felds setzen. Checkbox/Radio: True/False (Radio: True wählt dieses Feld)."""
    w = _widget(page, xref)
    kind = KINDS.get(w.field_type, "button")
    if kind in ("signature", "button"):
        raise FuchsError("Dieses Feld lässt sich nicht ausfüllen.")
    if w.field_flags and w.field_flags & FF_READONLY:
        raise FuchsError(f"Das Feld „{w.field_name}“ ist schreibgeschützt.")
    if kind in ("checkbox", "radio"):
        on = w.on_state()
        if kind == "radio" and not on:
            raise FuchsError("Dieses Optionsfeld hat keinen gültigen Ein-Zustand.")
        checked = value if isinstance(value, bool) else str(value) not in ("", "Off", "False")
        if kind == "radio" and not checked:
            return _info(page, w)  # Radio wird durch Wählen eines anderen abgewählt
        w.field_value = on if checked else "Off"
        if kind == "checkbox":
            w.field_value = bool(checked)
    elif kind in ("combobox", "listbox"):
        w.field_value = str(value)
    else:
        w.field_value = str(value)
    w.update()
    return _info(page, _widget(page, xref))


# ---- Felder anlegen -------------------------------------------------------------


def existing_names(doc: pymupdf.Document) -> set[str]:
    return {f.name for f in list_fields(doc)}


def unique_name(doc: pymupdf.Document, kind: str) -> str:
    names = existing_names(doc)
    base = NAME_BASE.get(kind, "Feld")
    i = 1
    while f"{base}{i}" in names:
        i += 1
    return f"{base}{i}"


def _check_name(doc: pymupdf.Document, name: str, kind: str) -> str:
    name = name.strip()
    if not name:
        raise FuchsError("Bitte einen Feldnamen angeben.")
    if "." in name:
        raise FuchsError("Feldnamen dürfen keinen Punkt enthalten.")
    for f in list_fields(doc):
        if f.name == name and not (kind == "radio" and f.kind == "radio"):
            raise FuchsError(f"Ein Feld mit dem Namen „{name}“ gibt es schon.")
    return name


def _new_widget(kind_const: int, rect, name: str) -> pymupdf.Widget:
    w = pymupdf.Widget()
    w.field_type = kind_const
    w.rect = pymupdf.Rect(rect)
    w.field_name = name
    w.border_color = (0.45, 0.45, 0.5)
    w.border_width = 0.8
    w.fill_color = (0.96, 0.97, 1.0)
    w.text_font = "Helv"
    w.text_fontsize = 0  # automatisch
    return w


def add_text_field(
    page: pymupdf.Page, rect, name: str, multiline: bool = False, value: str = ""
) -> int:
    name = _check_name(page.parent, name, "text")
    w = _new_widget(pymupdf.PDF_WIDGET_TYPE_TEXT, rect, name)
    if multiline:
        w.field_flags = FF_MULTILINE
    w.field_value = value
    return page.add_widget(w).xref


def add_checkbox(page: pymupdf.Page, rect, name: str, checked: bool = False) -> int:
    name = _check_name(page.parent, name, "checkbox")
    w = _new_widget(pymupdf.PDF_WIDGET_TYPE_CHECKBOX, rect, name)
    w.field_value = checked
    return page.add_widget(w).xref


def _pdf_name(value: str) -> str:
    v = value.strip()
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("Ä", "Ae"),
        ("Ö", "Oe"),
        ("Ü", "Ue"),
        ("ß", "ss"),
    ):
        v = v.replace(a, b)
    v = re.sub(r"[^A-Za-z0-9_-]", "_", v)
    return v or "Option"


def add_radio_button(page: pymupdf.Page, rect, group: str, value: str) -> int:
    """Optionsfeld zu einer (neuen oder bestehenden) Gruppe hinzufügen.

    PyMuPDF legt alle Knöpfe mit demselben Ein-Zustand an; hier bekommt jeder Knopf einen
    eigenen Exportwert, damit die Auswahl innerhalb der Gruppe exklusiv ist."""
    doc = page.parent
    group = _check_name(doc, group, "radio")
    export = _pdf_name(value)
    taken = {f.on_state for f in list_fields(doc) if f.kind == "radio" and f.name == group}
    if export in taken:
        raise FuchsError(f"Die Gruppe „{group}“ hat schon eine Option „{value}“.")
    w = _new_widget(pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON, rect, group)
    w.field_value = True
    xref = page.add_widget(w).xref
    ap = doc.xref_get_key(xref, "AP/N")[1]
    refs = dict(re.findall(r"/([^\s/<>\[\]]+)\s+(\d+ 0 R)", ap))
    on_ref = next((r for k, r in refs.items() if k != "Off"), None)
    off_ref = refs.get("Off")
    if not on_ref or not off_ref:
        raise FuchsError("Das Optionsfeld konnte nicht angelegt werden.", detail=ap)
    doc.xref_set_key(xref, "AP/N", f"<</Off {off_ref}/{export} {on_ref}>>")
    doc.xref_set_key(xref, "AS", "/Off")
    parent = doc.xref_get_key(xref, "Parent")
    target = int(parent[1].split()[0]) if parent[0] == "xref" else xref
    doc.xref_set_key(target, "Ff", str(FF_RADIO | FF_NO_TOGGLE_OFF))
    if not taken:
        doc.xref_set_key(target, "V", "/Off")
    return xref


def add_combobox(
    page: pymupdf.Page, rect, name: str, options: list[str], value: str | None = None
) -> int:
    name = _check_name(page.parent, name, "combobox")
    opts = [o.strip() for o in options if o.strip()]
    if not opts:
        raise FuchsError("Bitte mindestens einen Eintrag für die Auswahlliste angeben.")
    w = _new_widget(pymupdf.PDF_WIDGET_TYPE_COMBOBOX, rect, name)
    w.choice_values = opts
    w.field_value = value if value in opts else opts[0]
    return page.add_widget(w).xref


def add_signature_field(page: pymupdf.Page, rect, name: str) -> int:
    name = _check_name(page.parent, name, "signature")
    w = _new_widget(pymupdf.PDF_WIDGET_TYPE_SIGNATURE, rect, name)
    w.fill_color = (1.0, 0.98, 0.9)
    return page.add_widget(w).xref


def delete_field(page: pymupdf.Page, xref: int) -> None:
    page.delete_widget(_widget(page, xref))


def _field_xref(doc: pymupdf.Document, widget_xref: int) -> int:
    """Objekt, das die Feld-Einträge (T, V, Opt …) trägt: das Widget selbst oder sein Elternfeld.
    PyMuPDF 2.x legt neue Felder als Elternfeld mit einem Widget-Kind an."""
    if doc.xref_get_key(widget_xref, "T")[0] != "null":
        return widget_xref
    parent = doc.xref_get_key(widget_xref, "Parent")
    if parent[0] == "xref":
        return int(parent[1].split()[0])
    return widget_xref


def _pdf_array(values: list[str]) -> str:
    return "[" + " ".join(pymupdf.get_pdf_str(v) for v in values) + "]"


def rename_field(page: pymupdf.Page, xref: int, name: str) -> None:
    """Feld umbenennen. Bei Optionsfeldern wird die ganze Gruppe umbenannt."""
    w = _widget(page, xref)
    name = name.strip()
    if w.field_name == name:
        return
    doc = page.parent
    _check_name(doc, name, "")
    doc.xref_set_key(_field_xref(doc, xref), "T", pymupdf.get_pdf_str(name))


def set_options(page: pymupdf.Page, xref: int, options: list[str]) -> None:
    """Einträge einer Auswahlliste ersetzen; ist der bisherige Wert nicht mehr dabei, wird der
    erste Eintrag gewählt."""
    w = _widget(page, xref)
    opts = [o.strip() for o in options if o.strip()]
    if not opts:
        raise FuchsError("Bitte mindestens einen Eintrag angeben.")
    value = w.field_value if w.field_value in opts else opts[0]
    doc = page.parent
    target = _field_xref(doc, xref)
    doc.xref_set_key(target, "Opt", _pdf_array(opts))
    doc.xref_set_key(target, "V", pymupdf.get_pdf_str(value))
    # update() schreibt Opt/V ans Widget und erzeugt das Erscheinungsbild neu; beide Stellen
    # tragen danach dieselben Werte
    w.choice_values = opts
    w.field_value = value
    w.update()


def flatten(doc: pymupdf.Document, include_comments: bool = False) -> int:
    """Formularfelder (optional auch Kommentare) fest in den Seiteninhalt einbrennen.

    Gibt die Anzahl der eingebrannten Felder zurück."""
    count = len(list_fields(doc))
    if count == 0 and not include_comments:
        raise FuchsError("Das Dokument enthält keine Formularfelder.")
    doc.bake(annots=include_comments, widgets=True)
    return count
