"""Bausteine nach Ideen aus dem Oda-Guide: Ziehen & Ablegen, Wiedervorlage, Liste als PDF."""
from __future__ import annotations

import html
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDateTime, QMimeData, Qt, QUrl, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateTimeEdit, QDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout)

MIME_IDS = "application/x-reo-doc-ids"
ROLE_NAV = Qt.ItemDataRole.UserRole + 2   # gleich wie im Hauptfenster
ROLE_DOC = Qt.ItemDataRole.UserRole


class NavList(QListWidget):
    """Seitenleiste: Dokumente auf einen Ordner ziehen = verschieben; Dateien aus dem Explorer = dorthin importieren."""
    docs_dropped = Signal(list, str)     # doc ids, Ordner
    files_dropped = Signal(list, str)    # Pfade, Ordner

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)

    def _folder_at(self, pos) -> str | None:
        it = self.itemAt(pos)
        key = it.data(ROLE_NAV) if it else None
        if key and key[0] in ("folder", "pfolder"):
            return key[1]
        return None

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasFormat(MIME_IDS) or md.hasUrls():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        folder = self._folder_at(e.position().toPoint())
        if folder is None:
            e.ignore()
            return
        it = self.itemAt(e.position().toPoint())
        self.clearSelection()  # Ziel-Ordner hervorheben (die eigentliche Auswahl bleibt current)
        it.setSelected(True)
        e.setDropAction(Qt.DropAction.MoveAction if e.mimeData().hasFormat(MIME_IDS) else Qt.DropAction.CopyAction)
        e.accept()

    def dragLeaveEvent(self, e):
        self.clearSelection()
        if self.currentItem():
            self.currentItem().setSelected(True)

    def dropEvent(self, e):
        folder = self._folder_at(e.position().toPoint())
        md = e.mimeData()
        if folder is None:
            e.ignore()
            return
        if md.hasFormat(MIME_IDS):
            ids = [int(x) for x in bytes(md.data(MIME_IDS)).decode().split(",") if x]
            self.docs_dropped.emit(ids, folder)
        elif md.hasUrls():
            self.files_dropped.emit([u.toLocalFile() for u in md.urls() if u.isLocalFile()], folder)
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        self.dragLeaveEvent(e)


class DocList(QListWidget):
    """Dokumentliste, aus der man ziehen kann: auf Ordner (verschieben) oder in Explorer/Mail (Kopie)."""

    def __init__(self, path_of):
        super().__init__()
        self.path_of = path_of
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items:
            return
        docs = [it.data(ROLE_DOC) for it in items]
        md = QMimeData()
        md.setData(MIME_IDS, ",".join(str(d.id) for d in docs).encode())
        md.setUrls([QUrl.fromLocalFile(str(self.path_of(d))) for d in docs if self.path_of(d).exists()])
        drag = QDrag(self)
        drag.setMimeData(md)
        # Nur Kopieren erlauben: Ziehen in den Explorer darf nie Dateien aus der Bibliothek wegnehmen
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)


REPEATS = [("", "Nie"), ("daily", "Täglich"), ("weekly", "Wöchentlich"), ("monthly", "Monatlich"),
           ("quarterly", "Alle 3 Monate"), ("yearly", "Jährlich")]


def repeat_label(key: str) -> str:
    return dict(REPEATS).get(key, "")


