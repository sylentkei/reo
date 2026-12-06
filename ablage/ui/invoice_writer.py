"""Zusatzfunktionen „Kundenrechnungen schreiben“ und „Zahlungserinnerungen“ (beide in den Einstellungen aus/an).

Die Rechnung wird als PDF erzeugt (Qt, offline), sofort als offene Kundenrechnung abgelegt und bekommt
die nächste Nummer aus dem Nummernkreis. Pflichtangaben nach § 14 UStG sind im Formular vorgesehen.
"""
from __future__ import annotations

import re

import html
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QMarginsF, QSizeF, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QTableWidget, QVBoxLayout, QWidget)

from ..db import Doc
from ..suggest import fmt_money, folder_from_pattern
from . import theme
from .responsive import flow, wrap_label


def _de(d: date | str) -> str:
    if isinstance(d, str):
        return f"{d[8:10]}.{d[5:7]}.{d[:4]}" if len(d) >= 10 else d
    return d.strftime("%d.%m.%Y")


def _esc(s: str) -> str:
    return html.escape(s or "").replace("\n", "<br>")


def next_number(settings, when: date | None = None) -> str:
    when = when or date.today()
    pat = settings.inv_no_pattern or "RE-{jahr}-{nr}"
    n = int(settings.inv_next_no or 1)
    # {nr} = dreistellig (001), {nr:4} oder {nr:04} = vierstellig (0001) usw.
    pat = re.sub(r"\{nr:0?(\d)\}", lambda m: f"{n:0{int(m.group(1))}d}", pat)
    return pat.replace("{jahr}", str(when.year)).replace("{nr}", f"{n:03d}")


LOGO_MAX_MM = (48.0, 20.0)      # Logo auf der Rechnung: höchstens so breit/hoch


def load_logo(path: str):
    """Rechnungslogo als QImage (PNG/JPG/SVG; weißer Rand wird wie beim App-Logo entfernt) oder None."""
    if not path or not Path(path).is_file():
        return None
    from . import brand
    return brand.load_custom(path)


def copy_logo(src: str) -> str:
    """Kopie im Programmordner ablegen (bleibt, auch wenn das Original verschoben wird). Gibt den neuen Pfad."""
    import shutil
    import time

    from ..config import APPDATA
    d = APPDATA / "logo"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"rechnungslogo_{int(time.time())}{Path(src).suffix.lower()}"
    shutil.copy2(src, dst)
    return str(dst)


def cleanup_invoice_logos(keep: str) -> None:
    from ..config import APPDATA
    for f in (APPDATA / "logo").glob("rechnungslogo_*"):
        if str(f) != keep:
            try:
                f.unlink()
            except OSError:
                pass


def terms_note(s) -> str:
    """Hinweissatz zu den AGB (leer, wenn keine AGB eingestellt)."""
    mode = getattr(s, "inv_terms_mode", "none")
    if mode == "attach" and (s.inv_terms or "").strip():
        return "Es gelten unsere Allgemeinen Geschäftsbedingungen (siehe Anlage)."
    if mode in ("note", "attach") and (s.inv_terms_url or "").strip():
        return f"Es gelten unsere Allgemeinen Geschäftsbedingungen, abrufbar unter {s.inv_terms_url.strip()}."
    if mode == "note":
        return "Es gelten unsere Allgemeinen Geschäftsbedingungen."
    return ""


