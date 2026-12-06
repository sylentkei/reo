r"""Tests der Steuer-Stichwort-Regeln:  .venv\Scripts\python.exe tests\test_tax_rules.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablage.tax_rules import suggest_category  # noqa: E402

CASES = [
    # (Text, Firma, Art, Modus, Netto, erwartet)
    ("Zuwendungsbestätigung über Geldzuwendungen", "Tierheim e.V.", "Spendenquittung", "employee", None, "SA-Spenden"),
    ("Rechnung Löwen-Apotheke Ibuprofen", "Löwen-Apotheke", "Quittung", "employee", 5.0, "AB-Krankheit"),
    ("Privatliquidation nach GOÄ", "Dr. Müller", "Rechnung", "employee", 80.0, "AB-Krankheit"),
    ("Physiotherapeutische Behandlung 6x KG", "Praxis Bewegung", "Rechnung", "employee", 120.0, "AB-Krankheit"),
    ("Monatsbeitrag Kindertagesstätte Sonnenschein", "Stadt Musterstadt", "Rechnung", "employee", 230.0, "SA-Kinderbetreuung"),
    ("Schornsteinfeger Feuerstättenschau Arbeitskosten 45,00", "Bezirksschornsteinfeger Meier", "Rechnung", "employee", 60.0, "35a-Handwerker"),
    ("Nebenkostenabrechnung 2025 Hausmeister Gartenpflege", "Hausverwaltung GmbH", "Rechnung", "employee", 400.0, "35a-Haushalt"),
    ("Beitragsrechnung Zusatzkrankenversicherung", "HanseMerkur", "Rechnung", "employee", 30.0, "SA-Vorsorge"),
    ("Seminar Excel für Fortgeschrittene Teilnahmegebühr", "Akademie XY", "Rechnung", "employee", 300.0, "N-Fortbildung"),
    ("Deutschlandticket Abo Dezember", "Deutsche Bahn", "Rechnung", "employee", 49.0, "N-Fahrt"),
    ("Mitgliedsbeitrag ver.di 2026", "ver.di", "Rechnung", "employee", 120.0, "N-Sonstige"),
    ("Sicherheitsschuhe S3 Größe 44", "Engelbert Strauss", "Rechnung", "employee", 90.0, "N-Arbeitsmittel"),
    ("Ihre Mobilfunkrechnung", "Telekom Deutschland", "Rechnung", "employee", 40.0, "N-Telefon"),
    # Firma
    ("Ihre Mobilfunkrechnung", "Telekom Deutschland", "Rechnung", "business", 40.0, "B-Telefon"),
    ("Claude Pro subscription", "Anthropic", "Rechnung", "business", 18.0, "B-Software"),
    ("Webhosting Paket M Domainverlängerung", "Strato AG", "Rechnung", "business", 10.0, "B-Software"),
    ("Bewirtungsbeleg Ristorante Da Mario", "Da Mario", "Quittung", "business", 60.0, "B-Bewirtung"),
    ("Aral Super E10 45,2 l", "Aral", "Quittung", "business", 70.0, "B-Kfz"),
    ("Hotel Übernachtung 2 Nächte", "Motel One", "Rechnung", "business", 180.0, "B-Reise"),
    ("Steuerberatung Jahresabschluss", "Steuerkanzlei Schmidt", "Rechnung", "business", 900.0, "B-Beratung"),
    ("PLA Filament 1kg schwarz", "Bambu Lab", "Rechnung", "business", 20.0, "B-Waren"),
    ("Lenovo ThinkPad T14", "Notebooksbilliger", "Rechnung", "business", 700.0, "B-GWG"),
    ("Lenovo ThinkPad X1 Carbon", "Notebooksbilliger", "Rechnung", "business", 1500.0, "B-AfA"),
    ("Toner schwarz HP 305", "Viking", "Rechnung", "business", 40.0, "B-Buero"),
    ("Internetmarke Porto", "Deutsche Post", "Rechnung", "business", 5.0, "B-Porto"),
    ("1 Webdesign und Umsetzung 1.450,00", "Nordlicht Webstudio", "Rechnung", "business", 1450.0, "B-Fremd"),
    ("Fotografie – Nutzungsrechte 680,00", "Pixelwerk Designbüro", "Rechnung", "business", 680.0, "B-Fremd"),
    ("Büroreinigung 4 x 78,50", "Copperline", "Rechnung", "business", 314.0, "B-Raum"),
    ("Druck / Broschüren 250 Stück", "Rheinblick", "Rechnung", "business", 500.0, "B-Werbung"),
    ("Reparatur und Diagnose 2 x 110,00", "Studio Formfaktor", "Rechnung", "business", 220.0, "B-Sonstige"),
    # Fallen: dürfen NICHT anschlagen
    ("Flugakku 4S 1300mAh LiPo", "Rotorama", "Rechnung", "business", 40.0, ""),
    ("Küchenmesser Set 3-teilig", "Zwilling", "Rechnung", "business", 50.0, ""),
    ("Bitte melden Sie sich an der Rezeption", "Fitnessstudio", "Rechnung", "employee", 30.0, ""),
    ("Die Gasse ist gesperrt", "Irgendwer", "Brief", "business", None, ""),
    ("Netflix Abonnement Premium", "Netflix", "Rechnung", "business", 17.0, ""),
    ("Total amount (EUR) 49,94", "Rotorama", "Rechnung", "business", 41.0, ""),
]


def test_cases():
    bad = []
    for text, company, doctype, mode, net, want in CASES:
        got, hit = suggest_category(text, company, doctype, mode, net)
        if got != want:
            bad.append(f"{company!r} [{mode}] → {got or '–'} (Stichwort {hit!r}), erwartet {want or '–'}")
    assert not bad, "\n".join(bad)


def test_both_mode_prefers_business():
    assert suggest_category("Seminar Projektmanagement", "Akademie", "Rechnung", "both", 300)[0] == "B-Fortbildung"
    assert suggest_category("Apotheke Ibuprofen", "Apotheke", "Quittung", "both", 5)[0] == "AB-Krankheit"



def test_mixed_items_biggest_wins():
    t = ("Beschreibung Menge Einzelpreis Gesamt\nFlyer A5, 5000 Stück 1 Auftrag 1.216,25 € 1.216,25 €\n"
         "Audio- und Musiklizenz 1 Lizenz 26,73 € 26,73 €\nZwischensumme 1.242,98 €\nRechnungsbetrag 1.242,98 €")
    got = suggest_category(t, "Text & Tinte", "Rechnung", "business", 1000)
    assert got[0] == "B-Werbung", got
    assert suggest_category("Konferenz- und Veranstaltungstechnik 4 Paket 1.928,28 €", "Lumen", "Rechnung",
                            "business", 1600)[0] != "B-Fortbildung"


if __name__ == "__main__":
    test_mixed_items_biggest_wins()
    test_cases()
    test_both_mode_prefers_business()
    print(f"ok  {len(CASES)} Fälle + Modus Beides")