class ReminderDialog(QDialog):
    """Wiedervorlage: Datum/Uhrzeit, Wiederholung, eine Zeile Text."""

    def __init__(self, parent, title: str, at: str = "", repeat: str = "", note: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Wiedervorlage")
        self.setMinimumWidth(440)
        self.removed = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        t = QLabel("Wiedervorlage")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        sub = QLabel(title)
        sub.setObjectName("hint")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.when = QDateTimeEdit()
        self.when.setCalendarPopup(True)
        self.when.setDisplayFormat("dd.MM.yyyy  HH:mm")
        if at:
            self.when.setDateTime(QDateTime.fromString(at, "yyyy-MM-ddTHH:mm"))
        else:
            self.when.setDateTime(QDateTime.fromString(
                (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%dT09:00"), "yyyy-MM-ddTHH:mm"))
        self.repeat = QComboBox()
        for k, v in REPEATS:
            self.repeat.addItem(v, k)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(repeat)))
        self.note = QLineEdit(note)
        self.note.setPlaceholderText("z.B. Kündigungsfrist prüfen")
        form.addRow("Wann", self.when)
        form.addRow("Wiederholen", self.repeat)
        form.addRow("Notiz", self.note)
        lay.addLayout(form)
        quick = QHBoxLayout()
        for label, days in (("In 1 Woche", 7), ("In 1 Monat", 30), ("In 3 Monaten", 91), ("In 1 Jahr", 365)):
            b = QPushButton(label)
            b.setObjectName("ghost")
            b.clicked.connect(lambda _=False, d=days: self.when.setDateTime(QDateTime.fromString(
                (datetime.now() + timedelta(days=d)).strftime("%Y-%m-%dT09:00"), "yyyy-MM-ddTHH:mm")))
            quick.addWidget(b)
        lay.addLayout(quick)
        btns = QHBoxLayout()
        if at:
            rm = QPushButton("Entfernen")
            rm.setObjectName("danger")
            rm.clicked.connect(self._remove)
            btns.addWidget(rm)
        btns.addStretch(1)
        cancel = QPushButton("Abbrechen")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Planen")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def _remove(self):
        self.removed = True
        self.accept()

    def values(self) -> tuple[str, str, str]:
        return (self.when.dateTime().toString("yyyy-MM-ddTHH:mm"), self.repeat.currentData() or "",
                self.note.text().strip())


def fmt_when(at: str) -> str:
    if not at:
        return ""
    d = datetime.strptime(at, "%Y-%m-%dT%H:%M")
    today = date.today()
    if d.date() == today:
        return f"heute {d:%H:%M}"
    if d.date() == today + timedelta(days=1):
        return f"morgen {d:%H:%M}"
    return d.strftime("%d.%m.%Y")


def list_pdf(docs, title: str, dest: Path, with_amounts: bool = True) -> Path:
    """Die aktuelle Liste auf ein Blatt: Datum, Firma, Art, Betrag, Summe."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    from ..suggest import fmt_money
    e = html.escape
    rows, total, missing = [], 0.0, 0
    for d in docs:
        g = d.eur()[0]
        if g is None:
            missing += 1
        else:
            total += g
        dt = f"{d.doc_date[8:10]}.{d.doc_date[5:7]}.{d.doc_date[:4]}" if len(d.doc_date) == 10 else d.doc_date
        rows.append(f"<tr><td>{dt}</td><td>{e(d.company)}</td><td>{e(d.doctype)}</td>"
                    f"<td>{e(d.invoice_no or d.order_no)}</td>"
                    f"<td align='right'>{fmt_money(g) if g is not None else '–'}</td></tr>")
    body = f"""<html><body style="font-family:'Archivo','Segoe UI'; font-size:9pt; color:#222">
    <h2 style="font-weight:700">{e(title)}</h2>
    <p style="color:#666">{len(docs)} Dokumente · erstellt am {date.today():%d.%m.%Y} mit REO</p>
    <table width="100%" cellspacing="0" cellpadding="4">
    <tr style="background:#eee"><th align="left">Datum</th><th align="left">Firma</th><th align="left">Art</th>
    <th align="left">Nummer</th><th align="right">Betrag</th></tr>{''.join(rows)}
    <tr><td colspan="4" style="padding-top:10px"><b>Summe</b>{f' ({missing} ohne Betrag)' if missing else ''}</td>
    <td align="right" style="padding-top:10px"><b>{fmt_money(round(total, 2))}</b></td></tr></table>
    </body></html>"""
    w = QPdfWriter(str(dest))
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))
    w.setResolution(300)
    doc = QTextDocument()
    doc.setHtml(body)
    doc.setPageSize(QSizeF(w.width(), w.height()))
    doc.print_(w)
    del w
    return dest


class NoteDialog(QDialog):
    """Notiz schreiben: die erste Zeile wird der Dateiname (wie bei Oda). Gespeichert als Markdown (.md)."""

    def __init__(self, parent, text: str = "", folder: str = ""):
        from PySide6.QtWidgets import QPlainTextEdit
        super().__init__(parent)
        self.setWindowTitle("Notiz")
        self.resize(560, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        hint = QLabel(f"In: {folder or 'Hauptordner'}  ·  Die erste Zeile wird der Name der Notiz.")
        hint.setObjectName("hint")
        lay.addWidget(hint)
        self.edit = QPlainTextEdit(text)
        self.edit.setPlaceholderText("Titel\n\nText …  (Markdown: # Überschrift, - Liste, [ ] Aufgabe)")
        lay.addWidget(self.edit, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Abbrechen")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Speichern")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.edit.setFocus()

    def text(self) -> str:
        return self.edit.toPlainText().rstrip() + "\n"
