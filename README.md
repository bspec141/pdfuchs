# PDFuchs

**Freier, quelloffener PDF-Editor für Windows.** Ohne Paywall, ohne Wasserzeichen, ohne Telemetrie.

![PDFuchs im dunklen Theme](docs/screenshots/document-dark.png)

<details>
<summary>Weitere Screenshots</summary>

![Formular ausfüllen: PDFuchs erkennt die Kästchen selbst](docs/screenshots/fill-dark.png)
![Text direkt im PDF bearbeiten](docs/screenshots/edit-text-dark.png)
![Helles Theme](docs/screenshots/document-light.png)
![Volltextsuche](docs/screenshots/search-dark.png)
![Startseite](docs/screenshots/start-dark.png)

</details>

## Neu in 1.3: Blatt heisst jetzt PDFuchs

Neuer Name, neues Fuchs-Logo, sonst bleibt alles gleich. Eine installierte Blatt-Version
aktualisiert sich wie gewohnt automatisch auf PDFuchs:

- Einstellungen, zuletzt geöffnete Dateien und eigene Stempel werden übernommen.
- Wer Blatt als Standard-App für PDFs gewählt hatte, muss nichts tun: PDFs öffnen danach
  direkt in PDFuchs.
- Programmordner, Startmenü-Eintrag und Desktop-Symbol von Blatt werden ersetzt.

## Neu in 1.2

- **Drucken (Ctrl+P):** über *Datei → Drucken*, den Drucker-Knopf in der Werkzeugleiste oder
  Ctrl+P, mit dem normalen Windows-Druckdialog (Drucker, Seitenbereich, aktuelle Seite,
  markierte Thumbnails, Kopien, Papier). Gedruckt wird, was du siehst: mit Kommentaren,
  Stempeln, ausgefüllten Feldern und noch nicht gespeicherten Änderungen.
- **Druckvorschau (Ctrl+Shift+P)** und Druck-Einstellungen: an Papier anpassen, nur zu grosse
  Seiten verkleinern oder Originalgrösse; Querformat-Seiten automatisch drehen; Kommentare
  mitdrucken oder weglassen.

## Neu in 1.1

- **Ausfüllen (F):** PDFuchs erkennt in normalen, „flachen“ PDFs selbst, wo etwas hingehört –
  Kästchen, Schreiblinien, Unterstrich-Reihen (`____`), Tabellenzellen, hinterlegte Felder,
  Ankreuzfelder und Zeichenkästchen (z. B. fürs Geburtsdatum). Hineinklicken, tippen,
  Tab/Enter springt weiter. Die Werte werden als echte Formularfelder gespeichert, passend
  zentriert und in passender Grösse. Beim Öffnen eines Formulars bietet PDFuchs das an.
- **Text genau dort, wo du klickst:** neuer Text beginnt exakt an der Klickstelle; ein Klick in
  ein leeres Kästchen öffnet nicht mehr versehentlich den Absatz daneben.
- **Neues Design:** Fuchs-Rot als Akzent, aufgeräumter, mit Begrüssung und Tipps auf der
  Startseite.
- Korrigiert: Bei Textfeld-Kommentaren wurden die Punkte von Ä, Ö, Ü abgeschnitten; offene
  Eingaben gingen beim Scrollen oder Ändern der Fenstergrösse verloren.

## Stand

PDFuchs wird in Phasen gebaut. Die Liste zeigt, was bereits funktioniert (✅) und was geplant ist.

- ✅ **Phase 0 – Grundgerüst:** eigenes Design mit dunklem und hellem Theme, eigene Icons,
  Fehlerbehandlung beim Öffnen beschädigter oder geschützter PDFs, CI, Installer-Build
- ✅ **Phase 1 – Viewer & Seiten:** Tabs, Zoom (auch Ctrl+Mausrad), Ansicht drehen, Einzel-/
  Doppelseite, Volltextsuche mit Hervorhebung, Lesezeichen/Gliederung, zuletzt geöffnet,
  Drag & Drop; Seiten einfügen (leer oder aus PDF, auch per Drag auf die Thumbnails), löschen,
  per Drag verschieben, drehen, extrahieren, zuschneiden; PDFs zusammenführen und teilen;
  Rückgängig/Wiederholen; Befehlspalette (Ctrl+K); passwortgeschützte PDFs öffnen;
  flüssig auch bei 500+ Seiten (Rendering im Hintergrund, nur sichtbare Seiten)