def write_pdf(html_body: str, dest: Path, logo=None) -> None:
    w = QPdfWriter(str(dest))
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setPageMargins(QMarginsF(20, 16, 18, 16), QPageLayout.Unit.Millimeter)
    w.setResolution(300)
    w.setTitle(dest.stem)
    w.setCreator("REO – Rechnungen einfach organisieren")
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(w)       # pt-Angaben in Druckerauflösung, sonst winzig
    f = QFont("Segoe UI")
    f.setPointSizeF(9.5)
    f.setWeight(QFont.Weight.Normal)
    doc.setDefaultFont(f)
    doc.setDefaultStyleSheet(_CSS)
    if logo is not None and not logo.isNull():
        # QTextDocument rechnet Bildgrößen in 96-dpi-Pixeln und skaliert selbst auf die Druckerauflösung
        px_mm = 96 / 25.4
        sc = min(LOGO_MAX_MM[0] * px_mm / logo.width(), LOGO_MAX_MM[1] * px_mm / logo.height())
        lw, lh = round(logo.width() * sc), round(logo.height() * sc)
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl("reo://logo"), logo)
        html_body = html_body.replace("<!--LOGO-->", f"<img src='reo://logo' width='{lw}' height='{lh}'><br><br>")
    doc.setHtml(html_body)
    rect = w.pageLayout().paintRectPixels(w.resolution())
    doc.setPageSize(QSizeF(rect.size()))
    doc.print_(w)


_CSS = """
body { font-family: 'Segoe UI', Arial; font-size: 9.5pt; font-weight: 400; color: #1b1b1b; }
.small { font-size: 7.5pt; color: #555; }
h1 { font-size: 20pt; font-weight: 700; margin: 0; }
td { padding: 3px 6px; vertical-align: top; }
th { padding: 5px 6px; text-align: left; font-weight: 700; border-bottom: 1px solid #333; }
.r { text-align: right; }
.sum td { font-weight: 700; border-top: 1px solid #333; }
"""


def invoice_html(s, data: dict) -> str:
    """data: customer, address, number, date (date), service, items [(text, qty, price)], vat_rate, due (date),
    note"""
    sender_lines = [ln for ln in (s.inv_sender or "").splitlines() if ln.strip()]
    sender_one = " · ".join(sender_lines)
    small = s.vat_mode == "small"
    rate = 0.0 if small else float(data.get("vat_rate") or 0)
    rows, net = [], 0.0
    for i, (text, qty, price) in enumerate(data["items"], 1):
        total = round(qty * price, 2)
        net += total
        q = f"{qty:g}".replace(".", ",")
        rows.append(f"<tr><td>{i}</td><td>{_esc(text)}</td><td class='r'>{q}</td>"
                    f"<td class='r'>{fmt_money(price)}</td><td class='r'>{fmt_money(total)}</td></tr>")
    net = round(net, 2)
    vat = round(net * rate / 100, 2)
    gross = round(net + vat, 2)
    if small:
        totals = (f"<tr class='sum'><td colspan='4' class='r'>Gesamtbetrag</td><td class='r'>{fmt_money(gross)}"
                  "</td></tr>")
        vat_note = "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet."
    else:
        totals = (f"<tr><td colspan='4' class='r'>Nettobetrag</td><td class='r'>{fmt_money(net)}</td></tr>"
                  f"<tr><td colspan='4' class='r'>zzgl. {rate:g} % USt</td><td class='r'>{fmt_money(vat)}</td></tr>"
                  f"<tr class='sum'><td colspan='4' class='r'>Gesamtbetrag</td><td class='r'>{fmt_money(gross)}</td></tr>")
        vat_note = ""
    pay = f"Bitte überweisen Sie den Betrag bis zum <b>{_de(data['due'])}</b> ohne Abzug"
    pay += f" auf folgendes Konto: {_esc(s.inv_bank)}." if s.inv_bank else "."
    foot = " · ".join(x for x in (sender_one, s.inv_contact, s.inv_bank,
                                   ("Steuernr./USt-IdNr.: " + s.inv_taxid) if s.inv_taxid else "") if x)
    head_right = "<br>".join(_esc(x) for x in sender_lines) + (f"<br>{_esc(s.inv_contact)}" if s.inv_contact else "")
    note = f"<p>{_esc(data['note'])}</p>" if data.get("note") else ""
    with_terms = data.get("terms", True)
    tnote = terms_note(s) if with_terms else ""
    terms_p = f"<p>{_esc(tnote)}</p>" if tnote else ""
    attach = ""
    if with_terms and getattr(s, "inv_terms_mode", "none") == "attach" and (s.inv_terms or "").strip():
        attach = (f"<div style='page-break-before: always'></div><h1 style='font-size:14pt'>Allgemeine "
                  f"Geschäftsbedingungen</h1><p class='small'>{_esc(sender_one)}</p><br>"
                  f"<p style='font-size:8.5pt'>{_esc(s.inv_terms.strip())}</p>")
    data["_net"], data["_vat"], data["_gross"], data["_rate"] = net, vat, gross, rate
    return f"""
<table width='100%'><tr>
 <td width='58%'><br><br><span class='small'>{_esc(sender_one)}</span><br><br>
   <b>{_esc(data['customer'])}</b><br>{_esc(data['address'])}</td>
 <td width='42%' class='r'><!--LOGO-->{head_right}</td></tr></table>
<br><br>
<h1>Rechnung</h1>
<table>
 <tr><td>Rechnungsnummer:</td><td><b>{_esc(data['number'])}</b></td></tr>
 <tr><td>Rechnungsdatum:</td><td>{_de(data['date'])}</td></tr>
 <tr><td>Leistungsdatum:</td><td>{_esc(data.get('service') or _de(data['date']))}</td></tr>
</table>
<br>
<table width='100%' cellspacing='0'>
 <tr><th width='7%'>Pos.</th><th width='51%'>Beschreibung</th><th width='10%' class='r'>Menge</th>
     <th width='16%' class='r'>Einzelpreis</th><th width='16%' class='r'>Gesamt</th></tr>
 {''.join(rows)}
 {totals}
</table>
<p>{vat_note}</p>
<p>{pay}</p>
{note}
{terms_p}
<p>{_esc(s.inv_footer)}</p>
<br><br>
<p class='small'>{_esc(foot)}</p>
{attach}
"""


