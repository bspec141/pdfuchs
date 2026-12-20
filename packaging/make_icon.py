"""Erzeugt packaging/pdfuchs.ico aus dem Logo-SVG (mehrere Grössen, PNG-komprimiert)."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QGuiApplication

from pdfuchs.ui.icons import render_svg
from pdfuchs.ui.theme import ACCENT

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(size: int) -> bytes:
    pix = render_svg("logo", size, "#FFFFFF", ACCENT)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pix.toImage().save(buf, "PNG")
    return bytes(data)


def main() -> None:
    _app = QGuiApplication(sys.argv)
    images = [(s, png_bytes(s)) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    out = Path(__file__).parent / "pdfuchs.ico"
    out.write_bytes(header + entries + blobs)
    print(f"geschrieben: {out}")


if __name__ == "__main__":
    main()