- ✅ **Als Standard-PDF-App nutzbar:** der Installer registriert PDFuchs für .pdf; Doppelklick auf
  weitere PDFs öffnet sie als Tab im laufenden Fenster
- ✅ **Automatische Updates:** sucht beim Start nach einer neuen Version, lädt sie im Hintergrund
  (SHA-256-geprüft) und installiert sie auf Wunsch mit einem Klick (abschaltbar im Hilfe-Menü)
- ✅ **Phase 2 – Kommentare:** Hervorheben, Unterstreichen, Durchstreichen (über Text ziehen),
  Notizen, Textfeld direkt auf der Seite tippen, Freihand, Rechteck, Ellipse, Linie, Pfeil,
  Stempel (8 eingebaute, eigene Text- und Bildstempel), Abstand und Fläche messen mit Massstab,
  Kommentarliste, Kommentare verschieben, umfärben, löschen, Text markieren und kopieren
  (Ctrl+C), Undo/Redo für alles
- ✅ **Phase 3 – Bearbeiten & Formulare:** Text direkt im PDF bearbeiten (Klick auf einen
  Absatz, tippen, fertig – gleiche Schrift, Grösse und Farbe, Absatz wird neu umbrochen) und
  neuen Text einfügen; Bilder einfügen, ersetzen, löschen; Links (Web/E-Mail/Seite);
  Kopf-/Fusszeilen, Seitenzahlen, Bates-Nummerierung, Wasserzeichen (Text oder Bild);
  Formulare ausfüllen, Felder anlegen (Text, Kontrollkästchen, Optionsfeld, Auswahlliste,
  Signaturfeld), Formular reduzieren.
  *Grenzen beim Bearbeiten:* nachfolgender Inhalt verschiebt sich nicht, gemischte
  Formatierung in einem Absatz wird vereinheitlicht, fehlt die Originalschrift, nimmt PDFuchs eine
  ähnliche Windows-Schrift (wird angezeigt)
- ✅ **Phase 4 – Sicherheit & OCR:** echtes Schwärzen (Rahmen ziehen oder Begriffe/E-Mail/
  Telefon/IBAN/Datum suchen – Text, Bildpixel und Grafik werden aus der Datei entfernt),
  Metadaten und versteckte Inhalte entfernen, Passwortschutz mit AES-256 und Berechtigungen,
  digitale Signatur mit .pfx/.p12 (sichtbar, in vorhandenen oder neuen Feldern, mehrere
  Signaturen nacheinander) und Signaturprüfung, Texterkennung (deu+eng) im Hintergrund als
  unsichtbare, durchsuchbare Textebene.
  *Hinweise:* Änderungen an einem signierten Dokument machen beim Speichern die Signatur
  ungültig (PDFuchs warnt und bietet „Als Kopie speichern“ an); die Signaturprüfung läuft offline
  ohne Sperrlisten-Abfrage
- ✅ **Phase 5 – Konvertieren & Werkzeuge:** PDF → PNG/JPG/TIFF (auch mehrseitiges TIFF),
  Bilder → PDF (Bilder einfach ins Fenster ziehen), PDF → Text, Komprimieren mit wählbarer
  Bildqualität, zwei PDFs vergleichen (Bericht mit beiden Fassungen nebeneinander, Unterschiede
  farbig markiert), Stapelverarbeitung für ganze Ordner (OCR, Wasserzeichen, Komprimieren) –
  alles im Hintergrund mit Fortschritt und Abbrechen
- ✅ **Phase 6 – Release 1.0:** Installer mit optionaler Dateizuordnung für .pdf,
  Startmenü-Eintrag, sauberer Deinstallation (fragt, ob persönliche Einstellungen und eigene
  Stempel ebenfalls entfernt werden sollen), Einstellungsdialog (Ctrl+,), Selbsttest der
  gebündelten App im Release-Build

## Bedienung in Kürze

