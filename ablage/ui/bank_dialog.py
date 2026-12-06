"""Fenster „Kontoauszug abgleichen“ (Zusatzfunktion)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import bank
from ..suggest import fmt_money
from . import theme
from .responsive import set_empty_hint, wrap_label


def _de(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(iso) >= 10 else ""


def _table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    hh = t.horizontalHeader()
    hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    hh.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().setDefaultSectionSize(int(36 * theme.k()))
    return t


def _money(v: float, pal=None) -> QTableWidgetItem:
    it = QTableWidgetItem(fmt_money(v))
    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if pal is not None:
        it.setForeground(QColor(pal.ok if v > 0 else pal.danger))
    return it


class BankDialog(QDialog):
    def __init__(self, lib, parent=None, open_doc=None):
        super().__init__(parent)
        self.lib = lib
        self.open_doc = open_doc
        self.res: bank.Result | None = None
        self.setWindowTitle("Kontoauszug abgleichen")
        self.resize(980, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        t = QLabel("Kontoauszug abgleichen")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        lay.addWidget(wrap_label("Im Online-Banking die Umsätze als CSV exportieren (Sparkasse, Volksbank, ING, DKB, "
                                 "comdirect, Postbank, N26 …) und hier laden. Die Datei wird nur gelesen, nichts "
                                 "verlässt deinen Rechner.", "hint"))
        row = QHBoxLayout()
        pick = QPushButton("  CSV-Datei laden …")
        pick.setObjectName("primary")
        pick.clicked.connect(self._pick)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        row.addWidget(pick)
        row.addWidget(self.summary, 1)
        lay.addLayout(row)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)
        pal = theme.active()
        self.pal = pal

        # 1) Zahlungseingänge -> Kundenrechnungen
        w1 = QWidget()
        v1 = QVBoxLayout(w1)
        v1.setContentsMargins(0, 10, 0, 0)
        self.t_paid = _table(["", "Eingang am", "Von", "Betrag", "Rechnung", "Kunde", "Woran erkannt"], 6)
        v1.addWidget(self.t_paid, 1)
        b = QPushButton("✓  Angehakte als bezahlt markieren")
        b.setObjectName("primary")
        b.clicked.connect(self._apply_paid)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(b)
        v1.addLayout(h)
        self.tabs.addTab(w1, "Zahlungseingänge")

        # 2) Abbuchungen ohne Beleg
        w2 = QWidget()
        v2 = QVBoxLayout(w2)
        v2.setContentsMargins(0, 10, 0, 0)
        self.t_missing = _table(["Datum", "Empfänger", "Betrag", "Verwendungszweck"], 3)
        v2.addWidget(self.t_missing, 1)
        cp = QPushButton("Liste kopieren")
        cp.clicked.connect(self._copy_missing)
        h2 = QHBoxLayout()
        h2.addWidget(wrap_label("Für diese Abbuchungen hat REO keinen Beleg mit gleichem Betrag gefunden. "
                                "Nicht jede Abbuchung braucht einen (z.B. Miete, Überweisungen an dich selbst).",
                                "faint"), 1)
        h2.addWidget(cp)
        v2.addLayout(h2)
        self.tabs.addTab(w2, "Ohne Beleg")

        # 3) Abbuchungen mit Beleg
        w3 = QWidget()
        v3 = QVBoxLayout(w3)
        v3.setContentsMargins(0, 10, 0, 0)
        self.t_cov = _table(["Datum", "Empfänger", "Betrag", "Beleg"], 3)
        self.t_cov.cellDoubleClicked.connect(self._open_cov)
        v3.addWidget(self.t_cov, 1)
        self.tabs.addTab(w3, "Mit Beleg")

        for t_ in (self.t_paid, self.t_missing, self.t_cov):
            set_empty_hint(t_, "Erst eine CSV-Datei laden.")
        close = QPushButton("Schließen")
        close.clicked.connect(self.accept)
        h3 = QHBoxLayout()
        h3.addStretch(1)
        h3.addWidget(close)
        lay.addLayout(h3)

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "Kontoauszug (CSV)", str(Path.home() / "Downloads"),
                                           "CSV (*.csv *.txt);;Alle Dateien (*)")
        if f:
            self.load(Path(f))

    def load(self, path: Path):
        try:
            txs = bank.read_csv(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Kontoauszug", f"Konnte die Datei nicht lesen:\n{e}")
            return
        self.res = r = bank.match(txs, self.lib.db.query())
        n_in = sum(1 for t in txs if t.amount > 0)
        days = sorted(t.day for t in txs)
        span = f"{_de(days[0])} – {_de(days[-1])}" if days else ""
        self.summary.setText(f"{len(txs)} Umsätze {span} · {len(r.paid)} von {n_in} Eingängen passen zu "
                             f"Kundenrechnungen · {len(r.covered)} Abbuchungen mit Beleg · "
                             f"{len(r.missing)} ohne Beleg")
        self.tabs.setTabText(0, f"Zahlungseingänge  {len(r.paid)}")
        self.tabs.setTabText(1, f"Ohne Beleg  {len(r.missing)}")
        self.tabs.setTabText(2, f"Mit Beleg  {len(r.covered)}")
        pal = self.pal
        t = self.t_paid
        t.setRowCount(0)
        for m in r.paid:
            i = t.rowCount()
            t.insertRow(i)
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            chk.setCheckState(Qt.CheckState.Checked if m.sure else Qt.CheckState.Unchecked)
            t.setItem(i, 0, chk)
            t.setItem(i, 1, QTableWidgetItem(_de(m.tx.day)))
            t.setItem(i, 2, QTableWidgetItem(m.tx.name))
            t.setItem(i, 3, _money(m.tx.amount, pal))
            t.setItem(i, 4, QTableWidgetItem(m.doc.invoice_no or "–"))
            t.setItem(i, 5, QTableWidgetItem(m.doc.company))
            why = QTableWidgetItem(m.why + ("" if m.sure else " – prüfen"))
            why.setToolTip("Erkannt an: " + m.why)
            why.setForeground(QColor(pal.muted if m.sure else pal.danger))
            t.setItem(i, 6, why)
        set_empty_hint(t, "" if r.paid else "Keine Zahlungseingänge, die zu offenen Kundenrechnungen passen.")
        t = self.t_missing
        t.setRowCount(0)
        for tx in r.missing:
            i = t.rowCount()
            t.insertRow(i)
            t.setItem(i, 0, QTableWidgetItem(_de(tx.day)))
            t.setItem(i, 1, QTableWidgetItem(tx.name))
            t.setItem(i, 2, _money(tx.amount, pal))
            t.setItem(i, 3, QTableWidgetItem(tx.purpose))
        set_empty_hint(t, "" if r.missing else "Zu jeder Abbuchung gibt es einen Beleg. 🎉")
        t = self.t_cov
        t.setRowCount(0)
        for m in r.covered:
            i = t.rowCount()
            t.insertRow(i)
            it = QTableWidgetItem(_de(m.tx.day))
            it.setData(Qt.ItemDataRole.UserRole, m.doc.id)
            t.setItem(i, 0, it)
            t.setItem(i, 1, QTableWidgetItem(m.tx.name))
            t.setItem(i, 2, _money(m.tx.amount, pal))
            t.setItem(i, 3, QTableWidgetItem(f"{m.doc.company} · {m.doc.doctype} · {_de(m.doc.doc_date)}"))
        set_empty_hint(t, "" if r.covered else "Keine Abbuchung mit passendem Beleg gefunden.")
        self.tabs.setCurrentIndex(0 if r.paid else 1)

    def _apply_paid(self):
        if not self.res:
            return
        n = 0
        for i, m in enumerate(self.res.paid):
            it = self.t_paid.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked and not m.doc.paid_date:
                self.lib.mark_paid(m.doc.id, m.tx.day, received_eur=m.tx.amount)
                m.doc.paid_date = m.tx.day
                n += 1
        # Ausgaben in Fremdwährung: gebuchten Euro-Betrag übernehmen (für EÜR/Steuer)
        fx = sum(1 for m in self.res.covered if m.sure and self.lib.set_eur_from_bank(m.doc.id, m.tx.amount, m.tx.day))
        self.lib.docs_changed.emit()
        msg = f"{n} Rechnung(en) als bezahlt markiert." if n else "Keine Rechnung angehakt."
        if fx:
            msg += f"\n{fx} Beleg(e) in Fremdwährung: Euro-Betrag vom Konto übernommen."
        QMessageBox.information(self, "Kontoauszug", msg)

    def _copy_missing(self):
        if not self.res:
            return
        lines = [f"{_de(t.day)}\t{t.name}\t{fmt_money(t.amount)}\t{t.purpose}" for t in self.res.missing]
        QGuiApplication.clipboard().setText("\n".join(lines))

    def _open_cov(self, row, _col):
        it = self.t_cov.item(row, 0)
        if it and self.open_doc:
            self.open_doc(it.data(Qt.ItemDataRole.UserRole))
