r"""Tests Kundenrechnungen:  .venv\Scripts\python.exe tests\test_outgoing.py"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablage.config import Settings  # noqa: E402
from ablage.suggest import guess_customer, guess_due, is_own_invoice, suggest  # noqa: E402

S = Settings(own_names="mustermedia, Max Mustermann", vat_mode="small", payment_days=14)

OWN = """mustermedia · Grafik & Webdesign
Inh. Max Mustermann · Musterstr. 1 · 12345 Musterstadt

Rechnung an:
Drohnenclub Neckar e.V.
z. Hd. Herr Becker
Hauptstraße 12
12345 Musterstadt

Rechnung Nr. RE-2026-012
Rechnungsdatum: 15.11.2026
3D-Druck Halterungen 4 x 12,50 € 50,00 €
Gesamtbetrag 50,00 €
Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.
Zahlbar innerhalb von 10 Tagen ohne Abzug.
IBAN DE12 3456 7890 1234 5678 90 · mustermedia
"""

RECEIVED = """Rotorama, s.r.o.
Okrajová 1351
Customer:
Max Mustermann
Musterstraße 1
12345 Musterstadt
Invoice - Tax Document #202524819
Issue date: 8. 10. 2025
Total amount (EUR) 49,94
"""


def test_detect():
    assert is_own_invoice(OWN, S)
    assert not is_own_invoice(RECEIVED, S), "an uns adressierte Rechnung ist keine eigene"
    assert not is_own_invoice(OWN, Settings())  # ohne eigene Namen keine Erkennung


def test_customer_and_due():
    assert guess_customer(OWN, S).startswith("Drohnenclub Neckar"), guess_customer(OWN, S)
    assert guess_due(OWN, date(2026, 11, 15), 14) == "2026-11-25"
    assert guess_due("Rechnung ohne Ziel", date(2026, 11, 15), 14) == "2026-11-29"
    assert guess_due("Bitte überweisen Sie bis zum 01.12.2026", date(2026, 11, 15), 14) == "2026-12-01"


def test_suggest_out():
    d, info = suggest(OWN, Path("x.pdf"), None, S)
    assert d.direction == "out" and info["direction"] == "out"
    assert d.company.startswith("Drohnenclub Neckar"), d.company
    assert d.invoice_no == "RE-2026-012", d.invoice_no
    assert d.amount == 50.0 and d.vat == 0.0, (d.amount, d.net, d.vat)
    assert d.due_date == "2026-11-25" and d.tax_category == "E-Einnahmen"
    d2, _ = suggest(RECEIVED, Path("y.pdf"), None, S)
    assert d2.direction == "in"


if __name__ == "__main__":
    test_detect()
    test_customer_and_due()
    test_suggest_out()
    print("ok  Kundenrechnungen")
