"""Kurze Einrichtung beim ersten Start: wofür REO genutzt wird und wie die Umsatzsteuer läuft.

Wichtig, weil davon Steuer-Ansicht, Steuerpaket und Kundenrechnungen abhängen (Vorsteuer ja/nein).
Bestehende Installationen sehen den Dialog einmal mit ihren bisherigen Werten vorausgefüllt.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QVBoxLayout, QWidget)

from ..config import Settings


class FirstRunDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("REO einrichten")
        self.setFixedWidth(620)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(10)

        title = QLabel("Willkommen bei REO")
        title.setObjectName("pageTitle")
        v.addWidget(title)
        intro = QLabel("Kurz eingerichtet, damit Steuer-Übersicht und Steuerpaket für dich richtig rechnen. "
                       "Alles lässt sich später in den Einstellungen ändern.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)

        v.addWidget(self._head("1. Wofür nutzt du REO?"))
        self.mode = self._radios(v, [("employee", "Angestellt / privat",
                                      "Werbungskosten, Handwerker, Spenden …"),
                                     ("business", "Selbstständig / Firma",
                                      "Betriebsausgaben und eigene Kundenrechnungen"),
                                     ("both", "Beides",
                                      "z.B. angestellt und nebenberuflich selbstständig")],
                                 settings.tax_mode)

        self.vat_box = QWidget()
        vb = QVBoxLayout(self.vat_box)
        vb.setContentsMargins(0, 6, 0, 0)
        vb.setSpacing(8)
        vb.addWidget(self._head("2. Umsatzsteuer"))
        self.vat = self._radios(vb, [("small", "Kleinunternehmer (§ 19 UStG)",
                                      "Du weist auf deinen Rechnungen keine Umsatzsteuer aus – "
                                      "dann gibt es auch keine Vorsteuer."),
                                     ("regular", "Mit Umsatzsteuer (Regelbesteuerung)",
                                      "Du weist Umsatzsteuer aus und ziehst Vorsteuer ab.")],
                                settings.vat_mode)
        unsure = QLabel("Unsicher? Steht auf deinen eigenen Rechnungen „19 % MwSt“, dann „Mit Umsatzsteuer“. "
                        "Steht dort „gemäß § 19 UStG keine Umsatzsteuer“, dann Kleinunternehmer.")
        unsure.setWordWrap(True)
        unsure.setObjectName("hint")
        vb.addWidget(unsure)
        vb.addWidget(self._head("3. Name deiner Firma (optional)"))
        self.own = QLineEdit(settings.own_names)
        self.own.setPlaceholderText("z.B. Mustermedia, Max Mustermann")
        self.own.setToolTip("Damit erkennt REO deine eigenen Rechnungen an Kunden automatisch.")
        vb.addWidget(self.own)
        v.addWidget(self.vat_box)

        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("  Los geht’s")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        v.addLayout(row)

        self.mode.buttonToggled.connect(lambda *_: self._sync())
        self._sync()

    # ------------------------------------------------------------ Hilfen
    @staticmethod
    def _head(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-weight: 700; margin-top: 6px;")
        return lab

    def _radios(self, layout, options, current) -> QButtonGroup:
        group = QButtonGroup(self)
        for key, label, hint in options:
            rb = QRadioButton(label)
            rb.setProperty("key", key)
            rb.setChecked(key == current)
            group.addButton(rb)
            layout.addWidget(rb)
            h = QLabel(hint)
            h.setWordWrap(True)
            h.setObjectName("hint")
            h.setContentsMargins(26, 0, 0, 2)
            layout.addWidget(h)
        if group.checkedButton() is None:
            group.buttons()[0].setChecked(True)
        return group

    def _key(self, group: QButtonGroup) -> str:
        b = group.checkedButton()
        return b.property("key") if b is not None else ""

    def _sync(self):
        self.vat_box.setVisible(self._key(self.mode) != "employee")
        # Höhe nach umbrochenem Text richten (sonst werden Hinweise abgeschnitten)
        lay = self.layout()
        lay.activate()
        h = lay.totalHeightForWidth(self.width())
        self.setFixedHeight(max(h, 200))

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()

    # ------------------------------------------------------------ Ergebnis
    def apply(self):
        s = self.s
        s.tax_mode = self._key(self.mode) or s.tax_mode
        if s.tax_mode != "employee":
            s.vat_mode = self._key(self.vat) or s.vat_mode
            s.own_names = self.own.text().strip()
        s.tax_setup_done = True
        s.save()

    def done(self, r):
        # auch Schließen über das X zählt als „eingerichtet“ (mit den angezeigten Werten) – kein Nerven
        self.apply()
        super().done(r)