def plain_text(s, data: dict) -> str:
    """Text fürs Suchen (ohne PDF erneut zu lesen)."""
    lines = [s.inv_sender, "", f"Rechnung an: {data['customer']}", data["address"],
             f"Rechnung Nr. {data['number']}", f"Rechnungsdatum: {_de(data['date'])}"]
    lines += [f"{t} {q:g} x {fmt_money(p)}" for t, q, p in data["items"]]
    lines += [f"Gesamtbetrag {fmt_money(data['_gross'])}", f"Zahlbar bis {_de(data['due'])}"]
    return "\n".join(x for x in lines if x is not None)


class InvoiceWriterDialog(QDialog):
    """Neue Kundenrechnung schreiben -> PDF -> als offene Kundenrechnung ablegen."""

    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib = lib
        s = self.s = lib.settings
        self.setWindowTitle("Neue Rechnung")
        self.resize(820, 760)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("page")
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 18, 24, 12)
        lay.setSpacing(10)
        t = QLabel("Neue Rechnung")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        if not s.inv_sender.strip():
            warn = wrap_label("⚠  Noch kein Absender eingetragen – Einstellungen → „Rechnungen schreiben“. "
                              "Name, Anschrift und Steuernummer sind Pflichtangaben.", "warnBox")
            lay.addWidget(warn)

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.customer = QComboBox()
        self.customer.setEditable(True)
        known = sorted(set(s.customers) | {d.company for d in lib.db.query(view="out") if d.company})
        self.customer.addItems(known)
        self.customer.setCurrentText("")
        self.customer.lineEdit().setPlaceholderText("Kunde / Firma")
        self.customer.currentTextChanged.connect(self._fill_address)
        self.address = QPlainTextEdit()
        self.address.setPlaceholderText("Straße Nr.\nPLZ Ort")
        self.address.setFixedHeight(70)
        self.number = QLineEdit(next_number(s))
        self.when = QDateEdit(QDate.currentDate())
        self.when.setCalendarPopup(True)
        self.when.setDisplayFormat("dd.MM.yyyy")
        self.service = QLineEdit()
        self.service.setPlaceholderText("leer = wie Rechnungsdatum, z.B. „November 2026“")
        self.days = QSpinBox()
        self.days.setRange(0, 120)
        self.days.setValue(int(s.payment_days or 14))
        self.days.setSuffix(" Tage")
        form.addRow("Kunde", self.customer)
        form.addRow("Anschrift", self.address)
        form.addRow("Rechnungsnr.", self.number)
        form.addRow("Datum", self.when)
        form.addRow("Leistung", self.service)
        form.addRow("Zahlungsziel", self.days)
        self.rate = QComboBox()
        if s.vat_mode == "small":
            self.rate.addItem("keine USt (§ 19 Kleinunternehmer)", 0.0)
            self.rate.setEnabled(False)
        else:
            for r in (19.0, 7.0, 0.0):
                self.rate.addItem(f"{r:g} % USt", r)
        self.rate.currentIndexChanged.connect(self._update_total)
        form.addRow("Umsatzsteuer", self.rate)
        lay.addLayout(form)

        lab = QLabel("Positionen")
        lab.setObjectName("sectionTitle")
        lay.addWidget(lab)
        self.items = QTableWidget(0, 3)
        self.items.setHorizontalHeaderLabels(["Beschreibung", "Menge", "Einzelpreis €"])
        self.items.verticalHeader().setVisible(False)
        hh = self.items.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.items.setMinimumHeight(170)
        self.items.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        lay.addWidget(self.items)
        add = QPushButton("+ Position")
        add.clicked.connect(lambda: self._add_row())
        rem = QPushButton("Position entfernen")
        rem.setObjectName("ghost")
        rem.clicked.connect(self._remove_row)
        self.total = QLabel("")
        self.total.setObjectName("sectionTitle")
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        row.addWidget(self.total)
        lay.addLayout(row)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText("Zusätzlicher Hinweis auf der Rechnung (optional)")
        self.note.setFixedHeight(58)
        lay.addWidget(self.note)
        # Logo & AGB (die Grundeinstellung steht in Einstellungen → „Rechnungen schreiben“)
        self.logo_lbl = QLabel()
        self.logo_btn = QPushButton("Logo wählen …")
        self.logo_btn.clicked.connect(self._pick_logo)
        self.terms = QCheckBox("AGB beifügen")
        has_terms = bool(terms_note(s))
        self.terms.setChecked(has_terms)
        self.terms.setEnabled(has_terms)
        self.terms.setToolTip(terms_note(s) if has_terms else
                              "Noch keine AGB eingestellt – Einstellungen → „Rechnungen schreiben“.")
        lay.addWidget(flow(self.logo_lbl, self.logo_btn, self.terms, hspacing=10))
        self._logo_label()
        self._add_row()

        foot = QHBoxLayout()
        foot.setContentsMargins(24, 10, 24, 14)
        foot.addWidget(wrap_label("Wird als PDF erstellt und als offene Kundenrechnung abgelegt.", "faint"), 1)
        pv = QPushButton("Vorschau")
        pv.clicked.connect(self._preview)
        c = QPushButton("Abbrechen")
        c.clicked.connect(self.reject)
        ok = QPushButton("Rechnung erstellen")
        ok.setObjectName("primary")
        ok.clicked.connect(self._create)
        for b in (pv, c, ok):
            foot.addWidget(b)
        outer.addLayout(foot)
        self.created_id: int | None = None

    # ---------------------------------------------------------- Positionen
    def _logo_label(self):
        from PySide6.QtGui import QPixmap
        img = load_logo(self.s.inv_logo)
        if img is None:
            self.logo_lbl.setText("Kein Logo")
            self.logo_lbl.setObjectName("faint")
            self.logo_btn.setText("Logo wählen …")
            return
        h = int(34 * theme.k())
        ratio = self.devicePixelRatioF() or 1.0
        pm = QPixmap.fromImage(img.scaled(int(h * 4 * ratio), int(h * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(ratio)
        self.logo_lbl.setPixmap(pm)
        self.logo_lbl.setStyleSheet("background: white; border-radius: 6px; padding: 4px;")
        self.logo_btn.setText("Logo ändern …")

    def _pick_logo(self):
        from . import brand
        f, _ = QFileDialog.getOpenFileName(self, "Logo für Rechnungen", str(Path.home() / "Pictures"), brand.LOGO_EXT)
        if not f:
            return
        if load_logo(f) is None:
            QMessageBox.warning(self, "Rechnung", "Dieses Bild kann REO nicht lesen. Bitte PNG, JPG oder SVG wählen.")
            return
        try:
            self.s.inv_logo = copy_logo(f)
        except OSError as e:
            QMessageBox.warning(self, "Rechnung", f"Logo konnte nicht übernommen werden:\n{e}")
            return
        cleanup_invoice_logos(self.s.inv_logo)
        self.s.save()
        self._logo_label()

    def _add_row(self, text: str = "", qty: float = 1, price: float = 0.0):
        r = self.items.rowCount()
        self.items.insertRow(r)
        desc = QLineEdit(text)
        desc.setPlaceholderText("Was hast du geliefert oder geleistet?")
        desc.setFrame(False)
        desc.textChanged.connect(self._update_total)
        self.items.setCellWidget(r, 0, desc)
        q = QDoubleSpinBox()
        q.setRange(0, 100000)
        q.setDecimals(2)
        q.setValue(qty)
        p = QDoubleSpinBox()
        p.setRange(-1_000_000, 10_000_000)
        p.setDecimals(2)
        p.setValue(price)
        for w in (q, p):
            w.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            w.valueChanged.connect(self._update_total)
        self.items.setCellWidget(r, 1, q)
        self.items.setCellWidget(r, 2, p)
        self.items.setRowHeight(r, int(38 * theme.k()))
        self._update_total()

    def _remove_row(self):
        focused = [r for r in range(self.items.rowCount()) for c in range(3)
                   if (w := self.items.cellWidget(r, c)) is not None and w.hasFocus()]
        rows = (sorted(set(focused), reverse=True)
                or sorted({i.row() for i in self.items.selectedIndexes()}, reverse=True)
                or [self.items.rowCount() - 1])
        for r in rows:
            if r >= 0:
                self.items.removeRow(r)
        self._update_total()

    def _rows(self) -> list[tuple[str, float, float]]:
        out = []
        for r in range(self.items.rowCount()):
            text = self.items.cellWidget(r, 0).text().strip()
            q, p = self.items.cellWidget(r, 1).value(), self.items.cellWidget(r, 2).value()
            if text or p:
                out.append((text or "Leistung", q, p))
        return out

    def _update_total(self, *_):
        net = round(sum(q * p for _, q, p in self._rows()), 2)
        rate = float(self.rate.currentData() or 0)
        self.total.setText(f"Gesamt {fmt_money(round(net * (1 + rate / 100), 2))}")

    def _fill_address(self, name: str):
        addr = self.s.customers.get(name)
        if addr and not self.address.toPlainText().strip():
            self.address.setPlainText(addr)

    # ---------------------------------------------------------- Erstellen
    def _data(self) -> dict | None:
        cust = self.customer.currentText().strip()
        items = self._rows()
        if not cust or not items:
            QMessageBox.information(self, "Rechnung", "Bitte Kunde und mindestens eine Position angeben.")
            return None
        d = self.when.date().toPython()
        return {"customer": cust, "address": self.address.toPlainText().strip(), "number": self.number.text().strip(),
                "date": d, "service": self.service.text().strip(), "items": items,
                "vat_rate": float(self.rate.currentData() or 0), "due": d + timedelta(days=self.days.value()),
                "note": self.note.toPlainText().strip(), "terms": self.terms.isChecked()}

    def _preview(self):
        data = self._data()
        if not data:
            return
        dest = Path(tempfile.gettempdir()) / f"REO-Vorschau-{data['number'] or 'Rechnung'}.pdf"
        write_pdf(invoice_html(self.s, data), dest, load_logo(self.s.inv_logo))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dest)))

    def _create(self):
        data = self._data()
        if not data:
            return
        if any(d.invoice_no == data["number"] for d in self.lib.db.query(view="out")):
            if QMessageBox.question(self, "Rechnung", f"Die Nummer {data['number']} gibt es schon. Trotzdem "
                                    "erstellen?") != QMessageBox.StandardButton.Yes:
                return
        tmpdir = Path(tempfile.mkdtemp(prefix="reo-"))
        src = tmpdir / f"{data['number'] or 'Rechnung'}.pdf"
        write_pdf(invoice_html(self.s, data), src, load_logo(self.s.inv_logo))
        s = self.s
        doc = Doc(doctype="Rechnung", company=data["customer"], doc_date=data["date"].isoformat(),
                  amount=data["_gross"], net=data["_net"], vat=data["_vat"], vat_rate=data["_rate"],
                  invoice_no=data["number"], direction="out", due_date=data["due"].isoformat(),
                  tax_relevant=1, tax_year=data["date"].year, tax_category="E-Einnahmen",
                  text=plain_text(s, data), notes="Mit REO geschrieben")
        old_mode = s.import_mode
        try:
            s.import_mode = "move"
            self.lib.file_item(str(src), doc, folder_from_pattern(s.out_folder_pattern, doc), origin="writer")
        except OSError as e:
            QMessageBox.warning(self, "Rechnung", f"Konnte nicht ablegen:\n{e}")
            return
        finally:
            s.import_mode = old_mode
            try:
                tmpdir.rmdir()
            except OSError:
                pass
        self.created_id = doc.id
        if data["address"]:
            s.customers[data["customer"]] = data["address"]
        if data["number"] == next_number(s, data["date"]):
            s.inv_next_no = int(s.inv_next_no or 1) + 1
        s.save()
        self.accept()


