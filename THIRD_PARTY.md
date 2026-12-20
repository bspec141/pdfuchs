# Drittlizenzen

Blatt selbst steht unter der GNU Affero General Public License v3.0 (siehe `LICENSE`).
Blatt nutzt und verteilt im Installer folgende Komponenten:

| Komponente | Zweck | Lizenz | Quelle |
|---|---|---|---|
| PyMuPDF / MuPDF | PDF-Rendering und -Bearbeitung | AGPL-3.0 (oder kommerziell von Artifex) | https://github.com/pymupdf/PyMuPDF |
| Qt 6 / PySide6 | Benutzeroberfläche | LGPL-3.0 | https://www.qt.io/qt-for-python |
| pyHanko | Digitale Signaturen | MIT | https://github.com/MatthiasValvekens/pyHanko |
| Tesseract OCR | Texterkennung | Apache-2.0 | https://github.com/tesseract-ocr/tesseract |
| Tesseract-Sprachdaten (deu, eng) | Texterkennung | Apache-2.0 | https://github.com/tesseract-ocr/tessdata_fast |
| pytesseract | Anbindung an Tesseract | Apache-2.0 | https://github.com/madmaze/pytesseract |
| NumPy | Abhängigkeit von PyMuPDF | BSD-3-Clause | https://numpy.org |
| Pillow | Abhängigkeit von pytesseract | MIT-CMU (HPND) | https://python-pillow.org |
| Python | Laufzeit | PSF License | https://www.python.org |

Qt/PySide6 wird als dynamisch gelinkte Bibliothek (DLLs im Installationsordner) mitgeliefert;
gemäss LGPL-3.0 können diese Dateien durch eigene, kompatible Builds ersetzt werden.

Die Icons und das Logo von Blatt wurden für dieses Projekt neu gezeichnet und stehen unter
derselben Lizenz wie Blatt.
