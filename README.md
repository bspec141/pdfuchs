# Blatt

**Freier, quelloffener PDF-Editor für Windows.** Ohne Paywall, ohne Wasserzeichen, ohne Telemetrie.

![Blatt im dunklen Theme](docs/screenshots/start-dark.png)

<details>
<summary>Helles Theme</summary>

![Blatt im hellen Theme](docs/screenshots/start-light.png)

</details>

## Stand

Blatt wird in Phasen gebaut. Die Liste zeigt, was bereits funktioniert (✅) und was geplant ist.

- ✅ **Phase 0 – Grundgerüst:** eigenes Design mit dunklem und hellem Theme, eigene Icons,
  Fehlerbehandlung beim Öffnen beschädigter oder geschützter PDFs, CI, Installer-Build
- ⏳ **Phase 1 – Viewer & Seiten:** Tabs, Zoom, Drehen, Einzel-/Doppelseite, Volltextsuche,
  Gliederung, zuletzt geöffnet, Drag & Drop; Seiten einfügen, löschen, verschieben, drehen,
  extrahieren, zuschneiden; PDFs zusammenführen und teilen
- ⏳ **Phase 2 – Kommentare:** Hervorheben, Unterstreichen, Durchstreichen, Notizen, Textfeld,
  Freihand, Formen, Stempel, Messwerkzeuge, Kommentarliste, Undo/Redo
- ⏳ **Phase 3 – Bearbeiten & Formulare:** Text hinzufügen und bearbeiten, Bilder, Links,
  Kopf-/Fusszeilen, Seitenzahlen, Bates-Nummern, Wasserzeichen, Formulare ausfüllen und erstellen
- ⏳ **Phase 4 – Sicherheit & OCR:** echtes Schwärzen, Metadaten entfernen, AES-256-Passwortschutz,
  digitale Signaturen, OCR (Deutsch + Englisch)
- ⏳ **Phase 5 – Konvertieren & Werkzeuge:** PDF ↔ Bilder, PDF → Text, Komprimieren, Vergleichen,
  Stapelverarbeitung
- ⏳ **Phase 6 – Release 1.0**

## Installation

Den aktuellen Installer `Blatt-Setup-x.y.z.exe` gibt es unter
[Releases](https://github.com/bspec141/blatt/releases). Der Installer ist nicht code-signiert;
Windows SmartScreen zeigt deshalb beim ersten Start eine Warnung („Weitere Informationen“ →
„Trotzdem ausführen“).

## Aus dem Quellcode starten

Voraussetzung: Python 3.12 (64 Bit).

```powershell
git clone https://github.com/bspec141/blatt.git
cd blatt
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m blatt
```

## Tests und Lint

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
.\.venv\Scripts\python -m pytest
```

Die Test-PDFs in `tests/fixtures` werden mit `python tests/fixtures/make_fixtures.py` erzeugt.

## Installer bauen

Zusätzlich nötig: [Inno Setup 6](https://jrsoftware.org/isinfo.php) und optional Tesseract
(wird nach `packaging/tesseract` kopiert und dann mitgebündelt).

```powershell
.\.venv\Scripts\pyinstaller packaging/blatt.spec --noconfirm
iscc /DAppVersion=0.1.0 packaging\installer.iss
```

Der Installer liegt danach in `packaging\Output\`. Ein Tag `v*` baut ihn automatisch per
GitHub Actions und hängt ihn an ein Release.

## Architektur

- `src/blatt/core/` – PDF-Logik auf Basis von PyMuPDF, ohne Qt; vollständig mit pytest getestet
- `src/blatt/ui/` – Oberfläche mit PySide6, ruft nur `blatt.core` auf
- `tests/` – Tests für core (mit echten PDFs) und Smoke-Tests der Oberfläche (pytest-qt)
- `packaging/` – PyInstaller-Spec, Inno-Setup-Skript, App-Icon

## Lizenz

GNU AGPL-3.0 – siehe [LICENSE](LICENSE). Drittlizenzen: [THIRD_PARTY.md](THIRD_PARTY.md).
