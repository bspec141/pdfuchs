# PyInstaller-Spec für PDFuchs (onedir). Aufruf aus dem Repo-Wurzelordner:
#   pyinstaller packaging/pdfuchs.spec --noconfirm
# Liegt unter packaging/tesseract eine Tesseract-Installation, wird sie mit ins Bundle gepackt.
from pathlib import Path

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src" / "pdfuchs"

datas = [
    (str(SRC / "ui" / "icons"), "pdfuchs/ui/icons"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY.md"), "."),
]
tesseract = ROOT / "packaging" / "tesseract"
if tesseract.is_dir():
    datas.append((str(tesseract), "tesseract"))

a = Analysis(
    [str(ROOT / "packaging" / "run_pdfuchs.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=[],
    excludes=[
        # Von PyMuPDF 2.x mitinstalliert, von PDFuchs nicht benutzt (spart >150 MB)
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
    name="PDFuchs",
    icon=str(ROOT / "packaging" / "pdfuchs.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PDFuchs", upx=False)
