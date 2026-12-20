from __future__ import annotations

import pytest

from pdfuchs import selftest
from pdfuchs.core import ocr


@pytest.mark.skipif("deu" not in ocr.available_languages(), reason="Sprachdaten fehlen")
def test_selftest_passes(tmp_path):
    out = tmp_path / "ergebnis.txt"
    assert selftest.run(out) == 0
    text = out.read_text(encoding="utf-8")
    assert text.strip().endswith("ERGEBNIS: OK")
    for part in (
        "OCR ok",
        "Signieren und Prüfen ok",
        "Text bearbeiten ok",
        "Formular-Erkennung",
        "Drucken ok",
    ):
        assert part in text
