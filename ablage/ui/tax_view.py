"""Steuern: Jahresübersicht pro Kategorie, Belege markieren & summieren, Steuerpaket, Amazon-Abgleich."""
from __future__ import annotations

import webbrowser
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                               QWidget)

from .responsive import FitLabel
from .. import tax
from ..suggest import fmt_money
from . import theme

class CategoryBar(QWidget):
    """Gestapelter Balken: Anteil jeder Kategorie an den Ausgaben, mit Legende."""

    def __init__(self, pal_getter):
        super().__init__()
        self.pal = pal_getter
        self.parts: list[tuple[str, float]] = []
        self.setMinimumHeight(64)

    def set_parts(self, parts: list[tuple[str, float]]):
        self.parts = [(k, v) for k, v in parts if v > 0]
        rows = max(1, -(-len(self.parts) // 3))
        self.setFixedHeight(int((28 + rows * 22) * theme.k()) if self.parts else 0)
        self.setVisible(bool(self.parts))
        self.update()

    def paintEvent(self, e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFont, QPainter, QPainterPath
        from . import theme
        if not self.parts:
            return
        c = self.pal()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = sum(v for _, v in self.parts)
        w = self.width()
        bar = QRectF(0, 2, w, 12)
        clip = QPainterPath()
        clip.addRoundedRect(bar, theme.rad(6), theme.rad(6))
        p.setClipPath(clip)
        x = 0.0
        for k, v in self.parts:
            seg = w * v / total
            p.fillRect(QRectF(x, 2, seg + 0.5, 12), QColor(theme.category_color(k) if k else c.faint))
            x += seg
        p.setClipping(False)
        f = theme.font()
        f.setPointSizeF(8.8 * theme.k())
        p.setFont(f)
        col_w = w / 3
        for i, (k, v) in enumerate(self.parts):
            cx, cy = (i % 3) * col_w, (26 + (i // 3) * 22) * theme.k()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.category_color(k) if k else c.faint))
            p.drawEllipse(QRectF(cx, cy + 4, 9, 9))
            p.setPen(QColor(c.muted))
            txt = f"{tax.label(k, with_group=False)}  {round(v / total * 100)} %"
            p.drawText(QRectF(cx + 15, cy, col_w - 20, 18 * theme.k()), Qt.AlignmentFlag.AlignVCenter, txt)
        p.end()


MODE_LABEL = {"employee": "Angestellt", "business": "Selbstständig / Firma", "both": "Angestellt + Firma"}


def _item(text, align_right=False, data=None, color=None) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    if align_right:
        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    if color:
        it.setForeground(QColor(color))
    return it


def _table(headers: list[str], stretch_col: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().setDefaultSectionSize(36)
    t.setWordWrap(False)
    return t


class TaxView(QWidget):
    open_doc = Signal(int)

    def __init__(self, lib, palette_getter):
        super().__init__()
        self.lib = lib
        self.pal = palette_getter
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 16)
        lay.setSpacing(12)

        from .responsive import FitLabel, CardGrid, flow
        title = QLabel("Steuern")
        title.setObjectName("pageTitle")
        self.year = QComboBox()
        self.year.setMinimumWidth(100)
        self.year.currentIndexChanged.connect(self.reload)
        self.mode_lbl = QLabel("")
        self.mode_lbl.setObjectName("muted")
        self.btn_pkg = QPushButton("Steuerpaket erstellen …")
        self.btn_pkg.setObjectName("primary")
        self.btn_pkg.clicked.connect(lambda: self.make_package(selection_only=False))
        lay.addWidget(flow(title, self.year, self.mode_lbl, self.btn_pkg, hspacing=16, vspacing=8))

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # ---- Übersicht
        ov = QWidget()
        ovl = QVBoxLayout(ov)
        ovl.setContentsMargins(0, 10, 0, 0)
        self.cards = cards = CardGrid(min_col=200, max_cols=4, spacing=12)
        self.card_total = self._card("Ausgaben", cards)
        self.card_vat = self._card("Vorsteuer (Firma)", cards)
        self.card_income = self._card("Einnahmen (Firma)", cards)
        self.card_count = self._card("Belege", cards)
        ovl.addWidget(cards)
        ovl.addSpacing(6)
        self.bar = CategoryBar(self.pal)
        ovl.addWidget(self.bar)
        self.warn = QLabel("")
        self.warn.setObjectName("hint")
        self.warn.setWordWrap(True)
        ovl.addWidget(self.warn)
        self.sum_table = _table(["Kategorie", "Belege", "Netto", "MwSt", "Brutto", "Hinweis"], 5)
        self.sum_table.cellDoubleClicked.connect(self._open_category)
        ovl.addWidget(self.sum_table, 1)
        tip = QLabel("Doppelklick auf eine Kategorie zeigt ihre Belege. Die Summen trägst du in ELSTER ein; "
                     "die Belege musst du nur auf Nachfrage vorlegen. Keine Steuerberatung.")
        tip.setObjectName("faint")
        tip.setWordWrap(True)
        ovl.addWidget(tip)
        self.tabs.addTab(ov, "Übersicht")

        # ---- Belege
        bl = QWidget()
        bll = QVBoxLayout(bl)
        bll.setContentsMargins(0, 10, 0, 0)
        fr = QHBoxLayout()
        self.cat_filter = QComboBox()
        self.cat_filter.currentIndexChanged.connect(self._fill_docs)
        fr.addWidget(QLabel("Kategorie:"))
        fr.addWidget(self.cat_filter, 1)
        b_all = QPushButton("Alle markieren")
        b_all.clicked.connect(lambda: self._check_all(True))
        b_none = QPushButton("Keine")
        b_none.clicked.connect(lambda: self._check_all(False))
        fr.addWidget(b_all)
        fr.addWidget(b_none)
        bll.addLayout(fr)
        self.doc_table = _table(["", "Datum", "Firma", "Art", "Kategorie", "Netto", "MwSt", "Brutto"], 2)
        self.doc_table.itemChanged.connect(self._sel_changed)
        self.doc_table.cellDoubleClicked.connect(self._doc_dbl)
        bll.addWidget(self.doc_table, 1)
        sel = QHBoxLayout()
        self.sel_lbl = QLabel("Markiere Belege, um sie zu summieren.")
        self.sel_lbl.setObjectName("sectionTitle")
        sel.addWidget(self.sel_lbl, 1)
        self.btn_sel_pkg = QPushButton("Paket aus Markierten …")
        self.btn_sel_pkg.clicked.connect(lambda: self.make_package(selection_only=True))
        sel.addWidget(self.btn_sel_pkg)
        bll.addLayout(sel)
        self.tabs.addTab(bl, "Belege")

        # ---- Amazon
        am = QWidget()
        aml = QVBoxLayout(am)
        aml.setContentsMargins(0, 10, 0, 0)
        ar = QHBoxLayout()
        self.am_lbl = QLabel("")
        self.am_lbl.setObjectName("muted")
        self.am_lbl.setWordWrap(True)
        ar.addWidget(self.am_lbl, 1)
        b_imp = QPushButton("Bestellbericht (CSV) importieren …")
        b_imp.clicked.connect(self.import_amazon)
        b_open = QPushButton("Fehlende bei Amazon öffnen")
        b_open.clicked.connect(self._open_missing)
        ar.addWidget(b_imp)
        ar.addWidget(b_open)
        aml.addLayout(ar)
        self.am_table = _table(["Datum", "Bestellnr.", "Artikel", "Betrag", "Rechnung"], 2)
        self.am_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.am_table.cellDoubleClicked.connect(self._am_dbl)
        aml.addWidget(self.am_table, 1)
        how = QLabel("So geht's: Amazon Business → Analysen → Bestellhistorie → Bericht als CSV herunterladen "
                     "(privat: amazon.de → Konto → Datenschutz → Daten anfordern). Hier importieren. "
                     "Fehlt eine Rechnung, öffnet ein Doppelklick die Bestellung bei Amazon. Lädst du das PDF "
                     "in einen überwachten Ordner (z.B. Downloads), wird es automatisch erkannt und zugeordnet.")
        how.setObjectName("faint")
        how.setWordWrap(True)
        aml.addWidget(how)
        self.tabs.addTab(am, "Amazon")

        self._docs = []
        self._orders = []

    def _card(self, label: str, row) -> QLabel:
        from PySide6.QtWidgets import QFrame
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 12, 16, 12)
        lab = QLabel(label)
        lab.setObjectName("muted")
        num = FitLabel("–")
        num.setObjectName("bigNumber")
        v.addWidget(lab)
        v.addWidget(num)
        row.addWidget(f, 1)
        f._label = lab
        num._frame = f
        return num

    # ------------------------------------------------------------ Daten
    def refresh(self):
        mode = self.lib.settings.tax_mode
        label = MODE_LABEL.get(mode, "")
        if mode != "employee":   # Umsatzsteuer-Status mit anzeigen – gleich wie bei den Kundenrechnungen
            small = getattr(self.lib.settings, "vat_mode", "small") != "regular"
            label += " · " + ("Kleinunternehmer (§ 19)" if small else "mit Umsatzsteuer")
        self.mode_lbl.setText(label)
        self.mode_lbl.setToolTip("Ändern unter Einstellungen → Steuern bzw. → Kundenrechnungen (Umsatzsteuer)")
        # Kleinunternehmer (§ 19 UStG) dürfen keine Vorsteuer abziehen – Karte dann ausblenden
        self.card_vat._frame.setVisible(mode != "employee"
                                        and getattr(self.lib.settings, "vat_mode", "small") == "regular")
        self.card_income._frame.setVisible(mode != "employee")
        self.cards.relayout()
        years = set(self.lib.db.tax_years())
        years.add(date.today().year)
        years.add(date.today().year - 1)
        cur = self.year.currentData()
        self.year.blockSignals(True)
        self.year.clear()
        for y in sorted(years, reverse=True):
            self.year.addItem(str(y), y)
        default = cur if cur in years else (date.today().year - 1 if date.today().month <= 6 else date.today().year)
        self.year.setCurrentIndex(max(0, self.year.findData(default)))
        self.year.blockSignals(False)
        self.reload()

    def reload(self):
        y = self.year.currentData()
        if y is None:
            return
        self._docs = self.lib.db.query(tax_only=True, tax_year=y)
        sums = tax.summarize(self._docs)
        order = {k: i for i, k in enumerate(tax.categories_for("both"))}
        keys = sorted(sums, key=lambda k: order.get(k, 999))
        pal = self.pal()
        small = getattr(self.lib.settings, "vat_mode", "small") != "regular"
        t = self.sum_table
        t.setColumnHidden(2, small)               # Netto/MwSt sind für Kleinunternehmer ohne Bedeutung
        t.setColumnHidden(3, small)
        t.setRowCount(0)
        for k in keys:
            cs = sums[k]
            r = t.rowCount()
            t.insertRow(r)
            it = _item(tax.label(k), data=k, color=None if k else pal.danger)
            it.setIcon(theme.dot_icon(theme.category_color(k) if k else pal.faint))
            t.setItem(r, 0, it)
            t.setItem(r, 1, _item(str(cs.count), True))
            t.setItem(r, 2, _item(fmt_money(cs.net), True))
            t.setItem(r, 3, _item(fmt_money(cs.vat), True))
            t.setItem(r, 4, _item(fmt_money(cs.gross), True))
            t.setItem(r, 5, _item(tax.deductible_hint(k, cs, small), color=pal.muted))
        expenses = sum(cs.gross for k, cs in sums.items() if not k.startswith("E-"))
        vat_in = sum(cs.vat for k, cs in sums.items() if k.startswith("B-"))
        income = sum(cs.gross for k, cs in sums.items() if k.startswith("E-"))
        self.card_total.setText(fmt_money(round(expenses, 2)))
        self.card_vat.setText(fmt_money(round(vat_in, 2)))
        self.card_income.setText(fmt_money(round(income, 2)))
        self.card_count.setText(str(len(self._docs)))
        self.bar.set_parts([(k, sums[k].gross) for k in keys if not k.startswith("E-")])
        warns = []
        no_amount = sum(cs.missing_amount for cs in sums.values())
        if no_amount:
            warns.append(f"{no_amount} Beleg(e) ohne Betrag")
        if "" in sums:
            warns.append(f"{sums[''].count} Beleg(e) ohne Kategorie")
        foreign = [d for d in self._docs if (d.currency or "EUR") != "EUR" and d.amount is not None
                   and d.amount_eur is None]
        if foreign:
            warns.append(f"{len(foreign)} Beleg(e) in Fremdwährung ohne Euro-Betrag – im Dokument "
                         "„Kurs vorschlagen“ oder den Betrag vom Kontoauszug eintragen")
        self.warn.setText("⚠  " + " · ".join(warns) + " – bitte nachtragen." if warns else "")
        from .responsive import set_empty_hint
        set_empty_hint(t, "" if keys else
                       f"Noch keine Belege für {y}.\nRechnungen im Formular als „steuerlich relevant“ "
                       "markieren – dann erscheinen sie hier.")
        # Kategorie-Filter
        cur = self.cat_filter.currentData()
        self.cat_filter.blockSignals(True)
        self.cat_filter.clear()
        self.cat_filter.addItem("Alle Kategorien", None)
        for k in keys:
            self.cat_filter.addItem(tax.label(k), k)
        i = self.cat_filter.findData(cur)
        self.cat_filter.setCurrentIndex(max(0, i))
        self.cat_filter.blockSignals(False)
        self._fill_docs()
        self._fill_amazon()

    def _fill_docs(self):
        cat = self.cat_filter.currentData()
        docs = [d for d in self._docs if cat is None or (d.tax_category or "") == cat]
        t = self.doc_table
        t.blockSignals(True)
        t.setRowCount(0)
        for d in docs:
            r = t.rowCount()
            t.insertRow(r)
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            chk.setCheckState(Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, d.id)
            t.setItem(r, 0, chk)
            dt = d.doc_date
            t.setItem(r, 1, _item(f"{dt[8:10]}.{dt[5:7]}.{dt[:4]}" if len(dt) == 10 else dt))
            t.setItem(r, 2, _item(d.company))
            t.setItem(r, 3, _item(d.doctype))
            cat_it = _item(tax.label(d.tax_category, with_group=False))
            cat_it.setIcon(theme.dot_icon(theme.category_color(d.tax_category) if d.tax_category
                                          else self.pal().faint))
            t.setItem(r, 4, cat_it)
            t.item(r, 3).setForeground(theme.pill_colors(theme.type_color(d.doctype), self.pal())[1])
            gross, net, vat = d.eur()
            t.setItem(r, 5, _item(fmt_money(net), True))
            t.setItem(r, 6, _item(fmt_money(vat), True))
            if gross is not None:
                txt = fmt_money(gross)
                if (d.currency or "EUR") != "EUR":
                    txt += f"  ({fmt_money(d.amount, d.currency)})"
                t.setItem(r, 7, _item(txt, True))
            else:
                missing = "Euro-Betrag fehlt" if d.amount is not None else "fehlt"
                t.setItem(r, 7, _item(missing, True, color=self.pal().danger))
        t.blockSignals(False)
        from .responsive import set_empty_hint
        set_empty_hint(t, "" if docs else ("Keine Belege in dieser Kategorie." if cat is not None
                                           else "Noch keine Belege in diesem Jahr."))
        self._sel_changed()

    def _checked_ids(self) -> list[int]:
        t = self.doc_table
        return [t.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in range(t.rowCount())
                if t.item(r, 0) and t.item(r, 0).checkState() == Qt.CheckState.Checked]

    def _sel_changed(self, *_):
        ids = set(self._checked_ids())
        docs = [d for d in self._docs if d.id in ids]
        if not docs:
            self.sel_lbl.setText("Markiere Belege, um sie zu summieren.")
            self.btn_sel_pkg.setEnabled(False)
            return
        vals = [d.eur() for d in docs]
        g = sum(x[0] or 0 for x in vals)
        n = sum((x[1] if x[1] is not None else (x[0] or 0) - (x[2] or 0)) for x in vals)
        v = sum(x[2] or 0 for x in vals)
        self.sel_lbl.setText(f"{len(docs)} markiert · Summe {fmt_money(round(g, 2))}"
                             f"   (netto {fmt_money(round(n, 2))} · MwSt {fmt_money(round(v, 2))})")
        self.btn_sel_pkg.setEnabled(True)

    def _check_all(self, on: bool):
        t = self.doc_table
        t.blockSignals(True)
        for r in range(t.rowCount()):
            t.item(r, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        t.blockSignals(False)
        self._sel_changed()

    def _open_category(self, row, _col):
        k = self.sum_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        i = self.cat_filter.findData(k)
        if i >= 0:
            self.cat_filter.setCurrentIndex(i)
        self.tabs.setCurrentIndex(1)

    def _doc_dbl(self, row, _col):
        doc_id = self.doc_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        self.open_doc.emit(doc_id)

    # ------------------------------------------------------------ Steuerpaket
    def make_package(self, selection_only: bool):
        y = self.year.currentData()
        if selection_only:
            ids = set(self._checked_ids())
            docs = [d for d in self._docs if d.id in ids]
        else:
            docs = list(self._docs)
        if not docs:
            QMessageBox.information(self, "Steuerpaket", f"Für {y} sind noch keine Belege als steuerrelevant markiert.")
            return
        suffix = "-Auswahl" if selection_only else ""
        default = Path.home() / "Desktop" / f"Steuer-{y}{suffix}.zip"
        fn, _ = QFileDialog.getSaveFileName(self, "Steuerpaket speichern", str(default), "ZIP-Archiv (*.zip)")
        if not fn:
            return
        try:
            out = tax.build_package(self.lib.db, docs, y, Path(fn), self.lib.settings.tax_mode,
                                    getattr(self.lib.settings, "vat_mode", "small") != "regular")
        except OSError as e:
            QMessageBox.warning(self, "Steuerpaket", f"Fehler beim Erstellen:\n{e}")
            return
        from .detail import show_in_explorer
        show_in_explorer(out)

    # ------------------------------------------------------------ Amazon
    def import_amazon(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Amazon-Bestellbericht importieren",
                                            str(Path.home() / "Downloads"), "CSV (*.csv *.txt)")
        if not fn:
            return
        try:
            orders = tax.parse_amazon_csv(Path(fn))
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Amazon-Import", str(e))
            return
        if not orders:
            QMessageBox.information(self, "Amazon-Import", "Keine Bestellungen in der Datei gefunden.")
            return
        self.lib.db.amazon_upsert(orders)
        self.tabs.setCurrentIndex(2)
        self._fill_amazon()
        QMessageBox.information(self, "Amazon-Import", f"{len(orders)} Bestellungen importiert.")

    def _fill_amazon(self):
        y = self.year.currentData()
        self._orders = self.lib.db.amazon_orders(y)
        pal = self.pal()
        t = self.am_table
        t.setRowCount(0)
        missing = 0
        total = 0.0
        for o in self._orders:
            r = t.rowCount()
            t.insertRow(r)
            dt = o["order_date"] or ""
            t.setItem(r, 0, _item(f"{dt[8:10]}.{dt[5:7]}.{dt[:4]}" if len(dt) == 10 else dt, data=o["order_no"]))
            t.setItem(r, 1, _item(o["order_no"]))
            t.setItem(r, 2, _item(o["items"] or ""))
            t.setItem(r, 3, _item(fmt_money(o["amount"]), True))
            has = bool(o["doc_ids"])
            if not has:
                missing += 1
            total += o["amount"] or 0
            t.setItem(r, 4, _item("✓ vorhanden" if has else "fehlt – Doppelklick", color=pal.ok if has else pal.danger))
        if self._orders:
            self.am_lbl.setText(f"{len(self._orders)} Bestellungen in {y} · Summe {fmt_money(round(total, 2))} · "
                                f"{missing} ohne Rechnung")
        else:
            self.am_lbl.setText(f"Noch keine Amazon-Bestellungen für {y} importiert.")
        from .responsive import set_empty_hint
        set_empty_hint(t, "" if self._orders else
                       "Noch kein Amazon-Bestellbericht importiert.\nDamit siehst du, zu welchen "
                       "Bestellungen noch die Rechnung fehlt.")

    def _am_dbl(self, row, _col):
        o = self._orders[row]
        if o["doc_ids"]:
            self.open_doc.emit(int(str(o["doc_ids"]).split(",")[0]))
        else:
            webbrowser.open(tax.amazon_order_url(o["order_no"]))

    def _open_missing(self):
        rows = sorted({i.row() for i in self.am_table.selectedIndexes()})
        targets = [self._orders[r] for r in rows] if rows else self._orders
        targets = [o for o in targets if not o["doc_ids"]]
        if not targets:
            QMessageBox.information(self, "Amazon", "Für alle (ausgewählten) Bestellungen ist eine Rechnung vorhanden.")
            return
        if len(targets) > 10:
            r = QMessageBox.question(self, "Amazon", f"{len(targets)} Bestellungen im Browser öffnen? "
                                     "(Tipp: Zeilen markieren, um nur diese zu öffnen)")
            if r != QMessageBox.StandardButton.Yes:
                return
        for o in targets:
            webbrowser.open(tax.amazon_order_url(o["order_no"]))
