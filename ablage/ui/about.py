"""„Über REO“: Hersteller, Version, Lizenzbedingungen, Datenschutz und Lizenzen der Bausteine.
Die Angaben kommen aus assets/rechtliches/ (hersteller.json + Textdateien)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from . import brand, theme


def _base() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "assets" / "rechtliches"


def maker() -> dict:
    try:
        d = json.loads((_base() / "hersteller.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("marke", "sorasonic")
    d.setdefault("kofi", KOFI_URL)
    # „Anbieter“ = nur die ausgefüllten Angaben, damit nie „–, –, –“ im Text steht
    parts = [d.get("marke", "")]
    if _filled(d.get("inhaber", "")):
        parts.append(d["inhaber"])
    parts += [d.get(k, "") for k in ("strasse", "ort", "email")]
    d["anbieter"] = ", ".join(p for p in parts if _filled(p))
    return d


def _filled(v) -> bool:
    return isinstance(v, str) and bool(v.strip()) and "[" not in v


def _fill(text: str, d: dict) -> str:
    """Platzhalter {name} ersetzen. Zeilen mit nicht ausgefüllten Angaben fallen ganz weg;
    Zeilen mit # am Anfang sind Notizen für den Hersteller und erscheinen nie."""
    import re
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        keys = re.findall(r"\{(\w+)\}", line)
        if any(not _filled(d.get(k, "")) for k in keys):
            continue
        for k in keys:
            line = line.replace("{" + k + "}", d[k])
        out.append(line)
    return "\n".join(out).strip() + "\n"


def _read(name: str, d: dict) -> str:
    try:
        return _fill((_base() / name).read_text(encoding="utf-8"), d)
    except OSError:
        return "(Text nicht gefunden)"


KOFI_URL = "https://ko-fi.com/sorasonic"

NETWORK_NOTE = ("Deine Dokumente bleiben auf deinem PC. Internet nur, wenn du es auslöst: EZB-Wechselkurse "
                "(„Kurs vorschlagen“) – und der Handy-Scan nutzt dein eigenes WLAN. Keine Cloud, kein Konto, "
                "keine Nutzungsdaten.")


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Über {APP_NAME}")
        self.resize(720, 640)
        d = maker()
        pal = theme.active()
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 16)
        v.setSpacing(10)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(brand.pixmap(pal, 64, self.devicePixelRatioF() or 1.0))
        head.addWidget(logo)
        txt = QLabel(f"<b style='font-size:15pt'>{APP_NAME}</b> &nbsp;Version {__version__}<br>"
                     f"<span>Rechnungen einfach organisieren</span><br>"
                     f"<span style='color:{pal.muted}'>© 2026 {d.get('marke', '')}"
                     + (f" · {d['inhaber']}" if _filled(d.get("inhaber", "")) else "") + "</span>")
        txt.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(txt, 1)
        v.addLayout(head)
        contact = [x for x in (d.get("strasse", ""), d.get("ort", ""), d.get("email", ""), d.get("web", ""))
                   if _filled(x)]
        lab = QLabel(" · ".join(contact) if contact else "Kontakt: siehe Website des Anbieters.")
        lab.setWordWrap(True)
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lab.setStyleSheet(f"color: {pal.muted};")
        v.addWidget(lab)
        note = QLabel(NETWORK_NOTE + " Keine Steuerberatung – erkannte Daten sind Vorschläge, bitte prüfen.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {pal.faint};")
        v.addWidget(note)

        tabs = QTabWidget()
        tabs.addTab(self._text(_read("Lizenzbedingungen.txt", d)), "Lizenzbedingungen")
        tabs.addTab(self._text(_read("Datenschutz.txt", d)), "Datenschutz")
        tabs.addTab(self._licenses(d), "Open-Source-Lizenzen")
        v.addWidget(tabs, 1)
        close = QPushButton("Schließen")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        kofi = QPushButton("☕  REO unterstützen")
        kofi.setToolTip("REO ist kostenlos. Öffnet Ko-fi im Browser – freiwillig, jeder Betrag ist willkommen.")
        url = d["kofi"] if _filled(d.get("kofi", "")) else KOFI_URL
        kofi.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        row.addWidget(kofi)
        free = QLabel("REO ist kostenlos – über ein Trinkgeld freue ich mich.")
        free.setStyleSheet(f"color: {pal.muted};")
        row.addWidget(free)
        row.addStretch(1)
        row.addWidget(close)
        v.addLayout(row)

    @staticmethod
    def _text(s: str) -> QPlainTextEdit:
        t = QPlainTextEdit(s)
        t.setReadOnly(True)
        t.setObjectName("aboutText")
        return t

    def _licenses(self, d: dict) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        files = [("Übersicht", _base() / "Drittanbieter.txt")] + \
                [(f.stem, f) for f in sorted((_base() / "lizenzen").glob("*.txt"))]
        pick = QComboBox()
        for name, f in files:
            pick.addItem(name, str(f))
        view = self._text("")

        def show(_=0):
            try:
                view.setPlainText(Path(pick.currentData()).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                view.setPlainText("(Datei fehlt)")
        pick.currentIndexChanged.connect(show)
        show()
        v.addWidget(pick)
        v.addWidget(view, 1)
        return w
