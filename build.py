"""Baut REO.exe (PyInstaller) und den Installer REO-Setup-x.y.z.exe (Inno Setup).

    .venv\\Scripts\\python.exe build.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from ablage import __version__  # noqa: E402

ICO = ROOT / "assets" / "reo.ico"
ISCC_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe",
]


def make_ico() -> None:
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from ablage.ui import theme
    from ablage.ui.theme import app_icon
    theme.current("modern")             # Programmsymbol: Pille im Modern-Verlauf
    ICO.parent.mkdir(exist_ok=True)
    ic = app_icon()
    try:  # .ico mit allen Größen (scharf in Taskleiste und Explorer)
        import io
        from PIL import Image
        from PySide6.QtCore import QBuffer, QIODevice
        sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
        imgs = []
        for s in sizes:
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            ic.pixmap(s, s).save(buf, "PNG")
            imgs.append(Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA"))
        imgs[-1].save(str(ICO), format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
    except ImportError:
        if not ic.pixmap(256, 256).save(str(ICO), "ICO"):
            raise SystemExit("Icon konnte nicht erzeugt werden")


def version_file() -> None:
    parts = (__version__.split(".") + ["0", "0", "0"])[:4]
    tup = ", ".join(parts)
    (ROOT / "installer").mkdir(exist_ok=True)
    (ROOT / "installer" / "version.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup})),
  kids=[StringFileInfo([StringTable('040704B0', [
    StringStruct('FileDescription', 'REO'),
    StringStruct('ProductName', 'REO'),
    StringStruct('FileVersion', '{__version__}'),
    StringStruct('ProductVersion', '{__version__}'),
    StringStruct('OriginalFilename', 'REO.exe')])]),
    VarFileInfo([VarStruct('Translation', [0x0407, 1200])])])
""", encoding="utf-8")


def pyinstaller() -> None:
    args = [
        sys.executable, "-m", "PyInstaller", "main.py",
        "--name", "REO", "--windowed", "--noconfirm", "--clean",
        "--icon", str(ICO),
        "--collect-all", "winrt",
        "--add-data", f"assets{os.pathsep}assets",
        "--version-file", str(ROOT / "installer" / "version.txt"),
    ]
    for mod in ("tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
                "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts",
                "PySide6.QtDataVisualization", "PySide6.QtGraphs"):
        args += ["--exclude-module", mod]
    subprocess.run(args, cwd=ROOT, check=True)


def installer() -> Path | None:
    iscc = next((p for p in ISCC_CANDIDATES if p.exists()), None)
    if not iscc:
        print("Inno Setup (ISCC.exe) nicht gefunden – nur dist\\REO\\REO.exe gebaut.")
        return None
    subprocess.run([str(iscc), f"/DAppVersion={__version__}", str(ROOT / "installer" / "reo.iss")],
                   cwd=ROOT, check=True)
    return ROOT / "dist" / f"REO-Setup-{__version__}.exe"


if __name__ == "__main__":
    shutil.rmtree(ROOT / "dist" / "REO", ignore_errors=True)
    make_ico()
    version_file()
    subprocess.run([sys.executable, str(ROOT / "tools" / "collect_licenses.py")], cwd=ROOT, check=True)
    subprocess.run([sys.executable, str(ROOT / "installer" / "make_images.py")], cwd=ROOT, check=True)
    pyinstaller()
    out = installer()
    if out:
        print(f"\nFERTIG: {out}  ({out.stat().st_size / 1e6:.1f} MB)")
