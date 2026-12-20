from __future__ import annotations

import io
import shutil

import pymupdf
import pytest

from pdfuchs.core import batch, compare, content, convert, ocr
from pdfuchs.core.errors import FuchsError

# ---- PDF → Bilder ------------------------------------------------------------------------


@pytest.mark.parametrize("fmt,ext", [("png", "png"), ("jpg", "jpg")])
def test_pdf_to_images(fixtures, tmp_path, fmt, ext):
    doc = pymupdf.open(fixtures / "edit.pdf")
    opts = convert.ImageExport(fmt=fmt, dpi=72)
    files = convert.pdf_to_images(doc, [0, 1], tmp_path, "angebot", opts)
    assert [f.name for f in files] == [f"angebot_1.{ext}", f"angebot_2.{ext}"]
    img = pymupdf.Pixmap(str(files[0]))
    assert (img.width, img.height) == (595, 842)
    rot = pymupdf.Pixmap(str(files[1]))
    assert rot.width > rot.height  # gedrehte Seite als Querformat


def test_single_page_uses_plain_name(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "text.pdf")
    files = convert.pdf_to_images(doc, [0], tmp_path, "x", convert.ImageExport(dpi=50))
    assert [f.name for f in files] == ["x.png"]


def test_multipage_tiff_roundtrip(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "edit.pdf")
    opts = convert.ImageExport(fmt="tiff", dpi=60)
    (tif,) = convert.pdf_to_images(doc, [0, 1], tmp_path, "scan", opts)
    assert tif.suffix == ".tif" and tif.read_bytes()[:4] == b"II*\0"
    back = pymupdf.open(tif)
    assert back.page_count == 2
    pix = back[0].get_pixmap()
    ref = doc[0].get_pixmap(dpi=60)
    assert (pix.width, pix.height) == (ref.width, ref.height)
    # Pixel stimmen überein (verlustfrei)
    assert pix.samples == ref.samples
    # Graustufen, einzelne Dateien
    gray = convert.ImageExport(fmt="tiff", dpi=40, gray=True, multipage_tiff=False)
    files = convert.pdf_to_images(doc, [0, 1], tmp_path / "g", "s", gray)
    assert len(files) == 2
    g = pymupdf.open(files[0])[0].get_pixmap()
    assert g.n in (1, 3) and g.width == doc[0].get_pixmap(dpi=40).width


def test_tiff_writer_strips(tmp_path):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 500), False)
    pix.clear_with(200)
    pix.set_rect(pymupdf.IRect(10, 10, 60, 60), (255, 0, 0))
    buf = io.BytesIO()
    convert.write_tiff([pix], buf, 100)
    back = pymupdf.open("tif", buf.getvalue())
    out = back[0].get_pixmap(dpi=100)
    assert out.pixel(20, 20) == (255, 0, 0) and out.pixel(300, 400) == (200, 200, 200)


def test_image_export_errors(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "text.pdf")
    with pytest.raises(FuchsError):
        convert.pdf_to_images(doc, [0], tmp_path, "x", convert.ImageExport(fmt="gif"))
    with pytest.raises(FuchsError):
        convert.pdf_to_images(doc, [0], tmp_path, "x", convert.ImageExport(dpi=5000))
    with pytest.raises(FuchsError):
        convert.pdf_to_images(doc, [], tmp_path, "x", convert.ImageExport())


def test_image_export_cancel_and_progress(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "large.pdf")
    seen = []
    files = convert.pdf_to_images(
        doc,
        list(range(10)),
        tmp_path,
        "p",
        convert.ImageExport(dpi=36),
        progress=lambda i, n: seen.append(i),
        cancelled=lambda: len(seen) >= 3,
    )
    assert len(files) == 3 and seen == [1, 2, 3]


# ---- Bilder → PDF ------------------------------------------------------------------------


def _images(tmp_path):
    a = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 200), False)
    a.clear_with(30)
    a.set_dpi(100, 100)
    pa = tmp_path / "quer.png"
    a.save(pa)
    b = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 400), False)
    b.clear_with(220)
    b.set_dpi(100, 100)
    pb = tmp_path / "hoch.jpg"
    b.save(pb)
    pt = tmp_path / "zwei.tif"
    convert.write_tiff([a, b], pt, 100)
    return pa, pb, pt


def test_images_to_pdf_native_size(tmp_path):
    pa, pb, pt = _images(tmp_path)
    doc = convert.images_to_pdf([pa, pb, pt])
    assert doc.page_count == 4  # mehrseitiges TIFF = 2 Seiten
    w, h = doc[0].rect.width, doc[0].rect.height
    assert (round(w), round(h)) == (216, 144)  # 300×200 px bei 100 dpi
    assert doc[1].rect.height > doc[1].rect.width
    assert len(doc.get_page_images(0)) == 1