- **Formular ausfüllen:** Werkzeug „Ausfüllen“ (Taste **F**), in ein Kästchen klicken, tippen,
  **Tab** oder **Enter** zum nächsten Feld, **Leertaste** kreuzt an.
- **Text ändern:** Werkzeug „Text bearbeiten“ (Taste **T**), auf einen Absatz klicken, tippen,
  daneben klicken oder Ctrl+Enter. **Neuer Text:** mit demselben Werkzeug auf eine freie Stelle
  klicken.
- **Kommentieren:** Hervorheben, Notiz, Textfeld, Freihand, Formen, Stempel und Messen sind in der
  Werkzeugleiste; Eigenschaften (Farbe, Deckkraft, Linie) rechts im Panel.
- **Drucken:** Ctrl+P oder Drucker-Knopf → normaler Windows-Druckdialog. Vorschau mit Ctrl+Shift+P.
- **Alles andere** steckt in den Menüs – oder einfach **Ctrl+K** drücken und den Befehl tippen.
- **Rückgängig/Wiederholen** (Ctrl+Z/Ctrl+Y) gilt für jede Änderung bis zum Schliessen.

## Installation

Den aktuellen Installer `PDFuchs-Setup-x.y.z.exe` gibt es unter
[Releases](https://github.com/bspec141/pdfuchs/releases). Der Installer ist nicht code-signiert;
Windows SmartScreen zeigt deshalb beim ersten Start eine Warnung („Weitere Informationen“ →
„Trotzdem ausführen“).

### PDFuchs als Standard-App für PDFs

Windows erlaubt Programmen nicht, sich selbst als Standard einzutragen. So geht es:

1. Im Installer das Häkchen „PDFuchs als PDF-Programm registrieren“ aktiviert lassen.
2. Am Ende „Jetzt PDFuchs als Standard-App für PDFs festlegen“ anhaken – die Windows-Einstellungen
   öffnen sich direkt bei PDFuchs.
3. Bei „.pdf“ auf PDFuchs umstellen.

Später geht das jederzeit über **Datei → Als Standard-PDF-App festlegen …** in PDFuchs.

## Aus dem Quellcode starten

Voraussetzung: Python 3.12 (64 Bit).

```powershell
git clone https://github.com/bspec141/pdfuchs.git
cd pdfuchs
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pdfuchs
```

## Tests und Lint

```powershell
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
.\.venv\Scripts\python -m pytest
```

Die Test-PDFs in `tests/fixtures` werden mit `python tests/fixtures/make_fixtures.py` erzeugt.

## Installer bauen

Zusätzlich nötig: [Inno Setup 6](https://jrsoftware.org/isinfo.php). Die Texterkennung nutzt die
in PyMuPDF eingebaute Tesseract-Engine; die Sprachdaten `deu.traineddata` und `eng.traineddata`
(aus [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast)) gehören nach
`packaging/tesseract/tessdata` (für den Installer) bzw. `.tessdata` (für Entwicklung und Tests).

```powershell
.\.venv\Scripts\pyinstaller packaging/pdfuchs.spec --noconfirm
iscc /DAppVersion=1.3.0 packaging\installer.iss
.\dist\PDFuchs\PDFuchs.exe --selftest selftest.txt   # prüft OCR, Signatur usw. im Bundle
```

Der Installer liegt danach in `packaging\Output\`. Ein Tag `v*` baut ihn automatisch per
GitHub Actions und hängt ihn an ein Release.

## Architektur

- `src/pdfuchs/core/` – PDF-Logik auf Basis von PyMuPDF, ohne Qt; vollständig mit pytest getestet
- `src/pdfuchs/ui/` – Oberfläche mit PySide6, ruft nur `pdfuchs.core` auf
- `tests/` – Tests für core (mit echten PDFs) und Smoke-Tests der Oberfläche (pytest-qt)
- `packaging/` – PyInstaller-Spec, Inno-Setup-Skript, App-Icon
- `tools/screenshots.py` – erzeugt die Screenshots in `docs/screenshots`

## Lizenz

GNU AGPL-3.0 – siehe [LICENSE](LICENSE). Drittlizenzen: [THIRD_PARTY.md](THIRD_PARTY.md).
