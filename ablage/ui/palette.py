"""Schnellsuche (Strg+K): Dokumente, Ordner und Befehle in einem Fenster – tippen, Enter, fertig."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from ..suggest import fmt_money
from . import theme

ROLE = Qt.ItemDataRole.UserRole


def _de(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(iso) >= 10 else ""


class CommandPalette(QDialog):
    def __init__(self, win, commands: list[tuple[str, str, str, object]]):
        """commands: (Titel, Suchwörter, Symbol, Funktion)"""
        super().__init__(win, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup)
        self.win = win
        self.lib = win.lib
        self.commands = commands
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName("card")
        outer.addWidget(frame)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setObjectName("search")
        self.edit.setPlaceholderText("Suchen oder Befehl … (z.B. „Telekom“, „Rechnung schreiben“, „Design“)")
        self.edit.addAction(theme.icon("search", win.pal.muted, 18), QLineEdit.ActionPosition.LeadingPosition)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setObjectName("inboxList")
        self.list.setIconSize(QSize(22, 22))
        self.list.setUniformItemSizes(False)
        lay.addWidget(self.list, 1)
        hint = QLabel("↑↓ wählen · Enter öffnen · Esc schließen")
        hint.setObjectName("faint")
        lay.addWidget(hint)
        self.edit.installEventFilter(self)
        self._t = QTimer(self, singleShot=True, interval=120, timeout=self._fill)
        self.edit.textChanged.connect(lambda *_: self._t.start())
        self.edit.returnPressed.connect(self._run)
        self.list.itemActivated.connect(lambda *_: self._run())
        self.list.itemClicked.connect(lambda *_: self._run())
        w = min(680, int(win.width() * 0.8))
        self.resize(w, min(520, int(win.height() * 0.75)))
        g = win.geometry()
        self.move(g.x() + (g.width() - w) // 2, g.y() + int(g.height() * 0.12))
        self._fill()
        self.edit.setFocus()

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.Type.KeyPress:
            k = ev.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                self.list.event(ev)
                return True
            if k == Qt.Key.Key_Escape:
                self.reject()
                return True
        return False

    def _add(self, text: str, sub: str, icon_name: str, color: str, action):
        it = QListWidgetItem(f"{text}\n{sub}" if sub else text)
        it.setIcon(theme.tile_icon(icon_name, color, 22, glow=False))
        it.setData(ROLE, action)
        it.setSizeHint(QSize(100, int((46 if sub else 34) * theme.k())))
        self.list.addItem(it)

    def _fill(self):
        q = self.edit.text().strip().lower()
        self.list.clear()
        H = theme.HUES
        cmds = [c for c in self.commands if not q or all(w in (c[0] + " " + c[1]).lower() for w in q.split())]
        for title, _kw, ico, fn in cmds[:8 if q else 30]:
            self._add(title, "", ico, H["orange"], fn)
        if q:
            for f, n in self.lib.folders():
                if q in f.lower():
                    self._add(f.rsplit("/", 1)[-1], f"Ordner · {f} · {n} Dokument(e)", "folder", theme.hue_for(f),
                              lambda f=f: self.win._select_nav(("folder", f)))
                    if self.list.count() > 14:
                        break
            for d in self.lib.db.query(search=q)[:12]:
                sub = " · ".join(x for x in (d.doctype, _de(d.doc_date), fmt_money(d.amount, d.currency),
                                             d.relpath.rsplit("/", 1)[0] if "/" in d.relpath else "") if x)
                self._add(d.company or d.title, sub, "docs", theme.type_color(d.doctype),
                          lambda i=d.id: self.win.show_doc(i))
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run(self):
        it = self.list.currentItem()
        if it is None:
            return
        fn = it.data(ROLE)
        self.accept()
        if callable(fn):
            QTimer.singleShot(0, fn)
