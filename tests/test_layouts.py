"""Briefkopf-Varianten: Empfängerblock ohne Überschrift, Firmenname + „RECHNUNG“ in einer Zeile, Straßen ohne
„str.“, Rechtsform-Endungen in Wörtern (Verlag, Weg, Reise)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablage.config import Settings
from ablage.suggest import is_own_invoice, guess_customer, short_company, guess_company

S = Settings(own_names="Mustermann Media")

IN_NO_LABEL = """Pixelpunkt Studio
RECHNUNG
Mustermann Media
Musterstraße 1
12345 Musterstadt
Rechnungsnummer RE-1 Rechnungsdatum 01.02.2026
Rechnungsbetrag 100,00 €
Pixelpunkt Studio · Hauptstraße 3 · 10115 Berlin · rechnung@pixelpunkt.example · Tel. 030 123"""

IN_SAME_LINE = """Studio Komet RECHNUNG
Mustermann Media
Musterstraße 1
12345 Musterstadt
Rechnungsbetrag 50,00 €"""

OUT = """Mustermann Media
RECHNUNG
Rheinbogen Immobilien
Uferpromenade 21
68161 Mannheim
Rechnungsbetrag 1.000,00 €
Steuernummer: 12/345/67890
Mustermann Media · Musterstraße 1 · 12345 Musterstadt · max@mustermedia.example"""

OUT_STREETLIKE = """Mustermann Media RECHNUNG
Hafenblick Hotel
An der Mole 5
18055 Rostock
Rechnungsbetrag 10,00 €"""


def test_direction():
    assert not is_own_invoice(IN_NO_LABEL, S)
    assert not is_own_invoice(IN_SAME_LINE, S)
    assert is_own_invoice(OUT, S)
    assert is_own_invoice(OUT_STREETLIKE, S)


def test_customer():
    assert guess_customer(OUT, S) == "Rheinbogen Immobilien", guess_customer(OUT, S)
    assert guess_customer(OUT_STREETLIKE, S) == "Hafenblick Hotel", guess_customer(OUT_STREETLIKE, S)


def test_company_names():
    assert short_company("Papierboot Verlag") == "Papierboot Verlag"
    assert short_company("Holzweg") == "Holzweg"
    assert short_company("Bergzeit Reise") == "Bergzeit Reise"
    assert short_company("Telekom Deutschland GmbH") == "Telekom Deutschland"
    assert short_company("Muster AG") == "Muster"
    assert short_company("Studio Komet RECHNUNG") == "Studio Komet"
    assert guess_company(IN_SAME_LINE, None)[0] == "Studio Komet", guess_company(IN_SAME_LINE, None)


if __name__ == "__main__":
    test_direction(); test_customer(); test_company_names()
    print("OK")