# ---------------------------------------------------------------- Zahlungserinnerung
def reminder_text(s, d: Doc, level: int = 1) -> tuple[str, str]:
    """(Betreff, Text) für eine freundliche Zahlungserinnerung bzw. Mahnung."""
    nr = d.invoice_no or "ohne Nummer"
    subj = ("Zahlungserinnerung" if level == 1 else f"{level - 1}. Mahnung") + f" – Rechnung {nr}"
    sender = (s.inv_sender or "").splitlines()[0] if s.inv_sender else ""
    new_due = _de(date.today() + timedelta(days=7 if level == 1 else 10))
    opener = ("sicher ist es im Alltag untergegangen: " if level == 1
              else "leider konnten wir trotz unserer Erinnerung noch keinen Zahlungseingang feststellen: ")
    body = (f"Guten Tag,\n\n{opener}Unsere Rechnung {nr} vom {_de(d.doc_date)} über "
            f"{fmt_money(d.amount, d.currency)} war am {_de(d.due_date)} fällig.\n\n"
            f"Bitte überweisen Sie den Betrag bis zum {new_due}"
            + (f" auf folgendes Konto:\n{s.inv_bank}" if s.inv_bank else "") + ".\n\n"
            "Sollte sich Ihre Zahlung mit diesem Schreiben überschnitten haben, betrachten Sie es bitte als "
            "gegenstandslos.\n\nMit freundlichen Grüßen\n" + (sender or ""))
    return subj, body


