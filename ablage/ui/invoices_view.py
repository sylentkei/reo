"""Bereich „Kundenrechnungen“: offene / bezahlte Rechnungen an Kunden, Erinnerung, Gegenrechnung Einnahmen–Ausgaben."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QMenu, QPushButton, QTabBar, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import fx
from ..suggest import fmt_money
from .responsive import FitLabel
from . import theme


def _de(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(iso) >= 10 else ""


def status_of(d) -> str:
    if d.paid_date:
        return "bezahlt"
    if d.due_date and d.due_date < date.today().isoformat():
        return "überfällig"
    return "offen"


class PaidDateDialog(QDialog):
    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.setWindowTitle("Bezahlt am")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        t = QLabel("Zahlungseingang")
        t.setObjectName("sectionTitle")
        lay.addWidget(t)
        s = QLabel(title)
        s.setObjectName("hint")
        s.setWordWrap(True)
        lay.addWidget(s)
        self.when = QDateEdit(QDate.currentDate())
        self.when.setCalendarPopup(True)
        self.when.setDisplayFormat("dd.MM.yyyy")
        lay.addWidget(self.when)
        row = QHBoxLayout()
        row.addStretch(1)
        c = QPushButton("Abbrechen")
        c.clicked.connect(self.reject)
        ok = QPushButton("Als bezahlt abhaken")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        row.addWidget(c)
        row.addWidget(ok)
        lay.addLayout(row)

    def value(self) -> str:
        return self.when.date().toString("yyyy-MM-dd")


class InvoicesView(QWidget):
    open_doc = Signal(int)
    view_doc = Signal(int)
    add_files = Signal(list)

    def __init__(self, lib, pal_getter):
        super().__init__()
        self.lib = lib
        self.pal = pal_getter
        self.setObjectName("page")
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 16)
        lay.setSpacing(12)

        from .responsive import FitLabel, CardGrid, flow
        title = QLabel("Kundenrechnungen")
        title.setObjectName("pageTitle")
        self.year = QComboBox()
        self.year.setMinimumWidth(96)
        self.year.currentIndexChanged.connect(self.reload)
        add = QPushButton("  Kundenrechnungen hinzufügen …")
        add.setObjectName("primary")
        add.setToolTip("Fertige Rechnungen an eure Kunden (PDF) – oder einfach hierher ziehen")
        add.clicked.connect(self._pick_files)
        self.write_btn = QPushButton("  Neue Rechnung schreiben …")
        self.write_btn.setObjectName("primary")
        self.write_btn.clicked.connect(self._write)
        self.bank_btn = QPushButton("  Kontoauszug abgleichen …")
        self.bank_btn.clicked.connect(self._bank)
        self._add_btn = add
        lay.addWidget(flow(title, self.year, self.write_btn, add, self.bank_btn, hspacing=16, vspacing=8))

        cards = CardGrid(min_col=200, max_cols=5, spacing=12)
        self.c_open = self._card("Offen", cards)
        self.c_overdue = self._card("Überfällig", cards)
        self.c_income = self._card("Einnahmen", cards)
        self.c_expense = self._card("Ausgaben", cards)
        self.c_result = self._card("Überschuss", cards)
        lay.addWidget(cards)
        self.vat_lbl = QLabel("")
        self.vat_lbl.setObjectName("hint")
        self.vat_lbl.setWordWrap(True)
        lay.addWidget(self.vat_lbl)

        # kompakte Umschalter (links, nur so breit wie nötig) statt über die ganze Breite gezogener Reiter
        self.tabs = QTabBar()
        self.tabs.setObjectName("chips")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setDocumentMode(True)
        for t in ("Offen", "Bezahlt", "Alle"):
            self.tabs.addTab(t)
        self.tabs.currentChanged.connect(lambda *_: self._fill())
        lay.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Status", "Rechnungsnr.", "Kunde", "Datum", "Fällig", "Betrag",
                                              "Bezahlt am"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(int(40 * theme.k()))
        self.table.cellDoubleClicked.connect(lambda r, c: self._doc_id(r) and self.view_doc.emit(self._doc_id(r)))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.table, 1)

        foot = QHBoxLayout()
        self.sel_lbl = QLabel("")
        self.sel_lbl.setObjectName("muted")
        foot.addWidget(self.sel_lbl, 1)
        self.paid_btn = QPushButton("✓  Als bezahlt abhaken")
        self.paid_btn.clicked.connect(self._mark_selected_paid)
        foot.addWidget(self.paid_btn)
        lay.addLayout(foot)
        self.table.itemSelectionChanged.connect(self._sel_changed)

        self.hint = QLabel("Rechnungen, die ihr an Kunden schreibt, hier ablegen. Zur Fälligkeit erinnert "
                           "REO: „Wurde die Rechnung bezahlt?“ – abhaken, fertig. Einnahmen zählen ab "
                           "Zahlungseingang (EÜR). Keine Steuerberatung.")
        self.hint.setObjectName("faint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self._docs = []

    def _card(self, label: str, row) -> QLabel:
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 12, 16, 12)
        lab = QLabel(label)
        lab.setObjectName("muted")
        num = FitLabel("–")
        num.setObjectName("bigNumber")
        sub = QLabel("")
        sub.setObjectName("faint")
        v.addWidget(lab)
        v.addWidget(num)
        v.addWidget(sub)
        row.addWidget(f, 1)
        num._sub = sub
        num._label = lab
        return num

    # ------------------------------------------------------------ Daten
    def _apply_features(self):
        s = self.lib.settings
        self.write_btn.setVisible(s.feat_writer)
        self.bank_btn.setVisible(s.feat_bank)
        # mit „Rechnung schreiben“ ist das der Hauptknopf, „Hinzufügen“ tritt zurück
        self._add_btn.setObjectName("" if s.feat_writer else "primary")
        self._add_btn.style().unpolish(self._add_btn)
        self._add_btn.style().polish(self._add_btn)
        self.write_btn.setIcon(theme.icon("add", self.pal().accent_fg, 16))
        self.bank_btn.setIcon(theme.icon("sum", self.pal().muted, 16))

    def _write(self):
        from .invoice_writer import InvoiceWriterDialog
        dlg = InvoiceWriterDialog(self.lib, self)
        theme.set_dark_titlebar(dlg, self.pal().dark)
        if dlg.exec():
            self.tabs.setCurrentIndex(0)
            self.refresh()

    def _bank(self):
        from .bank_dialog import BankDialog
        dlg = BankDialog(self.lib, self, open_doc=lambda i: (dlg.accept(), self.view_doc.emit(i)))
        theme.set_dark_titlebar(dlg, self.pal().dark)
        dlg.exec()
        self.refresh()

    def _dunning(self, d):
        from .invoice_writer import DunningDialog
        dlg = DunningDialog(self.lib, d, self)
        theme.set_dark_titlebar(dlg, self.pal().dark)
        dlg.exec()
        self.reload()

    def refresh(self):
        self._apply_features()
        years = {date.today().year}
        for d in self.lib.db.query(view="out"):
            for iso in (d.paid_date, d.doc_date):
                if iso:
                    years.add(int(iso[:4]))
        cur = self.year.currentData()
        self.year.blockSignals(True)
        self.year.clear()
        for y in sorted(years, reverse=True):
            self.year.addItem(str(y), y)
        self.year.setCurrentIndex(max(0, self.year.findData(cur if cur in years else date.today().year)))
        self.year.blockSignals(False)
        self.reload()

    def reload(self):
        y = self.year.currentData() or date.today().year
        s = self.lib.settings
        pal = self.pal()
        out = self.lib.db.query(view="out")
        self._all = out
        open_docs = [d for d in out if not d.paid_date]
        overdue = [d for d in open_docs if status_of(d) == "überfällig"]
        paid_y = [d for d in out if d.paid_date and d.paid_date[:4] == str(y)]

        def eur_of(d, idx, note):
            """Euro-Wert; Fremdwährung ohne Euro-Betrag wird mit dem gespeicherten EZB-Kurs geschätzt
            (oder als fehlend gezählt) – nie stillschweigend weggelassen."""
            v = d.eur()[idx]
            if v is not None or (d.currency or "EUR") == "EUR" or not d.amount:
                return v or 0
            base = (d.amount, d.net, d.vat)[idx]
            hit = None
            if fx.has_cache():
                hit = fx.to_eur(d.amount, d.currency, date.today().isoformat())
                if hit is None and d.doc_date:
                    hit = fx.to_eur(d.amount, d.currency, d.doc_date)
            if hit is None or base is None:
                note["miss"].add(d.currency)
                return 0
            note["est"] = True
            return round(base * hit[0] / d.amount, 2)

        def gsum(docs, idx=0, note=None):
            note = note if note is not None else {"est": False, "miss": set()}
            return round(sum(eur_of(d, idx, note) for d in docs), 2)

        def sub(text, note):
            if note["miss"]:
                text += f" · ohne {'/'.join(sorted(note['miss']))} (kein Kurs)"
            elif note["est"]:
                text += " · Fremdwährung ≈ Tageskurs"
            return text
        n_open, n_over, n_inc, n_exp = ({"est": False, "miss": set()} for _ in range(4))
        # Ausgaben: mit Steuer-Funktionen die Betriebsausgaben (B-…), sonst alle Rechnungen/Quittungen des Jahres
        ins = [d for d in self.lib.db.query() if d.direction != "out"]
        if s.tax_enabled:
            exp = [d for d in ins if d.tax_category.startswith("B-") and (d.tax_year or int(d.doc_date[:4] or 0)) == y]
            exp_label = "Betriebsausgaben"
        else:
            exp = [d for d in ins if d.doctype in ("Rechnung", "Quittung", "Gutschrift") and d.doc_date[:4] == str(y)]
            exp_label = "Ausgaben"
        income = gsum(paid_y, 0, n_inc)
        expense = round(sum(-eur_of(d, 0, n_exp) if d.doctype == "Gutschrift" else eur_of(d, 0, n_exp) for d in exp), 2)
        regular = s.vat_mode == "regular"
        if regular:  # bei Regelbesteuerung netto gegenrechnen
            income_n, expense_n = gsum(paid_y, 1, n_inc), round(sum(eur_of(d, 1, n_exp) for d in exp), 2)
        else:
            income_n, expense_n = income, expense
        self.c_open.setText(fmt_money(gsum(open_docs, 0, n_open)))
        self.c_open._sub.setText(sub(f"{len(open_docs)} Rechnung(en)", n_open))
        self.c_overdue.setText(fmt_money(gsum(overdue, 0, n_over)))
        self.c_overdue._sub.setText(sub(f"{len(overdue)} überfällig", n_over))
        self.c_overdue.setStyleSheet(f"color: {pal.danger};" if overdue else "")
        self.c_income._label.setText(f"Einnahmen {y}")
        self.c_income.setText(fmt_money(income_n))
        self.c_income._sub.setText(sub(f"{len(paid_y)} bezahlt" + (" · netto" if regular else ""), n_inc))
        self.c_expense._label.setText(f"{exp_label} {y}")
        self.c_expense.setText(fmt_money(expense_n))
        self.c_expense._sub.setText(sub(f"{len(exp)} Beleg(e)" + (" · netto" if regular else ""), n_exp))
        result = round(income_n - expense_n, 2)
        self.c_result._label.setText(f"Überschuss {y}" if result >= 0 else f"Verlust {y}")
        self.c_result.setText(fmt_money(result))
        self.c_result.setStyleSheet(f"color: {pal.ok if result >= 0 else pal.danger};")
        self.c_result._sub.setText("Einnahmen − Ausgaben")
        if regular:
            ust = gsum(paid_y, 2)
            vst = round(sum(eur_of(d, 2, n_exp) for d in exp), 2)
            self.vat_lbl.setText(f"Umsatzsteuer aus Einnahmen {fmt_money(ust)} − Vorsteuer {fmt_money(vst)} = "
                                 f"Zahllast {fmt_money(round(ust - vst, 2))} (Regelbesteuerung)")
        else:
            self.vat_lbl.setText("Kleinunternehmer (§ 19 UStG): keine Umsatzsteuer, keine Vorsteuer – "
                                 "Einnahmen und Ausgaben brutto. Umstellbar in den Einstellungen.")
        self._fill()

    def _fill(self):
        tab = self.tabs.currentIndex()
        docs = self._all if hasattr(self, "_all") else []
        if tab == 0:
            docs = [d for d in docs if not d.paid_date]
            docs.sort(key=lambda d: d.due_date or "9999")
        elif tab == 1:
            docs = [d for d in docs if d.paid_date]
            docs.sort(key=lambda d: d.paid_date, reverse=True)
        else:
            docs = sorted(docs, key=lambda d: d.doc_date, reverse=True)
        self._docs = docs
        allx = self._all if hasattr(self, "_all") else []
        n_open = sum(1 for d in allx if not d.paid_date)
        for i, (t, n) in enumerate((("Offen", n_open), ("Bezahlt", len(allx) - n_open), ("Alle", len(allx)))):
            self.tabs.setTabText(i, f"{t}  {n}")
        pal = self.pal()
        colors = {"bezahlt": pal.ok, "überfällig": pal.danger, "offen": theme.HUES["ochre"]}
        t = self.table
        t.setRowCount(0)
        for d in docs:
            r = t.rowCount()
            t.insertRow(r)
            st = status_of(d)
            n_rem = (d.notes or "").count("Zahlungserinnerung gesendet") + (d.notes or "").count("Mahnung gesendet")
            it = QTableWidgetItem(st + (f" · {n_rem}× erinnert" if n_rem and not d.paid_date else ""))
            it.setIcon(theme.dot_icon(colors[st]))
            it.setForeground(QColor(colors[st]))
            it.setData(Qt.ItemDataRole.UserRole, d.id)
            t.setItem(r, 0, it)
            t.setItem(r, 1, QTableWidgetItem(d.invoice_no or "–"))
            t.setItem(r, 2, QTableWidgetItem(d.company or "–"))
            t.setItem(r, 3, QTableWidgetItem(_de(d.doc_date)))
            due = QTableWidgetItem(_de(d.due_date))
            if st == "überfällig":
                due.setForeground(QColor(pal.danger))
            t.setItem(r, 4, due)
            amt = QTableWidgetItem(fmt_money(d.amount, d.currency))
            amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(r, 5, amt)
            t.setItem(r, 6, QTableWidgetItem(_de(d.paid_date)))
        from .responsive import set_empty_hint
        if docs:
            hint = ""
        elif not allx:
            hint = ("Noch keine Kundenrechnungen.\nZieh fertige Rechnungen an deine Kunden hierher "
                    "oder nimm „Kundenrechnungen hinzufügen …“.")
        elif tab == 0:
            hint = "Alles bezahlt – keine offenen Rechnungen. 🎉"
        elif tab == 1:
            hint = "Noch keine bezahlten Rechnungen.\nOffene abhaken: auswählen → „Als bezahlt abhaken“ oder Rechtsklick."
        else:
            hint = "Keine Rechnungen in diesem Jahr."
        set_empty_hint(t, hint)
        self._sel_changed()

    def _doc_id(self, row: int) -> int | None:
        it = self.table.item(row, 0)
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _selected_ids(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [i for i in (self._doc_id(r) for r in rows) if i]

    def _sel_changed(self):
        ids = set(self._selected_ids())
        docs = [d for d in self._docs if d.id in ids]
        open_sel = [d for d in docs if not d.paid_date]
        self.paid_btn.setEnabled(bool(open_sel))
        if docs:
            total = round(sum(d.eur()[0] or 0 for d in docs), 2)
            self.sel_lbl.setText(f"{len(docs)} ausgewählt · Summe {fmt_money(total)}")
        else:
            self.sel_lbl.setText("Doppelklick öffnet die Rechnung · Rechtsklick für mehr")

    # ------------------------------------------------------------ Aktionen
    def _mark_selected_paid(self):
        ids = [d.id for d in self._docs if d.id in set(self._selected_ids()) and not d.paid_date]
        if not ids:
            return
        first = next(d for d in self._docs if d.id == ids[0])
        title = f"{len(ids)} Rechnungen" if len(ids) > 1 else f"{first.invoice_no or ''} · {first.company}"
        dlg = PaidDateDialog(self, title)
        theme.set_dark_titlebar(dlg, self.pal().dark)
        if dlg.exec():
            for i in ids:
                self.lib.mark_paid(i, dlg.value())
            self.reload()

    def _menu(self, pos):
        ids = self._selected_ids()
        if not ids:
            return
        docs = [d for d in self._docs if d.id in set(ids)]
        m = QMenu(self)
        if any(not d.paid_date for d in docs):
            m.addAction(theme.icon("check", self.pal().ok, 16), "Bezahlt (heute)",
                        lambda: [self.lib.mark_paid(d.id) for d in docs if not d.paid_date] and None
                        or self.reload())
            m.addAction("Bezahlt am …", self._mark_selected_paid)
        if any(d.paid_date for d in docs):
            m.addAction("Wieder auf offen setzen", lambda: [self.lib.mark_open(d.id) for d in docs] and None
                        or self.reload())
        if len(docs) == 1 and not docs[0].paid_date and self.lib.settings.feat_dunning:
            m.addAction(theme.icon("warning", self.pal().danger, 16), "Zahlungserinnerung …",
                        lambda: self._dunning(docs[0]))
        m.addSeparator()
        if len(docs) == 1:
            m.addAction("Anzeigen", lambda: self.view_doc.emit(docs[0].id))
            m.addAction("In „Alle Dokumente“ bearbeiten", lambda: self.open_doc.emit(docs[0].id))
        m.addAction("Keine Kundenrechnung (Ausgabe)", lambda: [self.lib.set_outgoing(d.id, False) for d in docs]
                    and None or self.reload())
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _pick_files(self):
        from pathlib import Path
        files, _ = QFileDialog.getOpenFileNames(self, "Kundenrechnungen hinzufügen", str(Path.home() / "Documents"),
                                                "Rechnungen (*.pdf *.png *.jpg *.jpeg *.docx);;Alle Dateien (*)")
        if files:
            self.add_files.emit(files)

    # Dateien hierher ziehen = als Kundenrechnung aufnehmen
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.add_files.emit(paths)
