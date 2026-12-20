# PyInstaller-Spec für Blatt (onedir). Aufruf aus dem Repo-Wurzelordner:
#   pyinstaller packaging/blatt.spec --noconfirm
# Liegt unter packaging/tesseract eine Tesseract-Installation, wird sie mit ins Bundle gepackt.
from pathlib import Path

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src" / "blatt"

datas = [
    (str(SRC / "ui" / "icons"), "blatt/ui/icons"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY.md"), "."),
]
tesseract = ROOT / "packaging" / "tesseract"
if tesseract.is_dir():
    datas.append((str(tesseract), "tesseract"))

a = Analysis(
    [str(ROOT / "packaging" / "run_blatt.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=[],
    excludes=[
        # Von PyMuPDF 2.x mitinstalliert, von Blatt nicht benutzt (spart >150 MB)
        "pymupdf4llm",
        "pymupdf_layout",
        "onnxruntime",
        "networkx",
        "tkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtQml",
        "PySide6.QtQuick",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Blatt",
    icon=str(ROOT / "packaging" / "blatt.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Blatt", upx=False)
