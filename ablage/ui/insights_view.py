"""Seite „Überblick“ (Zusatzfunktionen): Jahresrückblick, fehlende Monatsrechnungen, Garantie."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHeaderView, QLabel, QPushButton, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import analysis
from ..suggest import fmt_money
from . import theme
from .responsive import FitLabel, CardGrid, flow, set_empty_hint, wrap_label

MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


def _de(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(iso) >= 10 else ""


class MonthBars(QWidget):
    """12 Monatsbalken: Ausgaben (Akzent) und – falls vorhanden – Einnahmen (grün) nebeneinander."""

    def __init__(self, pal_getter):
        super().__init__()
        self.pal = pal_getter
        self.exp, self.inc = [0.0] * 12, [0.0] * 12
        self.setMinimumHeight(int(190 * theme.k()))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, exp, inc):
        self.exp, self.inc = exp, inc
        self.update()

    def sizeHint(self):
        return QSize(600, int(200 * theme.k()))

    def paintEvent(self, _e):
        c = self.pal()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = theme.font(point_size=8 * theme.k())
        p.setFont(f)
        w, h = self.width(), self.height()
        foot = int(22 * theme.k())
        top = int(16 * theme.k())
        both = any(self.inc)
        mx = max(self.exp + self.inc + [1.0])
        slot = w / 12
        bw = slot * (0.32 if both else 0.56)
        for i in range(12):
            x0 = i * slot + (slot - (2 * bw + 3 if both else bw)) / 2
            for j, (vals, col) in enumerate(((self.exp, c.accent), (self.inc, c.ok)) if both else
                                            ((self.exp, c.accent),)):
                v = vals[i]
                bh = (h - foot - top) * (v / mx) if v > 0 else 0
                r = QRectF(x0 + j * (bw + 3), h - foot - bh, bw, bh)
                if bh > 0:
                    path = QPainterPath()
                    rad = min(theme.rad(5), bw / 2, bh)
                    path.addRoundedRect(r, rad, rad)
                    p.fillPath(path, QColor(col))
            p.setPen(QColor(c.faint))
            p.drawText(QRectF(i * slot, h - foot + 4, slot, foot - 4), Qt.AlignmentFlag.AlignHCenter, MONTHS[i])
        p.setPen(QColor(c.muted))
        p.drawText(QRectF(0, 0, w, top), Qt.AlignmentFlag.AlignRight,
                   ("■ Ausgaben  ■ Einnahmen" if both else "■ Ausgaben") + f"   max. {fmt_money(round(mx, 2))}")
        p.end()


def _table(headers, stretch: int) -> QTableWidget:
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
    t.setMinimumHeight(int(170 * theme.k()))
    return t


def _right(text: str) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return it


class InsightsView(QWidget):
    open_doc = Signal(int)

    def __init__(self, lib, pal_getter):
        super().__init__()
        self.lib = lib
        self.pal = pal_getter
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 16)
        lay.setSpacing(14)
        title = QLabel("Überblick")
        title.setObjectName("pageTitle")
        self.year = QComboBox()
        self.year.setMinimumWidth(96)
        self.year.currentIndexChanged.connect(self.reload)
        lay.addWidget(flow(title, self.year, hspacing=16))

        # --- Jahresrückblick
        self.sec_review = QWidget()
        rv = QVBoxLayout(self.sec_review)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(10)
        h = QLabel("Jahresrückblick")
        h.setObjectName("sectionTitle")
        rv.addWidget(h)
        cards = CardGrid(min_col=190, max_cols=4, spacing=12)
        self.k_exp = self._card("Ausgaben", cards)
        self.k_inc = self._card("Einnahmen", cards)
        self.k_cnt = self._card("Belege", cards)
        self.k_avg = self._card("Ø pro Monat", cards)
        rv.addWidget(cards)
        box = QFrame()
        box.setObjectName("card")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(16, 12, 16, 12)
        self.bars = MonthBars(self.pal)
        bl.addWidget(self.bars)
        rv.addWidget(box)
        tops = CardGrid(min_col=300, max_cols=2, spacing=12)
        self.top_comp = self._list_card("Wohin das Geld ging", tops)
        self.top_cat = self._list_card("Nach Kategorie", tops)
        rv.addWidget(tops)
        self.facts = wrap_label("", "hint")
        rv.addWidget(self.facts)
        lay.addWidget(self.sec_review)

        # --- Wiederkehrende Rechnungen
        self.sec_rec = QWidget()
        v = QVBoxLayout(self.sec_rec)
        v.setContentsMargins(0, 6, 0, 0)
        h = QLabel("Regelmäßige Rechnungen")
        h.setObjectName("sectionTitle")
        v.addWidget(h)
        v.addWidget(wrap_label("Erkannt an mindestens drei Rechnungen im gleichen Rhythmus (jährliche ab zwei). "
                               "„fehlt“ = die nächste ist überfällig – im Kundenportal nachsehen.", "hint"))
        self.t_rec = _table(["Status", "Firma", "Rhythmus", "Ø Betrag", "Letzte", "Nächste erwartet"], 1)
        self.t_rec.cellDoubleClicked.connect(lambda r, _c: self._open_row(self.t_rec, r))
        v.addWidget(self.t_rec)
        lay.addWidget(self.sec_rec)

        # --- Garantie
        self.sec_war = QWidget()
        v = QVBoxLayout(self.sec_war)
        v.setContentsMargins(0, 6, 0, 0)
        h = QLabel("Garantie")
        h.setObjectName("sectionTitle")
        v.addWidget(h)
        self.t_war = _table(["Firma", "Gekauft", "Betrag", "Garantie bis", "Noch"], 0)
        self.t_war.cellDoubleClicked.connect(lambda r, _c: self._open_row(self.t_war, r))
        v.addWidget(self.t_war)
        cand_lbl = QLabel("Könnten Garantie haben")
        cand_lbl.setObjectName("muted")
        v.addWidget(cand_lbl)
        self.t_cand = _table(["", "Firma", "Gekauft", "Betrag", "Art"], 1)
        self.t_cand.cellDoubleClicked.connect(lambda r, _c: self._open_row(self.t_cand, r, col=1))
        v.addWidget(self.t_cand)
        add = QPushButton("Garantie merken (2 Jahre ab Kauf)")
        add.clicked.connect(self._add_warranty)
        v.addWidget(flow(add))
        lay.addWidget(self.sec_war)
        lay.addStretch(1)

    def _card(self, label, grid) -> QLabel:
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
        grid.add(f)
        return num

    def _list_card(self, label, grid) -> QLabel:
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 12, 16, 12)
        lab = QLabel(label)
        lab.setObjectName("sectionTitle")
        body = QLabel("")
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        v.addWidget(lab)
        v.addWidget(body)
        grid.add(f)
        return body

    # ------------------------------------------------------------ Daten
    def refresh(self):
        s = self.lib.settings
        self.sec_review.setVisible(s.feat_review)
        self.sec_rec.setVisible(s.feat_recurring)
        self.sec_war.setVisible(s.feat_warranty)
        self.year.setVisible(s.feat_review)
        years = sorted({int(d.doc_date[:4]) for d in self.lib.db.query() if d.doc_date[:4].isdigit()}
                       | {date.today().year}, reverse=True)
        cur = self.year.currentData()
        self.year.blockSignals(True)
        self.year.clear()
        for y in years:
            self.year.addItem(str(y), y)
        self.year.setCurrentIndex(max(0, self.year.findData(cur if cur in years else years[0])))
        self.year.blockSignals(False)
        self.reload()

    def reload(self):
        s = self.lib.settings
        docs = self.lib.db.query()
        pal = self.pal()
        if s.feat_review:
            y = self.year.currentData() or date.today().year
            r = analysis.review(docs, y, s.tax_enabled)
            self.k_exp.setText(fmt_money(r.expenses))
            self.k_inc.setText(fmt_money(r.income))
            self.k_cnt.setText(str(r.count))
            months = 12 if y < date.today().year else max(1, date.today().month)
            self.k_avg.setText(fmt_money(round(r.expenses / months, 2)))
            self.bars.set_data(r.exp_month, r.inc_month)

            def rows(items, total):
                out = []
                for name, val, *rest in items:
                    share = val / total * 100 if total else 0
                    extra = f" · {rest[0]}×" if rest else ""
                    out.append(f"<tr><td>{name}</td><td align='right'><b>{fmt_money(val)}</b></td>"
                               f"<td align='right' style='color:{pal.faint}'>&nbsp;{share:.0f} %{extra}</td></tr>")
                return "<table width='100%' cellspacing='4'>" + "".join(out) + "</table>" if out else \
                    f"<span style='color:{pal.faint}'>Noch keine Belege mit Betrag.</span>"
            self.top_comp.setText(rows(r.top_companies, r.expenses))
            self.top_cat.setText(rows(r.top_categories, r.expenses) if s.tax_enabled else
                                 f"<span style='color:{pal.faint}'>Steuer-Funktionen sind aus.</span>")
            facts = []
            if r.busiest_month is not None:
                facts.append(f"Teuerster Monat: {MONTHS[r.busiest_month]} ({fmt_money(r.exp_month[r.busiest_month])})")
            if r.biggest is not None:
                facts.append(f"Größte Einzelausgabe: {r.biggest.company} {fmt_money(r.biggest.eur()[0])} "
                             f"am {_de(r.biggest.doc_date)}")
            self.facts.setText("  ·  ".join(facts))
        if s.feat_recurring:
            t = self.t_rec
            t.setRowCount(0)
            colors = {"fehlt": pal.danger, "bald": theme.HUES["amber"], "ok": pal.ok, "beendet?": pal.faint}
            for rec in analysis.recurring(docs):
                i = t.rowCount()
                t.insertRow(i)
                st = QTableWidgetItem(rec.status)
                st.setIcon(theme.dot_icon(colors[rec.status]))
                st.setForeground(QColor(colors[rec.status]))
                st.setData(Qt.ItemDataRole.UserRole, rec.last_id)
                t.setItem(i, 0, st)
                t.setItem(i, 1, QTableWidgetItem(f"{rec.company}  ({rec.count}×)"))
                t.setItem(i, 2, QTableWidgetItem(rec.rhythm))
                t.setItem(i, 3, _right(fmt_money(rec.avg_amount)))
                t.setItem(i, 4, QTableWidgetItem(_de(rec.last)))
                t.setItem(i, 5, QTableWidgetItem(_de(rec.next_due)))
            set_empty_hint(t, "" if t.rowCount() else "Noch keine regelmäßigen Rechnungen erkannt – dafür braucht "
                                                       "REO mindestens drei Rechnungen derselben Firma.")
        if s.feat_warranty:
            today = date.today()
            t = self.t_war
            t.setRowCount(0)
            for d in sorted((d for d in docs if d.warranty_until), key=lambda d: d.warranty_until):
                i = t.rowCount()
                t.insertRow(i)
                it = QTableWidgetItem(d.company or d.title)
                it.setData(Qt.ItemDataRole.UserRole, d.id)
                t.setItem(i, 0, it)
                t.setItem(i, 1, QTableWidgetItem(_de(d.doc_date)))
                t.setItem(i, 2, _right(fmt_money(d.eur()[0])))
                t.setItem(i, 3, QTableWidgetItem(_de(d.warranty_until)))
                left = (date.fromisoformat(d.warranty_until) - today).days
                rest = QTableWidgetItem("abgelaufen" if left < 0 else f"{left} Tage" if left < 60 else
                                        f"{left // 30} Monate")
                rest.setForeground(QColor(pal.faint if left < 0 else pal.danger if left < 60 else pal.ok))
                t.setItem(i, 4, rest)
            set_empty_hint(t, "" if t.rowCount() else "Noch keine Garantie eingetragen – im Formular eines "
                                                       "Belegs „Garantie bis“ anhaken oder unten auswählen.")
            t = self.t_cand
            t.setRowCount(0)
            for d in analysis.warranty_candidates(docs, today)[:60]:
                i = t.rowCount()
                t.insertRow(i)
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                chk.setCheckState(Qt.CheckState.Unchecked)
                chk.setData(Qt.ItemDataRole.UserRole, d.id)
                t.setItem(i, 0, chk)
                name = QTableWidgetItem(d.company + (f" – {d.notes.splitlines()[0][:50]}" if d.notes else ""))
                name.setData(Qt.ItemDataRole.UserRole, d.id)
                t.setItem(i, 1, name)
                t.setItem(i, 2, QTableWidgetItem(_de(d.doc_date)))
                t.setItem(i, 3, _right(fmt_money(d.eur()[0])))
                t.setItem(i, 4, QTableWidgetItem(d.doctype))
            set_empty_hint(t, "" if t.rowCount() else "Keine weiteren Käufe der letzten zwei Jahre gefunden.")

    def _open_row(self, t, row, col=0):
        it = t.item(row, col)
        if it and it.data(Qt.ItemDataRole.UserRole):
            self.open_doc.emit(int(it.data(Qt.ItemDataRole.UserRole)))

    def _add_warranty(self):
        from .detail import WARRANTY_NOTE
        n = 0
        for r in range(self.t_cand.rowCount()):
            it = self.t_cand.item(r, 0)
            if not it or it.checkState() != Qt.CheckState.Checked:
                continue
            d = self.lib.db.get(int(it.data(Qt.ItemDataRole.UserRole)))
            if d is None:
                continue
            bought = date.fromisoformat(d.doc_date)
            try:
                until = bought.replace(year=bought.year + 2)
            except ValueError:
                until = bought + timedelta(days=730)
            d.warranty_until = until.isoformat()
            if not d.remind_at:
                d.remind_at = f"{(until - timedelta(days=30)).isoformat()}T09:00"
                d.remind_note = f"{WARRANTY_NOTE}{d.company} – Garantie endet am {_de(d.warranty_until)}"
            self.lib.db.save(d)
            n += 1
        if n:
            self.lib.docs_changed.emit()
            self.reload()
