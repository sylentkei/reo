"""Sammelt die Lizenztexte aller mitgelieferten Bausteine nach assets/rechtliches/lizenzen/
und schreibt eine Übersicht (Drittanbieter.txt). Wird von build.py vor jedem Build aufgerufen.

LGPL-3.0 und GPL-3.0 (für Qt/PySide6) liegen den PySide6-Paketen nicht bei: bitte einmalig die
offiziellen Texte von https://www.gnu.org/licenses/lgpl-3.0.txt und gpl-3.0.txt als
assets/rechtliches/lizenzen/LGPL-3.0.txt und GPL-3.0.txt ablegen (liegen inzwischen bei).
"""
from __future__ import annotations

import importlib.metadata as md
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "rechtliches" / "lizenzen"

# (Paket, Anzeigename, Lizenz, Webseite)
PACKAGES = [
    ("PySide6", "Qt for Python (PySide6) und Qt 6", "LGPL-3.0 (Qt: LGPL-3.0)", "https://www.qt.io / https://code.qt.io"),
    ("shiboken6", "Shiboken6", "LGPL-3.0", "https://code.qt.io/pyside/pyside-setup"),
    ("pillow", "Pillow", "MIT-CMU", "https://python-pillow.org"),
    ("watchdog", "watchdog", "Apache-2.0", "https://github.com/gorakhargosh/watchdog"),
    ("truststore", "truststore", "MIT", "https://github.com/sethmlarson/truststore"),
    ("winrt-runtime", "pywinrt", "MIT", "https://github.com/pywinrt/pywinrt"),
    ("pyinstaller", "PyInstaller (Startprogramm)", "GPL-2.0+ mit Ausnahme für gebündelte Programme",
     "https://pyinstaller.org"),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = ["LIZENZEN DER VERWENDETEN BAUSTEINE", "=" * 34, "",
             "REO verwendet die folgenden Open-Source-Bausteine. Vielen Dank an alle Beteiligten!", ""]
    for pkg, name, lic, web in PACKAGES:
        try:
            d = md.distribution(pkg)
        except md.PackageNotFoundError:
            continue
        lines.append(f"• {name} {d.version} – {lic} – {web}")
        for f in d.files or []:
            fn = str(f).upper()
            if any(k in fn for k in ("LICENSE", "COPYING", "NOTICE")) and "COMMERCIAL" not in fn:
                src = Path(d.locate_file(f))
                if src.is_file():
                    dst = OUT / f"{pkg}-{Path(str(f)).name}"
                    if dst.suffix.lower() != ".txt":
                        dst = dst.with_name(dst.name + ".txt")
                    dst.write_text(src.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    py = Path(sys.base_prefix) / "LICENSE.txt"
    lines.append(f"• Python {sys.version.split()[0]} – PSF License – https://www.python.org")
    if py.is_file():
        (OUT / "Python-LICENSE.txt").write_text(py.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    fonts = ROOT / "assets" / "fonts" / "LIZENZ.txt"
    lines.append("• Schriften Inter, JetBrains Mono, Bricolage Grotesque – SIL Open Font License 1.1 "
                 "(siehe Schriften-LIZENZ.txt)")
    if fonts.is_file():
        (OUT / "Schriften-LIZENZ.txt").write_text(fonts.read_text(encoding="utf-8"), encoding="utf-8")
    lines.append("• QR-Code-Erzeugung nach Project Nayuki (QR Code generator library) – MIT – "
                 "Copyright (c) Project Nayuki, https://www.nayuki.io/page/qr-code-generator-library")
    lines.append("• Texterkennung: Windows.Media.Ocr (Bestandteil von Windows, nicht mitgeliefert)")
    lines += ["", "Qt / PySide6 (LGPL-3.0): Die Qt-Bibliotheken liegen als eigene Dateien im Programmordner "
              "(_internal\\PySide6) und dürfen durch eigene, kompatible Fassungen ersetzt werden. Den Quellcode "
              "von Qt und PySide6 gibt es unter https://code.qt.io. Auf Anfrage senden wir ihn dir auch zu.", ""]
    missing = [n for n in ("LGPL-3.0.txt", "GPL-3.0.txt") if not (OUT / n).is_file()]
    if missing:
        lines.append("HINWEIS: " + ", ".join(missing) + " fehlt noch – Texte unter https://www.gnu.org/licenses/")
        print("WARNUNG: Lizenztexte fehlen:", ", ".join(missing), "(liegen inzwischen bei)")
    (ROOT / "assets" / "rechtliches" / "Drittanbieter.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Lizenzen gesammelt:", len(list(OUT.glob("*.txt"))), "Dateien")


if __name__ == "__main__":
    main()
