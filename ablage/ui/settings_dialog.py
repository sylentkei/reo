"""Einstellungen – eine Seite mit Karten, die sich der Fensterbreite anpassen
(breit: zwei Spalten, schmal: untereinander). Alles scrollt, nichts wird abgeschnitten.

Weitere Werte (Dateinamen-Muster …) haben sinnvolle Vorgaben und lassen sich bei Bedarf in settings.json ändern.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTime
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QPlainTextEdit, QTimeEdit, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import APP_NAME
from ..config import Settings
from . import theme
from .responsive import CardGrid, flow, wrap_label

# (Einstellung, Text, Erklärung) – Reihenfolge in der Karte „Zusatzfunktionen“
FEATURES = [
    ("feat_einvoice", "E-Rechnungen exakt auslesen",
     "ZUGFeRD, Factur-X und XRechnung: Beträge, Nummer und Datum kommen direkt aus den Rechnungsdaten."),
    ("feat_palette", "Schnellsuche mit Strg+K", "Dokumente, Ordner und Befehle in einem Fenster finden."),
    ("feat_writer", "Kundenrechnungen in REO schreiben",
     "Rechnung mit Positionen erstellen, als PDF ablegen, fortlaufende Nummer. Aus, wenn du eine eigene "
     "Rechnungssoftware nutzt."),
    ("feat_dunning", "Zahlungserinnerungen", "Für überfällige Kundenrechnungen: freundliche Erinnerung als PDF "
                                             "oder E-Mail-Entwurf."),
    ("feat_bank", "Kontoauszug abgleichen",
     "CSV aus dem Online-Banking laden: Zahlungseingänge haken Rechnungen ab, Abbuchungen ohne Beleg fallen auf."),
    ("feat_recurring", "Fehlende Monatsrechnungen erkennen",
     "Telefon, Strom, Abos: REO merkt, wenn eine regelmäßige Rechnung ausbleibt."),
    ("feat_warranty", "Garantie merken", "Kaufdatum + 2 Jahre (änderbar); Erinnerung einen Monat vor Ablauf."),
    ("feat_review", "Jahresrückblick", "Ausgaben nach Monat, Firma und Kategorie auf einen Blick."),
    ("feat_phone", "Handy-Scan über WLAN",
     "QR-Code scannen, Beleg fotografieren – landet direkt im Eingang. Nur im eigenen WLAN (nicht im "
     "öffentlichen), nur solange das Fenster offen ist. Nichts geht über das Internet."),
]


def _swatch(key: str) -> QIcon:
    """Kleine Farbprobe fürs Design-Menü: Hintergrund, Fläche, Text und Akzent."""
    if key == "system":
        a, b = theme.LIGHT, theme.DARK
    else:
        a = b = theme.palette_for(key)
    ratio = 2
    w, h = 54, 18
    pm = QPixmap(w * ratio, h * ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(ratio, ratio)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5, 5)
    p.setClipPath(clip)
    p.fillRect(QRectF(0, 0, w / 2, h), QColor(a.bg))
    p.fillRect(QRectF(w / 2, 0, w / 2, h), QColor(b.bg))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(a.surface))
    p.drawRoundedRect(QRectF(5, 4, 16, 10), 2, 2)
    p.setBrush(QColor(a.text))
    p.drawRect(QRectF(8, 7, 10, 1.6))
    p.drawRect(QRectF(8, 10, 6, 1.6))
    for i, col in enumerate((b.accent, b.ok, b.danger)):
        p.setBrush(QColor(col))
        p.drawEllipse(QRectF(26 + i * 9, 5, 8, 8))
    p.setClipping(False)
    p.setPen(QColor(0, 0, 0, 60))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5, 5)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return QIcon(pm)


def _cleanup_logos(keep: str, drop: str) -> None:
    """Alte Logo-Kopien im Programmordner aufräumen (nur eigene Kopien, nie die Originaldatei)."""
    from ..config import APPDATA
    d = APPDATA / "logo"
    if not d.is_dir():
        return
    for f in d.glob("eigenes_logo_*"):
        if str(f) != keep:
            try:
                f.unlink()
            except OSError:
                pass


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None, on_reset=None, on_preview=None):
        super().__init__(parent)
        self.s = settings
        self._on_preview = on_preview
        self.setWindowTitle("Einstellungen")
        self.setMinimumSize(380, 360)
        scr = (parent.screen() if parent is not None else QApplication.primaryScreen()).availableGeometry()
        self.resize(min(1080, int(scr.width() * 0.92)), min(860, scr.height() - 60))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("page")
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        title = QLabel("Einstellungen")
        title.setObjectName("pageTitle")
        lay.addWidget(title)
        grid = CardGrid(min_col=400, max_cols=2, spacing=14, masonry=True)
        lay.addWidget(grid)
        lay.addStretch(1)

        def card(name: str, hint: str = "") -> QVBoxLayout:
            f = QFrame()
            f.setObjectName("card")
            f.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            v = QVBoxLayout(f)
            v.setContentsMargins(18, 14, 18, 16)
            v.setSpacing(8)
            t = QLabel(name)
            t.setObjectName("sectionTitle")
            v.addWidget(t)
            if hint:
                v.addWidget(wrap_label(hint))
            grid.add(f)
            return v

        def radios(v: QVBoxLayout, options, current, label: str = ""):
            if label:
                v.addWidget(wrap_label(label, "muted"))
            group = QButtonGroup(self)
            btns = []
            for key, text in options:
                rb = QRadioButton(text)
                rb.setProperty("key", key)
                rb.setChecked(current == key)
                group.addButton(rb)
                btns.append(rb)
            v.addWidget(flow(*btns))
            return group

        def check(v: QVBoxLayout, text: str, value: bool, hint: str = "") -> QCheckBox:
            cb = QCheckBox(text)
            cb.setChecked(value)
            v.addWidget(cb)
            if hint:
                h = wrap_label(hint, "faint")
                h.setContentsMargins(28, 0, 0, 2)
                v.addWidget(h)
            return cb

        # Bibliothek
        v = card("Bibliothek", "Hier liegen deine Dokumente als ganz normale Ordner und Dateien.")
        row = QHBoxLayout()
        self.library = QLineEdit(settings.library)
        self.library.setMinimumWidth(120)
        b = QPushButton("Ändern …")
        b.clicked.connect(self._pick_library)
        row.addWidget(self.library, 1)
        row.addWidget(b)
        v.addLayout(row)

        # Darstellung
        v = card("Darstellung")
        v.addWidget(wrap_label("Design", "muted"))
        self.theme = QComboBox()
        self.theme.setIconSize(QSize(54, 18))
        self.theme.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.theme.setMinimumContentsLength(12)
        for key, label in theme.DESIGN_CHOICES:
            self.theme.addItem(_swatch(key), label, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.theme)))
        v.addWidget(self.theme)
        self.theme_blurb = wrap_label("", "faint")
        v.addWidget(self.theme_blurb)
        self._blurb()
        self.theme.currentIndexChanged.connect(self._theme_changed)
        self.ui_scale = radios(v, [("compact", "Kompakt"), ("normal", "Normal"), ("large", "Groß")],
                               settings.ui_scale, "Schriftgröße")
        # eigene Akzentfarbe
        v.addWidget(wrap_label("Eigene Akzentfarbe (Knöpfe, Markierungen)", "muted"))
        self._accent = settings.accent_color
        self.accent_btn = QPushButton()
        self.accent_btn.clicked.connect(self._pick_accent)
        acc_reset = QPushButton("Farbe des Designs")
        acc_reset.setObjectName("ghost")
        acc_reset.clicked.connect(lambda: self._set_accent(""))
        v.addWidget(flow(self.accent_btn, acc_reset, hspacing=8))
        self._accent_label()
        # Nachtmodus
        v.addWidget(wrap_label("Abends automatisch wechseln zu", "muted"))
        self.night = QComboBox()
        self.night.setIconSize(QSize(54, 18))
        self.night.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.night.setMinimumContentsLength(10)
        self.night.addItem("Nicht wechseln", "")
        for key, label in theme.DESIGN_CHOICES:
            if key != "system":
                self.night.addItem(_swatch(key), label, key)
        self.night.setCurrentIndex(max(0, self.night.findData(settings.night_theme)))
        self.night_from = QTimeEdit(QTime.fromString(settings.night_from or "20:00", "HH:mm"))
        self.night_to = QTimeEdit(QTime.fromString(settings.night_to or "07:00", "HH:mm"))
        for te in (self.night_from, self.night_to):
            te.setDisplayFormat("HH:mm")
        v.addWidget(self.night)
        v.addWidget(flow(QLabel("von"), self.night_from, QLabel("bis"), self.night_to, hspacing=8))

        def _night_toggle(*_):
            on = bool(self.night.currentData())
            self.night_from.setEnabled(on)
            self.night_to.setEnabled(on)
        self.night.currentIndexChanged.connect(_night_toggle)
        _night_toggle()
        # eigenes Logo
        v.addWidget(wrap_label("Eigenes Logo – ersetzt oben links das REO-Logo. So wird REO zu deinem Programm.",
                               "muted"))
        self._own_logo = getattr(settings, "own_logo", "") or ""
        self.logo_preview = QLabel()
        self.logo_preview.setObjectName("logoPreview")
        self.logo_preview.setMinimumHeight(64)
        self.logo_preview.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        v.addWidget(self.logo_preview)
        logo_pick = QPushButton("Logo wählen …")
        logo_pick.clicked.connect(self._pick_logo)
        self.logo_reset = QPushButton("REO-Logo verwenden")
        self.logo_reset.setObjectName("ghost")
        self.logo_reset.clicked.connect(lambda: self._set_logo(""))
        v.addWidget(flow(logo_pick, self.logo_reset, hspacing=8))
        v.addWidget(wrap_label("PNG mit durchsichtigem Hintergrund oder SVG sieht am besten aus. Dunkle Logos "
                               "bekommen in dunklen Designs automatisch eine helle Unterlage.", "faint"))
        self._logo_label()
        self.anim_sheets = QCheckBox("Blätter-Animation beim Einsortieren (Auto-Orga)")
        self.anim_sheets.setToolTip("Aus: Auto-Orga sortiert sofort ein, ohne dass die Blätter in die Ordner fliegen.")
        self.anim_sheets.setChecked(getattr(settings, "anim_sheets", True))
        v.addWidget(self.anim_sheets)

        # Import-Ordner
        v = card("Import-Ordner", "Neue Dateien in diesen Ordnern landen automatisch im Eingang (z.B. Downloads "
                                  "oder der Scanner-Ordner). Auch per Rechtsklick auf einen Ordner.")
        self.watch = QListWidget()
        self.watch.setMinimumHeight(64)
        self.watch.setMaximumHeight(110)
        self.watch.addItems(settings.watch_folders)
        v.addWidget(self.watch)
        ba = QPushButton("Ordner hinzufügen …")
        ba.clicked.connect(self._add_watch)
        bd = QPushButton("Downloads")
        bd.clicked.connect(lambda: self._add_watch_path(str(Path.home() / "Downloads")))
        br = QPushButton("Entfernen")
        br.clicked.connect(lambda: [self.watch.takeItem(self.watch.row(i)) for i in self.watch.selectedItems()])
        v.addWidget(flow(ba, bd, br, hspacing=8))
        self.watch_invoices_only = check(
            v, "Nur Rechnungen übernehmen", settings.watch_invoices_only,
            "Rechnung, Quittung, Gutschrift, Mahnung. Alles andere bleibt unberührt im Ordner. Was du selbst "
            "hineinziehst, kommt immer an.")

        # Ablegen
        v = card("Ablegen", "Beim Hinzufügen oder Hineinziehen von Dateien:")
        self.import_mode = radios(v, [("move", "In die Ablage verschieben"), ("copy", "Kopieren")],
                                  settings.import_mode)
        v.addWidget(wrap_label("Verschieben: keine doppelten Dateien. Kopieren: das Original bleibt liegen.", "faint"))
        self.confirm = check(v, "Vor dem Ablegen kurz zusammenfassen", settings.confirm_before_filing)
        self.auto_amazon = check(v, "Amazon-Rechnungen ohne Rückfrage ablegen", settings.auto_file_amazon,
                                 "Nur wenn alles sicher erkannt ist.")

        # Steuern
        v = card("Steuern", "Aus: REO ordnet nur deine Dokumente – ohne Steuerbereich, Steuer-Kategorien und "
                            "Steuerpaket. Beträge bleiben. Wieder an: alles ist wieder da.")
        self.tax_enabled = check(v, "Steuer-Funktionen verwenden", settings.tax_enabled)
        self.tax_mode = radios(v, [("employee", "Angestellt"), ("business", "Selbstständig / Firma"),
                                   ("both", "Beides")], settings.tax_mode)

        def _tax_toggle(on):
            for b_ in self.tax_mode.buttons():
                b_.setEnabled(on)
        self.tax_enabled.toggled.connect(_tax_toggle)
        _tax_toggle(settings.tax_enabled)

        # Kundenrechnungen
        v = card("Kundenrechnungen", "Daran erkennt REO deine eigenen Rechnungen an Kunden (Einnahmen). "
                                     "Mehrere Namen mit Komma trennen, z.B. Firmenname und dein Name.")
        self.own_names = QLineEdit(settings.own_names)
        self.own_names.setPlaceholderText("z.B. Mustermedia, Max Mustermann")
        self.own_names.setMinimumWidth(120)
        v.addWidget(self.own_names)
        self.vat_mode = radios(v, [("small", "Kleinunternehmer (§ 19)"), ("regular", "Mit Umsatzsteuer")],
                               settings.vat_mode, "Umsatzsteuer")
        self.payment_days = QSpinBox()
        self.payment_days.setRange(0, 120)
        self.payment_days.setSuffix(" Tage")
        self.payment_days.setValue(int(settings.payment_days or 14))
        pl = wrap_label("Zahlungsziel, wenn auf der Rechnung keins steht", "muted")
        v.addWidget(pl)
        v.addWidget(flow(self.payment_days))

        # Zusatzfunktionen
        v = card("Zusatzfunktionen", "Alles, was es oft schon in eigener Software gibt, ist aus, bis du es "
                                     "einschaltest. Ausgeschaltet verschwindet es komplett aus REO.")
        self.feat = {}
        for key, text, hint in FEATURES:
            self.feat[key] = check(v, text, bool(getattr(settings, key)), hint)

        # Rechnungen schreiben (nur sichtbar, wenn eingeschaltet)
        v = card("Rechnungen schreiben", "Steht als Absender auf deinen Rechnungen.")
        self.writer_card = v.parentWidget()
        self.inv_sender = QPlainTextEdit(settings.inv_sender)
        self.inv_sender.setPlaceholderText("Firmenname\nInhaber/in\nStraße Nr.\nPLZ Ort")
        self.inv_sender.setFixedHeight(96)
        v.addWidget(wrap_label("Name und Anschrift", "muted"))
        v.addWidget(self.inv_sender)
        self.inv_contact = QLineEdit(settings.inv_contact)
        self.inv_contact.setPlaceholderText("E-Mail · Telefon · Website")
        self.inv_bank = QLineEdit(settings.inv_bank)
        self.inv_bank.setPlaceholderText("Bank · IBAN · BIC")
        self.inv_taxid = QLineEdit(settings.inv_taxid)
        self.inv_taxid.setPlaceholderText("Steuernummer oder USt-IdNr. (Pflichtangabe)")
        for w in (self.inv_contact, self.inv_bank, self.inv_taxid):
            w.setMinimumWidth(120)
            v.addWidget(w)
        v.addWidget(wrap_label("Rechnungsnummer: {jahr} und {nr} werden ersetzt ({nr:4} = vierstellig, z. B. 0026)", "muted"))
        self.inv_no_pattern = QLineEdit(settings.inv_no_pattern)
        self.inv_no_pattern.setMinimumWidth(120)
        self.inv_next_no = QSpinBox()
        self.inv_next_no.setRange(1, 999999)
        self.inv_next_no.setValue(int(settings.inv_next_no or 1))
        self.inv_next_no.setPrefix("nächste Nr. ")
        v.addWidget(flow(self.inv_no_pattern, self.inv_next_no, hspacing=8))
        self.inv_footer = QLineEdit(settings.inv_footer)
        self.inv_footer.setPlaceholderText("Schlusssatz, z.B. Vielen Dank für Ihren Auftrag!")
        self.inv_footer.setMinimumWidth(120)
        v.addWidget(self.inv_footer)
        # Logo auf der Rechnung
        v.addWidget(wrap_label("Logo oben rechts auf der Rechnung", "muted"))
        self._inv_logo = getattr(settings, "inv_logo", "") or ""
        self.inv_logo_preview = QLabel()
        self.inv_logo_preview.setMinimumHeight(48)
        il_pick = QPushButton("Logo wählen …")
        il_pick.clicked.connect(self._pick_inv_logo)
        self.inv_logo_same = QPushButton("App-Logo übernehmen")
        self.inv_logo_same.setToolTip("Dein eigenes Logo aus „Darstellung“ auch auf Rechnungen verwenden")
        self.inv_logo_same.clicked.connect(lambda: self._pick_inv_logo(self._own_logo))
        self.inv_logo_del = QPushButton("Kein Logo")
        self.inv_logo_del.setObjectName("ghost")
        self.inv_logo_del.clicked.connect(lambda: self._set_inv_logo(""))
        v.addWidget(self.inv_logo_preview)
        v.addWidget(flow(il_pick, self.inv_logo_same, self.inv_logo_del, hspacing=8))
        self._inv_logo_label()
        # AGB
        self.inv_terms_mode = radios(v, [("none", "Keine AGB"),
                                         ("note", "Hinweis auf der Rechnung („Es gelten unsere AGB …“)"),
                                         ("attach", "AGB als eigene Seite anhängen")],
                                     getattr(settings, "inv_terms_mode", "none") or "none", "AGB")
        self.inv_terms_url = QLineEdit(getattr(settings, "inv_terms_url", ""))
        self.inv_terms_url.setPlaceholderText("Wo stehen deine AGB online? z. B. www.mustermedia.de/agb (optional)")
        self.inv_terms_url.setMinimumWidth(120)
        v.addWidget(self.inv_terms_url)
        self.inv_terms = QPlainTextEdit(getattr(settings, "inv_terms", ""))
        self.inv_terms.setPlaceholderText("Text deiner AGB hier einfügen (für „als eigene Seite anhängen“)")
        self.inv_terms.setFixedHeight(110)
        v.addWidget(self.inv_terms)
        v.addWidget(wrap_label("AGB sind freiwillig. Für Inhalt und Gültigkeit bist du selbst verantwortlich – am "
                               "besten von IHK, Händlerbund o. Ä. prüfen lassen. Beim Schreiben einer Rechnung "
                               "kannst du sie jedes Mal weglassen.", "faint"))

        def _terms_vis(*_):
            b = self.inv_terms_mode.checkedButton()
            mode = b.property("key") if b else "none"
            self.inv_terms_url.setVisible(mode != "none")
            self.inv_terms.setVisible(mode == "attach")
            grid.relayout()
        self.inv_terms_mode.buttonToggled.connect(_terms_vis)
        _terms_vis()
        self.writer_card.setVisible(settings.feat_writer)

        def _writer_vis(on):
            self.writer_card.setVisible(on)
            grid.relayout()
        self.feat["feat_writer"].toggled.connect(_writer_vis)

        # Zurücksetzen
        if on_reset is not None:
            v = card("Zurücksetzen", "Löscht alles in der App: abgelegte Dokumente und Firmenordner in der Ablage "
                                     "(in den Windows-Papierkorb), Tags, Notizen, Beträge, Wiedervorlagen, Gelerntes, "
                                     "Eingang. Der Ordner der Ablage, deine Einstellungen und alles außerhalb der "
                                     "Ablage bleiben.")
            reset_btn = QPushButton("Alles löschen …")
            reset_btn.setObjectName("danger")
            reset_btn.clicked.connect(lambda: on_reset(self))
            v.addWidget(flow(reset_btn))

        # Fußzeile (immer sichtbar, scrollt nicht mit)
        foot = QFrame()
        foot.setObjectName("dialogFoot")
        btns = QHBoxLayout(foot)
        btns.setContentsMargins(24, 10, 24, 14)
        about = QPushButton(f"Über {APP_NAME}")
        about.setObjectName("ghost")
        about.setToolTip("Version, Hersteller, Lizenzbedingungen, Datenschutz, Open-Source-Lizenzen")

        def _about():
            from .about import AboutDialog
            AboutDialog(self).exec()
        about.clicked.connect(_about)
        btns.addWidget(about)
        info = wrap_label("Deine Dokumente bleiben auf deinem PC. Internet nur für EZB-Kurse, wenn du sie abrufst.",
                          "faint")
        info.setToolTip("Details: Über REO → Datenschutz")
        btns.addWidget(info, 1)
        cancel = QPushButton("Abbrechen")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Speichern")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        sep = QFrame()
        sep.setObjectName("sep")
        outer.addWidget(sep)
        outer.addWidget(foot)

    def _pick_library(self):
        d = QFileDialog.getExistingDirectory(self, "Bibliothek wählen", self.library.text())
        if d:
            self.library.setText(str(Path(d)))

    def _add_watch(self):
        d = QFileDialog.getExistingDirectory(self, "Import-Ordner wählen", str(Path.home()))
        if d:
            self._add_watch_path(str(Path(d)))

    def _blurb(self):
        key = self.theme.currentData()
        pal = theme.palette_for(key) if key != "system" else None
        self.theme_blurb.setText(pal.blurb if pal else "Folgt Windows: tagsüber REO Hell, abends REO Dunkel.")

    def _theme_changed(self, *_):
        self._blurb()
        if hasattr(self, "logo_preview"):
            self._logo_label()
        self._preview()

    def _preview(self):
        if self._on_preview:
            self._on_preview({"theme": self.theme.currentData(), "accent_color": self._accent}, self)

    def _accent_label(self):
        c = self._accent
        self.accent_btn.setText("  Farbe wählen …" if not c else f"  {c.upper()}")
        self.accent_btn.setIcon(theme.dot_icon(c or theme.palette_for(self.theme.currentData()).accent, 16))

    def _logo_label(self):
        from . import brand
        img = brand.load_custom(self._own_logo) if self._own_logo else None
        self.logo_reset.setVisible(img is not None)
        if img is None:
            pal = theme.palette_for(self.theme.currentData())
            self.logo_preview.setPixmap(brand.pixmap(pal, 52, self.devicePixelRatioF() or 1.0))
            self.logo_preview.setToolTip("Zurzeit: REO-Logo")
            return
        pal = theme.palette_for(self.theme.currentData())
        self.logo_preview.setPixmap(brand.custom_pixmap(img, pal, 260, 60, self.devicePixelRatioF() or 1.0))
        self.logo_preview.setToolTip(Path(self._own_logo).name)

    def _pick_logo(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        from . import brand
        f, _ = QFileDialog.getOpenFileName(self, "Eigenes Logo wählen", str(Path.home() / "Pictures"),
                                           brand.LOGO_EXT)
        if not f:
            return
        if brand.load_custom(f) is None:
            QMessageBox.warning(self, APP_NAME, "Dieses Bild kann REO nicht lesen. Bitte PNG, JPG oder SVG wählen.")
            return
        # Kopie im Programmordner: das Logo bleibt, auch wenn die Originaldatei verschoben wird
        import shutil
        import time

        from ..config import APPDATA
        d = APPDATA / "logo"
        d.mkdir(parents=True, exist_ok=True)
        dst = d / f"eigenes_logo_{int(time.time())}{Path(f).suffix.lower()}"
        try:
            shutil.copy2(f, dst)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Logo konnte nicht übernommen werden:\n{e}")
            return
        self._set_logo(str(dst))

    def _set_logo(self, path: str):
        self._own_logo = path
        self._logo_label()
        if hasattr(self, "inv_logo_preview"):
            self._inv_logo_label()

    def _inv_logo_label(self):
        from .invoice_writer import load_logo
        img = load_logo(self._inv_logo)
        self.inv_logo_del.setVisible(img is not None)
        self.inv_logo_same.setVisible(bool(self._own_logo) and Path(self._own_logo).is_file())
        if img is None:
            self.inv_logo_preview.clear()
            self.inv_logo_preview.setText("Kein Logo – oben rechts steht nur dein Absender.")
            self.inv_logo_preview.setStyleSheet("")
            return
        ratio = self.devicePixelRatioF() or 1.0
        pm = QPixmap.fromImage(img.scaled(int(220 * ratio), int(44 * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(ratio)
        self.inv_logo_preview.setPixmap(pm)
        # Rechnungen sind weiß: Vorschau auf weißem Papier
        self.inv_logo_preview.setStyleSheet("background: white; border-radius: 8px; padding: 6px;")

    def _pick_inv_logo(self, path=None):
        from PySide6.QtWidgets import QMessageBox

        from . import brand
        from .invoice_writer import copy_logo, load_logo
        if not isinstance(path, str) or not path:
            path, _ = QFileDialog.getOpenFileName(self, "Logo für Rechnungen", str(Path.home() / "Pictures"),
                                                  brand.LOGO_EXT)
            if not path:
                return
        if load_logo(path) is None:
            QMessageBox.warning(self, APP_NAME, "Dieses Bild kann REO nicht lesen. Bitte PNG, JPG oder SVG wählen.")
            return
        try:
            self._set_inv_logo(copy_logo(path))
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Logo konnte nicht übernommen werden:\n{e}")

    def _set_inv_logo(self, path: str):
        self._inv_logo = path
        self._inv_logo_label()

    def _pick_accent(self):
        start = QColor(self._accent or theme.palette_for(self.theme.currentData()).accent)
        col = QColorDialog.getColor(start, self, "Akzentfarbe wählen")
        if col.isValid():
            self._set_accent(col.name())

    def _set_accent(self, c: str):
        self._accent = c
        self._accent_label()
        self._preview()

    def _add_watch_path(self, p: str):
        existing = [self.watch.item(i).text() for i in range(self.watch.count())]
        if p not in existing:
            self.watch.addItem(p)

    def apply(self) -> bool:
        """Übernimmt die Werte. Rückgabe: True, wenn die Bibliothek gewechselt wurde (Neustart nötig)."""
        s = self.s
        changed_lib = str(Path(self.library.text())) != str(Path(s.library))
        s.library = self.library.text().strip() or s.library
        s.theme = self.theme.currentData() or s.theme
        if self.ui_scale.checkedButton():
            s.ui_scale = self.ui_scale.checkedButton().property("key")
        if self.tax_mode.checkedButton():
            s.tax_mode = self.tax_mode.checkedButton().property("key")
        s.tax_enabled = self.tax_enabled.isChecked()
        s.watch_folders = [self.watch.item(i).text() for i in range(self.watch.count())]
        s.watch_invoices_only = self.watch_invoices_only.isChecked()
        s.confirm_before_filing = self.confirm.isChecked()
        s.auto_file_amazon = self.auto_amazon.isChecked()
        if self.import_mode.checkedButton():
            s.import_mode = self.import_mode.checkedButton().property("key")
        s.own_names = self.own_names.text().strip()
        if self.vat_mode.checkedButton():
            s.vat_mode = self.vat_mode.checkedButton().property("key")
        s.payment_days = self.payment_days.value()
        s.accent_color = self._accent
        s.night_theme = self.night.currentData() or ""
        s.night_from = self.night_from.time().toString("HH:mm")
        s.night_to = self.night_to.time().toString("HH:mm")
        s.anim_sheets = self.anim_sheets.isChecked()
        if s.own_logo != self._own_logo:
            old = s.own_logo
            s.own_logo = self._own_logo
            _cleanup_logos(keep=s.own_logo, drop=old)
        for key, cb in self.feat.items():
            setattr(s, key, cb.isChecked())
        s.inv_sender = self.inv_sender.toPlainText().strip()
        s.inv_contact = self.inv_contact.text().strip()
        s.inv_bank = self.inv_bank.text().strip()
        s.inv_taxid = self.inv_taxid.text().strip()
        s.inv_no_pattern = self.inv_no_pattern.text().strip() or "RE-{jahr}-{nr}"
        s.inv_next_no = self.inv_next_no.value()
        s.inv_footer = self.inv_footer.text().strip()
        if s.inv_logo != self._inv_logo:
            from .invoice_writer import cleanup_invoice_logos
            s.inv_logo = self._inv_logo
            cleanup_invoice_logos(s.inv_logo)
        if self.inv_terms_mode.checkedButton():
            s.inv_terms_mode = self.inv_terms_mode.checkedButton().property("key")
        s.inv_terms = self.inv_terms.toPlainText().strip()
        s.inv_terms_url = self.inv_terms_url.text().strip()
        s.save()
        return changed_lib