def test_images_to_pdf_a4_with_margin(tmp_path):
    pa, pb, _ = _images(tmp_path)
    doc = convert.images_to_pdf([pa, pb], convert.ImagesToPdf("a4", margin_mm=10))
    assert doc[0].rect.width > doc[0].rect.height  # breites Bild → Querformat
    assert round(doc[1].rect.width) == 595
    info = doc[1].get_image_info()[0]["bbox"]
    assert info[1] >= 28 and info[3] <= 842 - 28 + 0.5  # Rand eingehalten
    with pytest.raises(FuchsError):
        convert.images_to_pdf([])


def test_images_to_pdf_bad_file(tmp_path):
    bad = tmp_path / "kaputt.png"
    bad.write_bytes(b"kein bild")
    with pytest.raises(FuchsError, match=r"kaputt\.png"):
        convert.images_to_pdf([bad])


# ---- PDF → Text -------------------------------------------------------------------------


def test_pdf_to_text(fixtures, tmp_path):
    doc = pymupdf.open(fixtures / "edit.pdf")
    txt = convert.pdf_to_text(doc, [0, 1])
    assert "===== Seite 1 =====" in txt and "===== Seite 2 =====" in txt
    assert "Angebot Nr. 42" in txt and "Gedrehte Seite" in txt
    assert txt.index("Angebot Nr. 42") < txt.index("Mit freundlichen")
    plain = convert.pdf_to_text(doc, [0], page_marks=False)
    assert "=====" not in plain and "\xa0" not in plain
    out = tmp_path / "t.txt"
    convert.write_text_file(txt, out)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    assert "Grüssen" in out.read_text(encoding="utf-8-sig")


# ---- Komprimieren -----------------------------------------------------------------------


def _image_heavy_pdf(tmp_path):
    import random

    random.seed(3)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1600, 1200), False)
    # Rauschen + Flächen: schlecht komprimierbar als Flate
    data = bytearray(random.getrandbits(8) for _ in range(1600 * 1200 * 3))
    pix = pymupdf.Pixmap(pymupdf.csRGB, 1600, 1200, bytes(data), False)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 545, 421), pixmap=pix)
    page.insert_text((50, 500), "Text bleibt erhalten", fontsize=14)
    path = tmp_path / "gross.pdf"
    doc.save(path, deflate=True)
    return path


def test_compress_reduces_and_keeps_text(tmp_path):
    src = _image_heavy_pdf(tmp_path)
    out = tmp_path / "klein.pdf"
    res = convert.compress_file(src, out, "low")
    assert res.after < res.before * 0.5 and res.saved_percent > 50
    d = pymupdf.open(out)
    assert "Text bleibt erhalten" in d[0].get_text()
    img = d.get_page_images(0)[0]
    assert img[2] < 1600  # herunterskaliert
    # Stufen: hoch ist grösser als klein
    res_high = convert.compress_file(src, tmp_path / "hoch.pdf", "high")
    assert res_high.after > res.after


def test_compress_never_grows(fixtures, tmp_path):
    src = fixtures / "text.pdf"
    res = convert.compress_file(src, tmp_path / "x.pdf", "medium")
    assert res.after <= res.before
    assert pymupdf.open(tmp_path / "x.pdf").page_count == pymupdf.open(src).page_count


def test_compress_errors(fixtures, tmp_path):
    with pytest.raises(FuchsError):
        convert.compress_bytes(b"kein pdf")
    with pytest.raises(FuchsError, match="passwortgeschützt"):
        convert.compress_bytes((fixtures / "encrypted.pdf").read_bytes())
    with pytest.raises(FuchsError):
        convert.compress_bytes((fixtures / "text.pdf").read_bytes(), custom=(5, 50))


# ---- Vergleichen ------------------------------------------------------------------------


def test_compare_finds_changes(fixtures):
    a = pymupdf.open(fixtures / "compare_a.pdf")
    b = pymupdf.open(fixtures / "compare_b.pdf")
    res = compare.compare_documents(a, b)
    kinds = [(c.kind, c.old_text, c.new_text) for c in res.changes]
    assert ("changed", "1800", "1950") in kinds
    assert any(k == "changed" and "Haustiere" in o and "Parkplatz" in n for k, o, n in kinds)
    assert all("Kündigungsfrist" not in o + n for _, o, n in kinds)
    assert len(res.changes) == 2
    same = compare.compare_documents(a, pymupdf.open(fixtures / "compare_a.pdf"))
    assert same.identical


@pytest.mark.filterwarnings("ignore:Annot.rect")
def test_compare_report(fixtures):
    a = pymupdf.open(fixtures / "compare_a.pdf")
    b = pymupdf.open(fixtures / "compare_b.pdf")
    res = compare.compare_documents(a, b)
    rep = compare.build_report(a, b, res, "alt.pdf", "neu.pdf")
    assert rep.page_count == 3  # Übersicht + 2 Seitenpaare
    summary = rep[0].get_text()
    assert "2 Unterschiede" in summary and "1800" in summary and "1950" in summary
    pair = rep[1]
    marks = [pymupdf.Rect(a.rect) for a in pair.annots()]
    assert len(marks) >= 4  # je Änderung links und rechts
    # Markierung über "1800" liegt in der linken Hälfte, "1950" rechts
    mid = pair.rect.width / 2
    words = pair.get_text("words")
    texts = {}
    for r in marks:
        texts.update({w[4]: r for w in words if pymupdf.Rect(w[:4]).intersects(r)})
    assert texts["1800"].x1 < mid and texts["1950"].x0 > mid
    assert not list(rep[2].annots())  # Seite 2 ist gleich