class DunningDialog(QDialog):
    def __init__(self, lib, d: Doc, parent=None):
        super().__init__(parent)
        self.lib, self.d = lib, d
        s = lib.settings
        n = d.notes or ""
        self.level = 1 + n.count("Zahlungserinnerung gesendet") + n.count("Mahnung gesendet")
        self.setWindowTitle("Zahlungserinnerung")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        t = QLabel("Zahlungserinnerung" if self.level == 1 else "Mahnung")
        t.setObjectName("sectionTitle")
        lay.addWidget(t)
        lay.addWidget(wrap_label(f"{d.company} · Rechnung {d.invoice_no or '–'} · {fmt_money(d.amount, d.currency)}"
                                 f" · fällig seit {_de(d.due_date)}", "hint"))
        subj, body = reminder_text(s, d, self.level)
        self.subject = QLineEdit(subj)
        self.text = QPlainTextEdit(body)
        lay.addWidget(self.subject)
        lay.addWidget(self.text, 1)
        self.email = QLineEdit()
        self.email.setPlaceholderText("E-Mail des Kunden (für den E-Mail-Entwurf)")
        lay.addWidget(self.email)
        b_pdf = QPushButton("Als PDF speichern …")
        b_pdf.clicked.connect(self._pdf)
        b_mail = QPushButton("E-Mail-Entwurf öffnen")
        b_mail.clicked.connect(self._mail)
        done = QPushButton("Fertig")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        lay.addWidget(flow(b_pdf, b_mail, done, hspacing=8))
        lay.addWidget(wrap_label("Nichts wird automatisch verschickt: Der E-Mail-Entwurf öffnet sich in deinem "
                                 "Mailprogramm. REO vermerkt die Erinnerung an der Rechnung und fragt in 7 Tagen "
                                 "wieder nach.", "faint"))
        self.sent = False

    def _mark(self):
        if self.sent:
            return
        self.sent = True
        d = self.lib.db.get(self.d.id)
        if d is None:
            return
        kind = "Zahlungserinnerung" if self.level == 1 else f"{self.level - 1}. Mahnung"
        d.notes = (d.notes + "\n" if d.notes else "") + f"{kind} gesendet {_de(date.today())}"
        d.remind_at = f"{(date.today() + timedelta(days=7)).isoformat()}T09:00"
        d.remind_note = self.lib.PAY_NOTE + f"Rechnung {d.invoice_no} an {d.company} – Erinnerung verschickt"
        self.lib.db.save(d)
        self.lib.docs_changed.emit()

    def _pdf(self):
        folder = self.lib.path_of(self.d).parent
        name = f"{self.subject.text().split(' – ')[0]}-{self.d.invoice_no or self.d.company}.pdf".replace("/", "-")
        dest, _ = QFileDialog.getSaveFileName(self, "Zahlungserinnerung speichern", str(folder / name), "PDF (*.pdf)")
        if not dest:
            return
        s = self.lib.settings
        sender = "<br>".join(_esc(x) for x in (s.inv_sender or "").splitlines() if x.strip())
        body = (f"<table width='100%'><tr><td width='58%'><br><br><b>{_esc(self.d.company)}</b><br>"
                f"{_esc(s.customers.get(self.d.company, ''))}</td><td class='r'><!--LOGO-->{sender}</td></tr></table><br><br>"
                f"<p class='r'>{_de(date.today())}</p><h1 style='font-size:15pt'>{_esc(self.subject.text())}</h1>"
                f"<p>{_esc(self.text.toPlainText())}</p>")
        write_pdf(body, Path(dest), load_logo(s.inv_logo))
        self._mark()
        QDesktopServices.openUrl(QUrl.fromLocalFile(dest))

    def _mail(self):
        from urllib.parse import quote
        url = (f"mailto:{quote(self.email.text().strip())}?subject={quote(self.subject.text())}"
               f"&body={quote(self.text.toPlainText())}")
        QDesktopServices.openUrl(QUrl(url))
        self._mark()
