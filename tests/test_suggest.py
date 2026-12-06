"""Schnelltests der Erkennung:  .venv\\Scripts\\python.exe -m pytest tests  (oder direkt ausführen)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ablage.suggest import guess_amounts, guess_company, guess_date, guess_doctype, guess_invoice_no, \
    apply_pattern, parse_money  # noqa: E402
from ablage.db import Doc  # noqa: E402
from ablage.tax import parse_amazon_csv  # noqa: E402

TELEKOM = """Telekom Deutschland GmbH
Postfach 100, 53105 Bonn
Ihre Rechnung für März 2026
Rechnungsdatum 12.03.2026
Rechnungsnummer 1234 5678 9012
Kundennummer 99887766
Summe netto 41,97 €
Umsatzsteuer 19 % 7,98 €
Rechnungsbetrag 49,95 €
www.telekom.de
"""

AMAZON = """Rechnung
Amazon EU S.à r.l., Niederlassung Deutschland
Bestellnummer 302-1234567-7654321
Rechnungsdatum / Lieferdatum 05 Februar 2026
Rechnungsnummer DE6ABCD123
Verkauft von Amazon EU S.à r.l.
Zwischensumme (ohne USt.) 84,03 €
USt. 19% 15,97 €
Gesamtpreis 100,00 €
"""

APOTHEKE = """Löwen-Apotheke
Kassenbon
Datum: 03.01.2026 14:22
Ibuprofen 400  5,99
SUMME EUR 5,99
"""


def test_telekom():
    c, _ = guess_company(TELEKOM, None)
    assert c == "Telekom", c
    assert guess_doctype(TELEKOM) == "Rechnung"
    assert str(guess_date(TELEKOM)) == "2026-03-12"
    assert guess_amounts(TELEKOM)[:4] == (49.95, 41.97, 7.98, 19.0), guess_amounts(TELEKOM)
    assert guess_invoice_no(TELEKOM).startswith("1234")


def test_amazon():
    c, _ = guess_company(AMAZON, None)
    assert c == "Amazon"
    assert str(guess_date(AMAZON)) == "2026-02-05"
    g, n, v, r, _ = guess_amounts(AMAZON)
    assert (g, v, r) == (100.0, 15.97, 19.0), (g, n, v, r)
    assert n == 84.03


def test_brand_over_parent_company():
    text = ("MediaMarkt Musterstadt\nMedia-Saturn Deutschland GmbH · Filiale Musterstadt\nRechnung\n"
            "Rechnungsnummer: MM-2026-1\nGesamtbetrag 1.299,00 €\nwww.mediamarkt.de\n")
    c, _ = guess_company(text, None)
    assert c == "MediaMarkt", c


def test_sender_line():
    text = ("Rechnung\nNordlicht Druck · Hafenstraße 88 · 34567 Küstenort\nMax Mustermann\nMusterstraße 17\n"
            "12345 Musterstadt\nRechnungsnummer: R-1\nGesamtbetrag 119,00 €\nIBAN DE00 0000 0000 0000 0000 00\n")
    c, _ = guess_company(text, None)
    assert c == "Nordlicht Druck", c
    from ablage.suggest import sender_line
    assert sender_line(["Holzwurm Sägewerkstr. 7, 67890 Waldheim"])[0] == "Holzwurm"
    assert sender_line(["Tel. 0123 · Fax 0456 · 12345 Musterstadt"]) is None


def test_receipt():
    assert guess_doctype(APOTHEKE) == "Quittung"
    assert guess_amounts(APOTHEKE)[0] == 5.99
    assert str(guess_date(APOTHEKE)) == "2026-01-03"


def test_money_and_pattern():
    assert parse_money("1.234,56") == 1234.56
    assert parse_money("1,234.56") == 1234.56
    d = Doc(company="Telekom Deutschland", doctype="Rechnung", doc_date="2026-03-12")
    assert apply_pattern("{firma}-{art}-{datum}", d) == "Telekom Deutschland-Rechnung-2026-03-12"


def test_amazon_csv(tmp_path=None):
    import tempfile
    p = Path(tempfile.mkdtemp()) / "orders.csv"
    p.write_text("Bestelldatum;Bestellnummer;Titel;Artikelzwischensumme\n"
                 "05.02.2026;302-1234567-7654321;USB-Kabel;10,00\n"
                 "05.02.2026;302-1234567-7654321;Maus;25,50\n"
                 "07.02.2026;302-7654321-1234567;Papier;8,99\n", encoding="utf-8")
    orders = {o["order_no"]: o for o in parse_amazon_csv(p)}
    assert orders["302-1234567-7654321"]["amount"] == 35.5
    assert orders["302-1234567-7654321"]["order_date"] == "2026-02-05"
    assert orders["302-7654321-1234567"]["items"] == "Papier"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