def test_compare_insertion_across_pages(tmp_path):
    a = pymupdf.open()
    a.new_page().insert_text((72, 72), "eins zwei drei")
    a.new_page().insert_text((72, 72), "vier fünf")
    b = pymupdf.open()
    b.new_page().insert_text((72, 72), "eins neu zwei drei")
    b.new_page().insert_text((72, 72), "vier fünf")
    res = compare.compare_documents(a, b)
    assert [(c.kind, c.new_text) for c in res.changes] == [("added", "neu")]
    assert res.changes[0].summary.startswith("Hinzugefügt (S. 1)")


def test_compare_without_text(fixtures):
    a = pymupdf.open(fixtures / "scan.pdf")
    with pytest.raises(FuchsError, match="Texterkennung"):
        compare.compare_documents(a, pymupdf.open(fixtures / "scan.pdf"))


# ---- Stapelverarbeitung -----------------------------------------------------------------


def _folder(fixtures, tmp_path):
    src = tmp_path / "eingang"
    (src / "unter").mkdir(parents=True)
    shutil.copy(fixtures / "text.pdf", src / "a.pdf")
    shutil.copy(fixtures / "scan.pdf", src / "unter" / "scan.pdf")
    shutil.copy(fixtures / "broken.pdf", src / "kaputt.pdf")
    shutil.copy(fixtures / "encrypted.pdf", src / "geheim.pdf")
    (src / "notiz.txt").write_text("x")
    return src


def test_batch_watermark_and_compress(fixtures, tmp_path):
    src = _folder(fixtures, tmp_path)
    out = tmp_path / "ausgang"
    wm = content.Watermark(text="ENTWURF")
    job = batch.BatchJob(src, out, recursive=True, watermark=wm, compress="medium")
    progress = []
    rep = batch.run_batch(job, progress=lambda i, n, f: progress.append((i, n)))
    names = sorted(r.source.name for r in rep.ok)
    assert names == ["a.pdf", "scan.pdf"]
    assert (out / "unter" / "scan.pdf").exists()
    assert "ENTWURF" in pymupdf.open(out / "a.pdf")[0].get_text()
    assert [r.source.name for r in rep.skipped] == ["geheim.pdf"]
    if rep.failed:  # beschädigte Datei: Fehler gemeldet statt Absturz
        assert rep.failed[0].source.name == "kaputt.pdf" and rep.failed[0].error
    assert progress[-1] == (4, 4)
    assert "2 Dateien verarbeitet" in rep.summary()
    # zweiter Lauf überschreibt nichts
    again = batch.run_batch(job)
    assert all(
        r.skipped == "Zieldatei existiert bereits"
        for r in again.results
        if r.source.name in ("a.pdf", "scan.pdf")
    )


@pytest.mark.skipif("deu" not in ocr.available_languages(), reason="Sprachdaten fehlen")
def test_batch_ocr_with_suffix_in_same_folder(fixtures, tmp_path):
    src = tmp_path / "ordner"
    src.mkdir()
    shutil.copy(fixtures / "scan.pdf", src / "scan.pdf")
    job = batch.BatchJob(src, src, do_ocr=True, suffix="_ocr")
    rep = batch.run_batch(job)
    assert [r.target.name for r in rep.ok] == ["scan_ocr.pdf"]
    assert "Zürich" in pymupdf.open(src / "scan_ocr.pdf")[0].get_text()
    assert pymupdf.open(src / "scan.pdf")[0].get_text() == ""  # Original unverändert
    assert rep.ok[0].ocr_words > 5


def test_batch_validation(fixtures, tmp_path):
    src = _folder(fixtures, tmp_path)
    with pytest.raises(FuchsError, match="Arbeitsschritt"):
        batch.run_batch(batch.BatchJob(src, tmp_path / "o"))
    with pytest.raises(FuchsError, match="Namenszusatz"):
        batch.run_batch(batch.BatchJob(src, src, compress="low"))
    with pytest.raises(FuchsError, match="nicht im Quellordner"):
        batch.run_batch(batch.BatchJob(src, src / "aus", recursive=True, compress="low"))
    empty = tmp_path / "leer"
    empty.mkdir()
    with pytest.raises(FuchsError, match="keine PDF"):
        batch.run_batch(batch.BatchJob(empty, tmp_path / "o", compress="low"))
    with pytest.raises(FuchsError, match="existiert nicht"):
        batch.run_batch(batch.BatchJob(tmp_path / "fehlt", tmp_path / "o", compress="low"))


def test_batch_cancel(fixtures, tmp_path):
    src = _folder(fixtures, tmp_path)
    job = batch.BatchJob(src, tmp_path / "o", recursive=True, compress="low")
    rep = batch.run_batch(job, cancelled=lambda: True)
    assert rep.cancelled and not rep.results
