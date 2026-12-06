"""Detail-/Ablage-Panel: Vorschau + Felder (Art, Firma, Datum, Beträge, Steuer, Tags, Notizen)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)

from .. import APP_NAME, tax
from ..db import Doc
from ..extract import render_preview
from ..suggest import ALL_TYPES, INVOICE_TYPES, apply_pattern, fmt_money, parse_money

DEFAULT_TYPES = ALL_TYPES
CURRENCIES = ["EUR", "USD", "GBP", "CHF"]
WARRANTY_NOTE = "Garantie? "



def _nice_title(d, fallback: str = "") -> str:
    """Überschrift fürs Formular: „Firma · Art“ statt Dateiname (Notizen behalten ihren Titel)."""
    if d.doctype == "Notiz" and d.title:
        return d.title
    parts = [x for x in ((d.company or "").strip(), (d.doctype or "").strip()) if x]
    return " · ".join(parts) or fallback

class ConfirmDialog(QDialog):
    """Zusammenfassung vor dem Ablegen: 'Hast du alles kontrolliert?'"""

    def __init__(self, parent, d: Doc, target: str, warnings: list[str]):
        super().__init__(parent)
        self.setWindowTitle("Kontrolle vor dem Ablegen")
        self.setMinimumWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        t = QLabel("Alles kontrolliert?")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(6)

        def row(k, v):
            if v in (None, ""):
                v = "–"
            kl, vl = QLabel(k), QLabel(str(v))
            kl.setObjectName("confirmKey")
            vl.setObjectName("confirmVal")
            vl.setWordWrap(True)
            form.addRow(kl, vl)
        dt = d.doc_date
        row("Art", d.doctype)
        row("Firma", d.company)
        row("Datum", f"{dt[8:10]}.{dt[5:7]}.{dt[:4]}" if len(dt) == 10 else dt)
        if d.doctype in INVOICE_TYPES or d.amount is not None:
            row("Rechnungsnr.", d.invoice_no or d.order_no)
            cur = d.currency or "EUR"
            row("Brutto", fmt_money(d.amount, cur))
            rate = f" ({int(d.vat_rate)} %)" if d.vat_rate is not None else ""
            row("Netto + MwSt", f"{fmt_money(d.net, cur)} + {fmt_money(d.vat, cur)}{rate}"
                if d.net is not None else "–")
            if cur != "EUR":
                row("In Euro", f"{fmt_money(d.amount_eur)}  ({d.fx_source})" if d.amount_eur is not None
                    else "fehlt")
        if d.tax_relevant and getattr(getattr(parent, "settings", None), "tax_enabled", True):
            row("Steuer", f"{d.tax_year} · {tax.label(d.tax_category) if d.tax_category else 'ohne Kategorie'}")
        row("Speicherort", target.replace("→", "").strip())
        lay.addLayout(form)
        if warnings:
            w = QLabel("Bitte besonders prüfen:\n" + "\n".join(f"•  {x}" for x in warnings))
            w.setObjectName("warnBox")
            w.setWordWrap(True)
            lay.addWidget(w)
        self.dont_ask = QCheckBox("Nicht mehr fragen (in den Einstellungen wieder einschaltbar)")
        lay.addWidget(self.dont_ask)
        btns = QHBoxLayout()
        btns.addStretch(1)
        back = QPushButton("Nochmal prüfen")
        back.clicked.connect(self.reject)
        ok = QPushButton("Ja, geprüft – ablegen")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(back)
        btns.addWidget(ok)
        lay.addLayout(btns)


class MoneyEdit(QLineEdit):
    def __init__(self, placeholder="0,00"):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)

    def value(self) -> float | None:
        t = self.text().replace("€", "").strip()
        return parse_money(t) if t else None

    def setValue(self, v: float | None):
        self.setText(fmt_money(v).replace(" €", "") if v is not None else "")


class PreviewLabel(QLabel):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("preview")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Doppelklick: Dokument groß anzeigen")
        self._img: QImage | None = None

    def _set_image(self, img: QImage | None, placeholder: str = "Keine Vorschau"):
        self._img = img
        if img is None:
            self.setPixmap(QPixmap())
            self.setText(placeholder)
        else:
            self.setText("")
            self._rescale()

    def set_text_page(self, text: str):
        """Notizen und Textdateien als ruhige Textseite zeigen."""
        self._img = None
        self.setPixmap(QPixmap())
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setWordWrap(True)
        self.setMargin(24)
        self.setText(text or "(leer)")

    def set_image(self, img, placeholder: str = "Keine Vorschau"):  # überschreibt: Ausrichtung zurücksetzen
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMargin(0)
        self.setWordWrap(False)
        self._set_image(img, placeholder)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def _rescale(self):
        if self._img is None:
            return
        dpr = self.devicePixelRatioF()
        w, h = int((self.width() - 16) * dpr), int((self.height() - 16) * dpr)
        if w <= 0 or h <= 0:
            return
        pm = QPixmap.fromImage(self._img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        self.setPixmap(pm)

    def mouseDoubleClickEvent(self, e):
        self.clicked.emit()


def open_file(path: Path):
    try:
        os.startfile(str(path))  # noqa: S606 – Windows: mit Standardprogramm öffnen
    except OSError as e:
        QMessageBox.warning(None, APP_NAME, f"Konnte die Datei nicht öffnen:\n{e}")


def show_in_explorer(path: Path):
    subprocess.Popen(["explorer", "/select,", str(path)])


class DetailPanel(QWidget):
    fx_done = Signal(object)   # Ergebnis der Kursabfrage (aus Hintergrund-Thread)
    filed = Signal(str)        # relpath
    dismissed = Signal(str)    # src
    saved = Signal(int)
    deleted = Signal()

    def __init__(self, lib, mode: str = "edit", horizontal: bool = False, external_preview: bool = False):
        super().__init__()
        self.lib = lib
        self.settings = lib.settings
        self.mode = mode
        self.doc: Doc | None = None
        self.src: str | None = None
        self.origin = "drop"
        self._page = 0
        self._pages = 0
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal if horizontal else Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(1)
        root.addWidget(split)

        # ---- Vorschau
        pv = QWidget()
        pvl = QVBoxLayout(pv)
        pvl.setContentsMargins(16, 16, 16 if horizontal else 16, 8)
        self.preview = PreviewLabel()
        self.preview.clicked.connect(self.open_current)
        pvl.addWidget(self.preview, 1)
        nav = QHBoxLayout()
        self.btn_prev = QPushButton("‹")
        self.btn_next = QPushButton("›")
        for b in (self.btn_prev, self.btn_next):
            b.setObjectName("ghost")
            b.setFixedWidth(34)
        self.page_lbl = QLabel("")
        self.page_lbl.setObjectName("faint")
        self.btn_prev.clicked.connect(lambda: self._goto(self._page - 1))
        self.btn_next.clicked.connect(lambda: self._goto(self._page + 1))
        self.src_lbl = QLabel("")
        self.src_lbl.setObjectName("faint")
        self.src_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        nav.addWidget(self.src_lbl, 1)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.page_lbl)
        nav.addWidget(self.btn_next)
        pvl.addLayout(nav)
        self.preview_host = pv
        if not external_preview:  # sonst setzt das Hauptfenster die Vorschau selbst ein
            split.addWidget(pv)

        # ---- Formular
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form_host = QWidget()
        scroll.setWidget(form_host)
        fl = QVBoxLayout(form_host)
        fl.setContentsMargins(20, 18, 20, 18)
        fl.setSpacing(10)

        self.heading = QLabel("Ablegen" if mode == "file" else "")
        self.heading.setObjectName("sectionTitle")
        self.heading.setWordWrap(True)
        fl.addWidget(self.heading)
        self.subheading = QLabel("")
        self.subheading.setObjectName("hint")
        self.subheading.setWordWrap(True)
        fl.addWidget(self.subheading)
        self.warn_lbl = QLabel("")
        self.warn_lbl.setObjectName("warnBox")
        self.warn_lbl.setWordWrap(True)
        self.warn_lbl.hide()
        fl.addWidget(self.warn_lbl)
        self.info: dict = {}

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.doctype = QComboBox()
        self.doctype.setEditable(True)
        self.company = QComboBox()
        self.company.setEditable(True)
        self.company.lineEdit().setPlaceholderText("z.B. Telekom, Amazon …")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        self.folder = QComboBox()
        self.folder.setEditable(True)
        self.folder.lineEdit().setPlaceholderText("Hauptordner")
        self.direction = QComboBox()
        self.direction.addItem("Ausgabe (an mich)", "in")
        self.direction.addItem("Einnahme (an Kunden)", "out")
        self.direction.setToolTip("Eigene Rechnungen an Kunden erscheinen unter „Kundenrechnungen“\n"
                                  "mit offen / bezahlt und zählen als Einnahme.")
        self.company_lbl = self._lbl("Firma / Marke")
        form.addRow(self._lbl("Art"), self.doctype)
        form.addRow(self._lbl("Richtung"), self.direction)
        form.addRow(self.company_lbl, self.company)
        form.addRow(self._lbl("Datum"), self.date)
        form.addRow(self._lbl("Ordner"), self.folder)
        fl.addLayout(form)

        self.target = QLabel("")
        self.target.setObjectName("fileTarget")
        self.target.setWordWrap(True)
        self.target.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fl.addWidget(self.target)
        # Namens-Art beim Ablegen (wie Oda: Original · +Datum · Smart)
        self.name_mode = QComboBox()
        for key, txt in (("smart", "Name: Vorschlag (Firma-Art-Datum)"), ("date", "Name: Datum + Originalname"),
                         ("original", "Name: Originalname behalten")):
            self.name_mode.addItem(txt, key)
        self.name_mode.setCurrentIndex(max(0, self.name_mode.findData(self.settings.name_mode)))
        self.name_mode.currentIndexChanged.connect(self._name_mode_changed)
        self.name_mode.setVisible(mode == "file")
        fl.addWidget(self.name_mode)

        # Beträge
        self.money_box = QWidget()
        mf = QFormLayout(self.money_box)
        mf.setContentsMargins(0, 6, 0, 0)
        mf.setHorizontalSpacing(14)
        mf.setVerticalSpacing(8)
        self.amount = MoneyEdit()
        self.currency = QComboBox()
        self.currency.addItems(CURRENCIES)
        self.currency.setFixedWidth(80)
        amount_row = QHBoxLayout()
        amount_row.addWidget(self.amount, 1)
        amount_row.addWidget(self.currency)
        self.net = MoneyEdit()
        self.vat = MoneyEdit()
        self.rate = QComboBox()
        self.rate.addItems(["–", "19 %", "7 %", "0 %"])
        self.rate.setFixedWidth(80)
        vat_row = QHBoxLayout()
        vat_row.addWidget(self.vat, 1)
        vat_row.addWidget(self.rate)
        # Euro-Betrag bei Fremdwährung
        self.amount_eur = MoneyEdit()
        self.amount_eur.setToolTip("Am genauesten: der Betrag, der laut Kontoauszug / Kreditkarte abgebucht wurde")
        self.fx_btn = QPushButton("Kurs vorschlagen")
        self.fx_btn.setToolTip("Rechnet mit dem EZB-Referenzkurs vom Rechnungsdatum um.\n"
                               "Dafür verbindet sich REO mit dem Internet (www.ecb.europa.eu) und lädt die\n"
                               "öffentliche Kurstabelle – höchstens einmal am Tag. Es werden keine Daten von dir gesendet.")
        self.fx_btn.clicked.connect(self._fx_suggest)
        eur_row = QHBoxLayout()
        eur_row.addWidget(self.amount_eur, 1)
        eur_row.addWidget(self.fx_btn)
        self.eur_host = QWidget()
        self.eur_host.setLayout(eur_row)
        eur_row.setContentsMargins(0, 0, 0, 0)
        self.eur_lbl = self._lbl("Betrag in EUR")
        self.fx_lbl = QLabel("")
        self.fx_lbl.setObjectName("hint")
        self.fx_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.fx_lbl.setToolTip("Für die Steuer zählt am genauesten der Betrag laut Kontoauszug / Kreditkarte.")
        self._fx_source = ""
        self._fx_rate: float | None = None
        self.amount_eur.textEdited.connect(self._eur_typed)
        self.currency.currentTextChanged.connect(self._fx_vis)
        self.fx_done.connect(self._fx_result)
        self.invoice_no = QLineEdit()
        self.order_no = QLineEdit()
        self.order_no.setPlaceholderText("Amazon-Bestellnr.")
        mf.addRow(self._lbl("Betrag (brutto)"), amount_row)
        mf.addRow(self._lbl("Netto"), self.net)
        mf.addRow(self._lbl("MwSt"), vat_row)
        mf.addRow(self.eur_lbl, self.eur_host)
        mf.addRow("", self.fx_lbl)
        mf.addRow(self._lbl("Rechnungsnr."), self.invoice_no)
        mf.addRow(self._lbl("Bestellnr."), self.order_no)
        # Kundenrechnung: Fälligkeit und Zahlungseingang
        self.due = QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("dd.MM.yyyy")
        self.paid_chk = QCheckBox("Bezahlt am")
        self.paid = QDateEdit()
        self.paid.setCalendarPopup(True)
        self.paid.setDisplayFormat("dd.MM.yyyy")
        paid_row = QHBoxLayout()
        paid_row.setContentsMargins(0, 0, 0, 0)
        paid_row.addWidget(self.paid_chk)
        paid_row.addWidget(self.paid, 1)
        self.paid_host = QWidget()
        self.paid_host.setLayout(paid_row)
        self.due_lbl = self._lbl("Fällig am")
        self.paid_lbl = self._lbl("Zahlung")
        mf.addRow(self.due_lbl, self.due)
        mf.addRow(self.paid_lbl, self.paid_host)
        self.paid_chk.toggled.connect(lambda on: self.paid.setEnabled(on))
        # Garantie (Zusatzfunktion)
        self.war_chk = QCheckBox("Garantie bis")
        self.war = QDateEdit()
        self.war.setCalendarPopup(True)
        self.war.setDisplayFormat("dd.MM.yyyy")
        war_row = QHBoxLayout()
        war_row.setContentsMargins(0, 0, 0, 0)
        war_row.addWidget(self.war_chk)
        war_row.addWidget(self.war, 1)
        self.war_host = QWidget()
        self.war_host.setLayout(war_row)
        self.war_lbl = self._lbl("Garantie")
        mf.addRow(self.war_lbl, self.war_host)
        self.war_chk.toggled.connect(self._war_toggled)
        self.direction.currentIndexChanged.connect(self._direction_vis)
        calc = QPushButton("Netto/MwSt aus Brutto berechnen")
        calc.setObjectName("linkBtn")
        calc.setCursor(Qt.CursorShape.PointingHandCursor)
        calc.clicked.connect(self._calc_vat)
        calc_row = QHBoxLayout()
        calc_row.setContentsMargins(0, 0, 0, 0)
        calc_row.addStretch(1)
        calc_row.addWidget(calc)
        mf.addRow("", calc_row)
        fl.addWidget(self.money_box)

        # Steuer
        sep = QFrame()
        sep.setObjectName("sep")
        fl.addWidget(sep)
        tax_title = QLabel("Steuer")
        tax_title.setObjectName("sectionTitle")
        fl.addWidget(tax_title)
        self.tax_rel = QCheckBox("Für die Steuer relevant")
        fl.addWidget(self.tax_rel)
        self._tax_widgets = [sep, tax_title, self.tax_rel]
        self.tax_box = QWidget()
        tf = QFormLayout(self.tax_box)
        tf.setContentsMargins(0, 0, 0, 0)
        tf.setHorizontalSpacing(14)
        tf.setVerticalSpacing(8)
        self.tax_year = QSpinBox()
        self.tax_year.setRange(2000, 2100)
        self.tax_cat = QComboBox()
        self.tax_cat.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.tax_cat.setMinimumContentsLength(12)
        self.tax_cat.view().setMinimumWidth(440)
        self.work_cost = MoneyEdit()
        self.work_cost_lbl = self._lbl("Arbeitskosten €")
        self.work_cost.setToolTip("Bei Handwerker- und haushaltsnahen Leistungen zählt nur der Lohn-/Arbeitsanteil "
                                  "(ohne Material), bezahlt per Überweisung.")
        tf.addRow(self._lbl("Steuerjahr"), self.tax_year)
        tf.addRow(self._lbl("Kategorie"), self.tax_cat)
        tf.addRow(self.work_cost_lbl, self.work_cost)
        fl.addWidget(self.tax_box)

        sep2 = QFrame()
        sep2.setObjectName("sep")
        fl.addWidget(sep2)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("Tags, mit Komma getrennt")
        fl.addWidget(self._lbl("Tags"))
        fl.addWidget(self.tags)
        fl.addWidget(self._lbl("Notizen"))
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Markdown erlaubt …")
        self.notes.setFixedHeight(90)
        fl.addWidget(self.notes)
        fl.addStretch(1)

        # Buttons
        btns = QHBoxLayout()
        btns.setSpacing(8)
        if mode == "file":
            self.btn_main = QPushButton("Ablegen")
            self.btn_main.setObjectName("primary")
            self.btn_main.setShortcut("Ctrl+Return")
            self.btn_main.setToolTip("Strg+Enter")
            self.btn_main.clicked.connect(self._file)
            self.btn_skip = QPushButton("Aus Eingang entfernen")
            self.btn_skip.clicked.connect(self._dismiss)
            # nur bei schmalem Fenster sichtbar (dann ist die Vorschau ausgeblendet)
            self.btn_view = QPushButton("Ansehen")
            self.btn_view.clicked.connect(self.open_current)
            self.btn_view.hide()
            btns.addWidget(self.btn_main, 1)
            btns.addWidget(self.btn_view)
            btns.addWidget(self.btn_skip)
        else:
            self.btn_main = QPushButton("Speichern")
            self.btn_main.setObjectName("primary")
            self.btn_main.setShortcut("Ctrl+S")
            self.btn_main.clicked.connect(self._save)
            btn_open = QPushButton("Öffnen")
            btn_open.clicked.connect(self.open_current)
            more = QToolButton()
            more.setText("⋯")
            more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            m = QMenu(more)
            m.addAction("Mit externem Programm öffnen", self.open_external)
            m.addAction("Im Explorer zeigen", lambda: self.doc and show_in_explorer(self.lib.path_of(self.doc)))
            m.addAction("Erkannten Text anzeigen", self._show_text)
            m.addAction("Text neu erkennen (OCR)", lambda: self.doc and self.lib.reread(self.doc))
            m.addSeparator()
            m.addAction("In den Papierkorb …", self._delete)
            more.setMenu(m)
            btns.addWidget(self.btn_main, 1)
            btns.addWidget(btn_open)
            btns.addWidget(more)
        fl.addLayout(btns)
        self.rename_chk = QCheckBox("Datei passend umbenennen")
        self.rename_chk.setChecked(True)
        if mode == "edit":
            fl.addWidget(self.rename_chk)

        # Lange Texte (Pfade, Dateinamen) dürfen das Formular nicht verbreitern
        for lab in (self.heading, self.subheading, self.warn_lbl, self.target, self.src_lbl):
            lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lab.setMinimumWidth(0)
        # Auswahllisten nicht so breit wie ihr längster Eintrag – das Formular passt so auch in schmale Fenster;
        # bei sehr wenig Platz rutschen die Beschriftungen über die Felder
        for cb in form_host.findChildren(QComboBox):
            if cb is not self.tax_cat:
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                cb.setMinimumContentsLength(4)
        for fo in form_host.findChildren(QFormLayout):
            fo.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        # Ohne Auswahl kein leeres Formular (mit „01.01.2000“), sondern ein Hinweis
        from PySide6.QtWidgets import QStackedWidget
        self._form_stack = QStackedWidget()
        empty = QLabel("Links ein Dokument auswählen –\nhier erscheinen dann Firma, Datum, Betrag und Steuer.")
        empty.setObjectName("faint")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setWordWrap(True)
        self._form_stack.addWidget(empty)
        self._form_stack.addWidget(scroll)
        split.addWidget(self._form_stack)
        self._pv, self._form_scroll, self._horizontal = pv, scroll, horizontal
        if horizontal:
            scroll.setMinimumWidth(400)
            pv.setMinimumWidth(280)
            split.setSizes([560, 440])
            split.setStretchFactor(0, 3)
            split.setStretchFactor(1, 2)
        else:
            split.setSizes([300, 600])

        for w in (self.company.lineEdit(), self.doctype.lineEdit(), self.folder.lineEdit()):
            w.textChanged.connect(self._update_target)
        self.date.dateChanged.connect(self._date_changed)
        self.company.lineEdit().editingFinished.connect(self._company_done)
        self.tax_rel.toggled.connect(self._tax_vis)
        self.tax_cat.currentIndexChanged.connect(self._tax_vis)
        self.doctype.lineEdit().textChanged.connect(self._money_vis)
        for w in (self.company.lineEdit(), self.doctype.lineEdit(), self.amount, self.invoice_no):
            w.textChanged.connect(self._mark_missing)
        self.amount.editingFinished.connect(self._amount_edited)
        self.refresh_choices()
        self.clear()

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _lbl(t):
        lab = QLabel(t)
        lab.setObjectName("muted")
        return lab

    def refresh_choices(self):
        db = self.lib.db
        cur_c, cur_t, cur_f = self.company.currentText(), self.doctype.currentText(), self.folder.currentText()
        self._loading = True
        self.company.clear()
        self.company.addItems(db.distinct("company"))
        types = db.distinct("doctype")
        self.doctype.clear()
        self.doctype.addItems(types + [t for t in DEFAULT_TYPES if t not in types])
        self.folder.clear()
        self.folder.addItems([""] + [f for f, _ in self.lib.folders()])
        for cb in (self.company, self.doctype, self.folder):
            comp = cb.completer()
            if comp:
                comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                comp.setFilterMode(Qt.MatchFlag.MatchContains)
                comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        tag_comp = QCompleter([t for t, _ in db.all_tags()])
        tag_comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.tags.setCompleter(tag_comp)
        self.company.setEditText(cur_c)
        self.doctype.setEditText(cur_t)
        self.folder.setEditText(cur_f)
        cur_cat = self.tax_cat.currentData()
        self.tax_cat.clear()
        self.tax_cat.addItem("– Kategorie wählen –", "")
        last_group = None
        for key in tax.categories_for(self.settings.tax_mode):
            name, group, form, _ = tax.CATEGORIES[key]
            if group != last_group:
                self.tax_cat.insertSeparator(self.tax_cat.count())
                last_group = group
            from .theme import category_color, dot_icon
            self.tax_cat.addItem(dot_icon(category_color(key)), f"{group} · {name}", key)
            self.tax_cat.setItemData(self.tax_cat.count() - 1, form, Qt.ItemDataRole.ToolTipRole)
        self._set_cat(cur_cat or "")
        self._loading = False

    def _set_cat(self, key: str):
        i = self.tax_cat.findData(key)
        if i < 0 and key:
            self.tax_cat.addItem(tax.label(key), key)
            i = self.tax_cat.count() - 1
        self.tax_cat.setCurrentIndex(max(0, i))

    def set_compact(self, on: bool):
        """Wenig Platz: Vorschau neben dem Formular ausblenden (ein Klick auf „Öffnen“ zeigt das Dokument)."""
        if self._horizontal:
            self._pv.setVisible(not on)
            self._form_scroll.setMinimumWidth(300 if on else 400)
        if hasattr(self, "btn_view"):
            self.btn_view.setVisible(on)

    def apply_tax_enabled(self):
        """Steuer-Abschnitt nur zeigen, wenn die Steuer-Funktionen eingeschaltet sind."""
        on = self.settings.tax_enabled
        for w in self._tax_widgets:
            w.setVisible(on)
        self._tax_vis()

    def _tax_vis(self):
        if not self.settings.tax_enabled:
            self.tax_box.setVisible(False)
            return
        on = self.tax_rel.isChecked()
        self.tax_box.setVisible(on)
        is35a = (self.tax_cat.currentData() or "").startswith("35a")
        self.work_cost.setVisible(on and is35a)
        self.work_cost_lbl.setVisible(on and is35a)

    def _direction_vis(self, *_):
        out = self.direction.currentData() == "out"
        self.company_lbl.setText("Kunde" if out else "Firma / Marke")
        self.company.lineEdit().setPlaceholderText("Name des Kunden" if out else "z.B. Telekom, Amazon …")
        for w in (self.due_lbl, self.due, self.paid_lbl, self.paid_host):
            w.setVisible(out)
        war = bool(getattr(self.settings, "feat_warranty", False)) and not out
        self.war_lbl.setVisible(war)
        self.war_host.setVisible(war)
        if out and not self._loading:
            self.money_box.setVisible(True)
            if self.doctype.currentText().strip() in ("", "Dokument"):
                self.doctype.setEditText("Rechnung")
        if not self._loading and self.mode == "file":
            from ..library import folder_from_pattern
            d = self._current_doc()
            pat = self.settings.out_folder_pattern if out else self.settings.folder_pattern
            self.folder.setEditText(folder_from_pattern(pat, d))
            if out:
                self.tax_rel.setChecked(True)
                self._set_cat("E-Einnahmen")
        if not self._loading:
            self._update_target()

    def _money_vis(self):
        t = self.doctype.currentText()
        show = (t in INVOICE_TYPES or bool(self.amount.text()) or self.tax_rel.isChecked() or t == "Auftragsbestätigung"
                or self.direction.currentData() == "out")
        self.money_box.setVisible(show)

    def _date_changed(self):
        if not self._loading and self.tax_rel.isChecked():
            self.tax_year.setValue(self.date.date().year())
        self._update_target()

    def _company_done(self):
        """Gelernte Einstellungen übernehmen, wenn eine bekannte Firma gewählt wird (nur beim Ablegen)."""
        if self.mode != "file" or self._loading or getattr(self.lib.db, "closed", False):
            return
        key = self.company.currentText().strip().lower()
        row = next((r for r in self.lib.db.learned() if r["key"] == key), None)
        if row is None:
            return
        if row["folder"] and not self.folder.currentText():
            self.folder.setEditText(row["folder"])
        if row["tax_category"] and not self.tax_cat.currentData():
            self.tax_rel.setChecked(True)
            self._set_cat(row["tax_category"])

    def _name_mode_changed(self, *_):
        self.settings.name_mode = self.name_mode.currentData() or "smart"
        self.settings.save()
        self._update_target()

    def _is_invoice(self) -> bool:
        return self.doctype.currentText().strip() in INVOICE_TYPES

    def _mark_missing(self, *_):
        if self._loading:
            return
        inv = self._is_invoice()
        checks = [
            (self.company, not self.company.currentText().strip()
             and self.doctype.currentText().strip() != "Notiz"),
            (self.amount, inv and self.amount.value() is None),
            (self.amount_eur, self._foreign() and self.amount_eur.value() is None),
            (self.invoice_no, inv and self.doctype.currentText().strip() != "Quittung"
             and not self.invoice_no.text().strip() and not self.order_no.text().strip()),
        ]
        for w, missing in checks:
            if bool(w.property("missing")) != missing:
                w.setProperty("missing", missing)
                w.style().unpolish(w)
                w.style().polish(w)

    def _amount_edited(self):
        """Brutto geändert und Netto/MwSt passen nicht mehr -> neu berechnen."""
        g, n, v = self.amount.value(), self.net.value(), self.vat.value()
        if g is None:
            return
        if n is None or v is None or abs(n + v - g) > 0.02:
            self._calc_vat()
        if self._fx_rate and self._fx_source.startswith("EZB"):
            self.amount_eur.setValue(round(g / self._fx_rate, 2))
            self._mark_missing()

    # ---- Fremdwährung
    def _foreign(self) -> bool:
        return (self.currency.currentText() or "EUR") != "EUR"

    def _fx_vis(self, *_):
        on = self._foreign()
        for w in (self.eur_lbl, self.eur_host, self.fx_lbl):
            w.setVisible(on)
        if not on and not self._loading:
            self.amount_eur.setValue(None)
            self._fx_source, self._fx_rate = "", None
        self._fx_label()
        self._mark_missing()

    def _fx_label(self):
        cur = self.currency.currentText()
        if self._fx_source.startswith("EZB") and self._fx_rate:
            rate = f"{self._fx_rate:.4f}".replace(".", ",")
            self.fx_lbl.setText(f"{self._fx_source} · 1 € = {rate} {cur}")
        elif self._fx_source:
            self.fx_lbl.setText(self._fx_source)
        else:
            self.fx_lbl.setText("Betrag laut Kontoauszug – oder „Kurs vorschlagen“")
        # Hinweis "Euro-Betrag eintragen" ausblenden, sobald einer da ist
        if self.amount_eur.value() is not None and self.warn_lbl.isVisible():
            lines = [ln for ln in self.warn_lbl.text().splitlines() if "Euro-Betrag eintragen" not in ln]
            self.warn_lbl.setText("\n".join(lines))
            self.warn_lbl.setVisible(bool(lines))

    def _eur_typed(self, *_):
        g, e = self.amount.value(), self.amount_eur.value()
        self._fx_source = "manuell (Kontoauszug)" if e is not None else ""
        self._fx_rate = round(g / e, 6) if g and e else None
        self._fx_label()
        self._mark_missing()

    def _fx_suggest(self):
        g = self.amount.value()
        if g is None:
            self.fx_lbl.setText("Erst den Betrag in Fremdwährung eintragen.")
            return
        cur, day = self.currency.currentText(), self.date.date().toString("yyyy-MM-dd")
        self.fx_btn.setEnabled(False)
        self.fx_lbl.setText("Lade EZB-Kurse aus dem Internet …")
        import threading

        def work():
            from .. import fx
            try:
                fx.download()
                res = fx.to_eur(g, cur, day)
                self.fx_done.emit(("ok", res, cur) if res else ("err", f"Kein EZB-Kurs für {cur} am {day}.", cur))
            except Exception as e:  # Netzwerk/SSL
                if fx.has_cache():
                    res = fx.to_eur(g, cur, day)
                    if res:
                        self.fx_done.emit(("ok", res, cur))
                        return
                self.fx_done.emit(("err", f"Keine Verbindung zur EZB ({e.__class__.__name__}). "
                                          "Bitte den Betrag vom Kontoauszug eintragen.", cur))
        threading.Thread(target=work, daemon=True).start()

    def _fx_result(self, res):
        self.fx_btn.setEnabled(True)
        kind, payload, cur = res
        if kind != "ok":
            self.fx_lbl.setText(payload)
            return
        eur, rate, used = payload
        self.amount_eur.setValue(eur)
        self._fx_rate = rate
        self._fx_source = f"EZB-Kurs {used[8:10]}.{used[5:7]}.{used[:4]}"
        self._fx_label()
        self._mark_missing()

    def _calc_vat(self):
        g = self.amount.value()
        txt = self.rate.currentText().split()[0]
        rate = float(txt) if txt not in ("–", "") else 19.0
        if g is None:
            return
        net = round(g / (1 + rate / 100), 2)
        self.net.setValue(net)
        self.vat.setValue(round(g - net, 2))
        self.rate.setCurrentText(f"{int(rate)} %")

    def _current_doc(self) -> Doc:
        d = Doc(**{k: getattr(self.doc, k) for k in self.doc.__dataclass_fields__}) if self.doc else Doc()
        d.doctype = self.doctype.currentText().strip()
        d.company = self.company.currentText().strip()
        d.doc_date = self.date.date().toString("yyyy-MM-dd")
        d.amount = self.amount.value()
        d.currency = self.currency.currentText() or "EUR"
        if d.currency == "EUR":
            d.amount_eur, d.fx_rate, d.fx_source = None, None, ""
        else:
            d.amount_eur, d.fx_rate, d.fx_source = self.amount_eur.value(), self._fx_rate, self._fx_source
        d.net = self.net.value()
        d.vat = self.vat.value()
        rt = self.rate.currentText().split()[0]
        d.vat_rate = float(rt) if rt not in ("–", "") else None
        d.invoice_no = self.invoice_no.text().strip()
        d.order_no = self.order_no.text().strip()
        d.tax_relevant = 1 if self.tax_rel.isChecked() else 0
        d.tax_year = self.tax_year.value() if d.tax_relevant else None
        d.tax_category = (self.tax_cat.currentData() or "") if d.tax_relevant else ""
        d.tax_work_cost = self.work_cost.value() if d.tax_category.startswith("35a") else None
        d.tags = [t.strip() for t in self.tags.text().split(",") if t.strip()]
        d.notes = self.notes.toPlainText()
        # Kundenrechnung: Fälligkeit, Zahlungseingang, Erinnerung „Bezahlt?“
        pay = self.lib.PAY_NOTE
        d.direction = self.direction.currentData() or "in"
        if d.direction == "out":
            d.due_date = self.due.date().toString("yyyy-MM-dd")
            d.paid_date = self.paid.date().toString("yyyy-MM-dd") if self.paid_chk.isChecked() else ""
            if d.paid_date:
                if d.remind_note.startswith(pay):
                    d.remind_at, d.remind_repeat, d.remind_note = "", "", ""
                if d.tax_relevant:
                    d.tax_year = int(d.paid_date[:4])       # EÜR: Zufluss zählt
            elif not d.remind_at or d.remind_note.startswith(pay):
                d.remind_at, d.remind_repeat = f"{d.due_date}T09:00", ""
                d.remind_note = self.lib._pay_note(d)
        else:
            d.due_date, d.paid_date = "", ""
            if d.remind_note.startswith(pay):
                d.remind_at, d.remind_repeat, d.remind_note = "", "", ""
        # Garantie: Erinnerung einen Monat vor Ablauf
        if getattr(self.settings, "feat_warranty", False) and d.direction != "out":
            until = self.war.date().toString("yyyy-MM-dd") if self.war_chk.isChecked() else ""
            if until != d.warranty_until or (until and not d.remind_at):
                if until and (not d.remind_at or d.remind_note.startswith(WARRANTY_NOTE)):
                    at = self.war.date().addDays(-30).toString("yyyy-MM-dd")
                    d.remind_at, d.remind_repeat = f"{at}T09:00", ""
                    d.remind_note = f"{WARRANTY_NOTE}{d.company or 'Kauf'} – Garantie endet am "                                     f"{self.war.date().toString('dd.MM.yyyy')}"
                elif not until and d.remind_note.startswith(WARRANTY_NOTE):
                    d.remind_at, d.remind_repeat, d.remind_note = "", "", ""
            d.warranty_until = until
        return d

    def _war_toggled(self, on: bool):
        self.war.setEnabled(on)
        if on and not self._loading and self.war.date() <= self.date.date():
            self.war.setDate(self.date.date().addYears(2))   # gesetzliche Gewährleistung: 2 Jahre

    def _update_target(self):
        if self._loading:
            return
        if self.mode == "edit" and self.doc and not self.rename_chk.isChecked():
            self.target.setText(self.doc.relpath)
            return
        d = self._current_doc()
        ext = Path(self.src).suffix.lower() if self.src else (Path(self.doc.relpath).suffix if self.doc else "")
        nm = self.name_mode.currentData() if self.mode == "file" else "smart"
        if self.src and nm != "smart":
            name = self.lib.target_name(d, Path(self.src), nm)
        else:
            pat = self.settings.out_name_pattern if d.direction == "out" else self.settings.name_pattern
            name = apply_pattern(pat, d) + ext
        folder = self.folder.currentText().strip().strip("/\\")
        self.target.setText(f"→  {folder}\\{name}" if folder else f"→  {name}")

    # ------------------------------------------------------------ laden
    def clear(self):
        self.doc, self.src = None, None
        self.preview.set_image(None, "Wähle ein Dokument")
        self.setEnabled(False)
        self._form_stack.setCurrentIndex(0)
        self.page_lbl.setText("")
        self.src_lbl.setText("")
        self.btn_prev.setVisible(False)
        self.btn_next.setVisible(False)

    def _fill(self, d: Doc, folder: str):
        self._loading = True
        self.setEnabled(True)
        self._form_stack.setCurrentIndex(1)
        self.doctype.setEditText(d.doctype)
        self.company.setEditText(d.company)
        qd = QDate.fromString(d.doc_date, "yyyy-MM-dd") if d.doc_date else QDate.currentDate()
        self.date.setDate(qd if qd.isValid() else QDate.currentDate())
        self.folder.setEditText(folder)
        self.amount.setValue(d.amount)
        self.currency.setCurrentText(d.currency or "EUR")
        self.amount_eur.setValue(d.amount_eur)
        self._fx_rate, self._fx_source = d.fx_rate, d.fx_source or ""
        self.net.setValue(d.net)
        self.vat.setValue(d.vat)
        self.rate.setCurrentText(f"{int(d.vat_rate)} %" if d.vat_rate is not None else "–")
        self.invoice_no.setText(d.invoice_no)
        self.order_no.setText(d.order_no)
        self.tax_rel.setChecked(bool(d.tax_relevant))
        self.tax_year.setValue(d.tax_year or self.date.date().year())
        self._set_cat(d.tax_category)
        self.work_cost.setValue(d.tax_work_cost)
        self.tags.setText(", ".join(d.tags))
        self.notes.setPlainText(d.notes)
        self.direction.setCurrentIndex(1 if d.direction == "out" else 0)
        today = QDate.currentDate()
        qdue = QDate.fromString(d.due_date, "yyyy-MM-dd") if d.due_date else \
            self.date.date().addDays(int(self.settings.payment_days or 14))
        self.due.setDate(qdue if qdue.isValid() else today)
        qpaid = QDate.fromString(d.paid_date, "yyyy-MM-dd") if d.paid_date else today
        self.paid.setDate(qpaid if qpaid.isValid() else today)
        self.paid_chk.setChecked(bool(d.paid_date))
        self.paid.setEnabled(bool(d.paid_date))
        qw = QDate.fromString(d.warranty_until, "yyyy-MM-dd") if d.warranty_until else self.date.date().addYears(2)
        self.war.setDate(qw if qw.isValid() else self.date.date().addYears(2))
        self.war_chk.setChecked(bool(d.warranty_until))
        self.war.setEnabled(bool(d.warranty_until))
        self._loading = False
        self._direction_vis()
        self._tax_vis()
        self._money_vis()
        self._fx_vis()
        self._update_target()
        self._mark_missing()

    def set_inbox_item(self, src: str, d: Doc, info: dict, origin: str):
        self.src, self.doc, self.origin, self.info = src, d, origin, info
        self.refresh_choices()
        p = Path(src)
        self.heading.setText(_nice_title(d, p.stem))
        conf = info.get("confidence", 0)
        hint = "Alles automatisch erkannt – bitte kurz prüfen."
        if not d.text.strip():
            hint = "Kein Text erkannt – bitte Art und Firma eintragen."
        elif info.get("learned"):
            hint = "Bekannte Firma – Einstellungen vom letzten Mal übernommen."
        if info.get("einvoice"):
            hint = f"⚡ E-Rechnung ({info['einvoice']}) – Beträge, Nummer und Datum exakt aus den Rechnungsdaten."
        if info.get("tax_hint"):
            hint += "  " + info["tax_hint"]
        self.subheading.setText(p.name + "\n" + hint)
        warnings = info.get("warnings", [])
        self.warn_lbl.setText("\n".join(f"⚠  {w}" for w in warnings))
        self.warn_lbl.setVisible(bool(warnings))
        self.src_lbl.setText(str(p.parent))
        self._load_preview(p)
        self._fill(d, info.get("folder", ""))
        self.company.setFocus()
        self.company.lineEdit().selectAll()

    def set_doc(self, d: Doc):
        self.doc, self.src, self.info = d, None, {}
        self.warn_lbl.hide()
        self.refresh_choices()
        self.heading.setText(_nice_title(d, d.title or Path(d.relpath).stem))
        added = d.added[:10] if d.added else ""
        self.subheading.setText(f"{d.relpath}  ·  hinzugefügt {added}")
        self.src_lbl.setText("")
        self._load_preview(self.lib.path_of(d))
        folder = Path(d.relpath).parent.as_posix()
        # Notizen: Name kommt aus der ersten Zeile, nicht aus dem Rechnungsmuster
        is_note = d.doctype == "Notiz"
        self.rename_chk.setChecked(not is_note)
        self.rename_chk.setVisible(not is_note)
        self._fill(d, "" if folder == "." else folder)

    def _load_preview(self, path: Path, page: int = 0):
        img, n = render_preview(path, page=page)
        self._page, self._pages = page, n
        if img is None and path.suffix.lower() in (".md", ".txt"):
            try:
                txt = path.read_text(encoding="utf-8", errors="replace")[:4000]
            except OSError:
                txt = ""
            self.preview.set_text_page(txt)
        elif img is None:
            self.preview.set_image(None, f"{path.suffix.upper().lstrip('.')}-Datei\n(Doppelklick zum Öffnen)")
        else:
            self.preview.set_image(img)
        multi = n > 1
        self.btn_prev.setVisible(multi)
        self.btn_next.setVisible(multi)
        self.page_lbl.setText(f"{page + 1} / {n}" if multi else "")

    def _goto(self, page: int):
        if 0 <= page < self._pages:
            self._load_preview(self._path(), page)

    def _path(self) -> Path:
        return Path(self.src) if self.src else self.lib.path_of(self.doc)

    viewer_cb = None  # vom Hauptfenster gesetzt: Dokument im eigenen Viewer öffnen

    def open_current(self):
        if self.src or self.doc:
            title = self.doc.title if self.doc and not self.src else Path(self._path()).name
            if self.viewer_cb is not None:
                self.viewer_cb(self._path(), title)
            else:
                open_file(self._path())

    def open_external(self):
        if self.src or self.doc:
            open_file(self._path())

    # ------------------------------------------------------------ Aktionen
    def _file(self):
        if not self.src:
            return
        d = self._current_doc()
        if not d.company:
            self.company.setFocus()
            self.subheading.setText("Bitte eine Firma / Marke angeben.")
            return
        if self.settings.confirm_before_filing:
            dlg = ConfirmDialog(self, d, self.target.text(), self._open_warnings(d))
            from .theme import current, set_dark_titlebar
            set_dark_titlebar(dlg, current(self.settings.theme).dark)
            if not dlg.exec():
                return
            if dlg.dont_ask.isChecked():
                self.settings.confirm_before_filing = False
                self.settings.save()
        try:
            rel = self.lib.file_item(self.src, d, self.folder.currentText(), self.origin,
                                     self.name_mode.currentData() or "smart")
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Konnte nicht ablegen:\n{e}")
            return
        self.filed.emit(rel)

    def _open_warnings(self, d: Doc) -> list[str]:
        """Hinweise, die nach den Änderungen des Nutzers noch zutreffen."""
        out = []
        inv = d.doctype in INVOICE_TYPES
        if inv and d.amount is None:
            out.append("Kein Betrag eingetragen")
        if inv and d.doctype != "Quittung" and not d.invoice_no and not d.order_no:
            out.append("Keine Rechnungsnummer")
        if self.info.get("vat_assumed") and d.vat_rate == 19.0 and d.amount == (self.doc.amount if self.doc else None):
            out.append("MwSt war nicht ausgewiesen – mit 19 % berechnet")
        if (d.currency or "EUR") != "EUR":
            if d.amount_eur is None:
                out.append(f"Betrag in {d.currency} – Euro-Betrag fehlt (zählt sonst nicht in den Steuersummen)")
            elif d.fx_source.startswith("EZB"):
                out.append("Euro-Betrag nach EZB-Kurs – weicht ggf. leicht vom Kontoauszug ab")
        if any(w.startswith("Datum nicht gefunden") for w in self.info.get("warnings", [])) and \
                self.doc and d.doc_date == self.doc.doc_date:
            out.append("Datum stand nicht im Dokument – Dateidatum verwendet")
        if self.settings.tax_enabled and d.tax_relevant and not d.tax_category:
            out.append("Steuerrelevant, aber noch keine Kategorie")
        return out

    def _dismiss(self):
        if self.src:
            src = self.src
            self.lib.dismiss(src)
            self.dismissed.emit(src)

    def _save(self):
        if not self.doc:
            return
        d = self._current_doc()
        try:
            d = self.lib.update_doc(d, folder=self.folder.currentText(), rename=self.rename_chk.isChecked())
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Konnte nicht speichern:\n{e}")
            return
        self.doc = d
        self.heading.setText(_nice_title(d, d.title))
        self.subheading.setText(f"Gespeichert · {d.relpath}")
        self.saved.emit(d.id)

    def _delete(self):
        if not self.doc:
            return
        r = QMessageBox.question(self, "In den Papierkorb",
                                 f"„{self.doc.title}“ in den Windows-Papierkorb verschieben?\n"
                                 "Du kannst die Datei dort wiederherstellen.")
        if r == QMessageBox.StandardButton.Yes and self.lib.delete_doc(self.doc):
            self.clear()
            self.deleted.emit()

    def _show_text(self):
        if not self.doc:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Erkannter Text – {self.doc.title}")
        dlg.resize(640, 720)
        lay = QVBoxLayout(dlg)
        te = QPlainTextEdit(self.doc.text or "(kein Text erkannt)")
        te.setReadOnly(True)
        lay.addWidget(te)
        dlg.exec()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_PageDown:
            self._goto(self._page + 1)
        elif e.key() == Qt.Key.Key_PageUp:
            self._goto(self._page - 1)
        else:
            super().keyPressEvent(e)
