"""Kontoauszug-CSV lesen (Sparkasse, DKB, N26) und mit Belegen abgleichen."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablage import bank
from ablage.db import Doc

SPK = ('"Auftragskonto";"Buchungstag";"Valutadatum";"Buchungstext";"Verwendungszweck";"Glaeubiger ID";'
       '"Mandatsreferenz";"Kundenreferenz (End-to-End)";"Sammlerreferenz";"Lastschrift Ursprungsbetrag";'
       '"Auslagenersatz Ruecklastschrift";"Beguenstigter/Zahlungspflichtiger";"Kontonummer/IBAN";"BIC (SWIFT-Code)";'
       '"Betrag";"Waehrung";"Info"\n'
       '"DE1";"20.11.26";"20.11.26";"GUTSCHR. UEBERW.";"RE-2026-012 Halterungen";"";"";"";"";"";"";'
       '"Drohnenclub Neckar e.V.";"DE2";"X";"50,00";"EUR";"Umsatz gebucht"\n'
       '"DE1";"05.11.26";"05.11.26";"FOLGELASTSCHRIFT";"Rechnung 4711";"";"";"";"";"";"";'
       '"Telekom Deutschland GmbH";"DE3";"X";"-39,95";"EUR";"Umsatz gebucht"\n'
       '"DE1";"07.11.26";"07.11.26";"KARTENZAHLUNG";"Baumarkt";"";"";"";"";"";"";'
       '"OBI";"DE4";"X";"-1.234,50";"EUR";"Umsatz gebucht"\n').encode("cp1252")

DKB = ('"Konto";"Girokonto DE99"\n""\n"Kontostand vom 30.11.2026:";"1.000,00 €"\n""\n'
       '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";"Zahlungsempfänger*in";"Verwendungszweck";'
       '"Umsatztyp";"IBAN";"Betrag (€)";"Gläubiger-ID";"Mandatsreferenz";"Kundenreferenz"\n'
       '"21.11.26";"21.11.26";"Gebucht";"FPV Freunde GbR";"Max Mustermann";"Danke";"Eingang";"DE5";"120";"";"";""\n'
       ).encode("utf-8-sig")

N26 = ('"Date","Payee","Account number","Transaction type","Payment reference","Amount (EUR)",'
       '"Amount (Foreign Currency)","Type Foreign Currency","Exchange Rate"\n'
       '"2026-11-03","Hetzner Online GmbH","","MasterCard Payment","","-11.90","","",""\n').encode()


def test_all():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "s.csv").write_bytes(SPK); (t / "d.csv").write_bytes(DKB); (t / "n.csv").write_bytes(N26)
        s = bank.read_csv(t / "s.csv")
        assert [x.amount for x in s] == [50.0, -39.95, -1234.5], s
        assert s[0].day == "2026-11-20" and "Drohnenclub" in s[0].name and "RE-2026-012" in s[0].purpose
        d = bank.read_csv(t / "d.csv")
        assert d[0].amount == 120.0 and "FPV Freunde" in d[0].name, d
        n = bank.read_csv(t / "n.csv")
        assert n[0].amount == -11.9 and n[0].day == "2026-11-03", n
    docs = [Doc(id=1, direction="out", company="Drohnenclub Neckar", invoice_no="RE-2026-012", amount=50.0,
                doc_date="2026-11-15"),
            Doc(id=2, direction="out", company="Anderer Kunde", invoice_no="RE-2026-013", amount=50.0,
                doc_date="2026-11-16"),
            Doc(id=3, direction="in", company="Telekom", amount=39.95, doc_date="2026-10-28"),
            Doc(id=4, direction="in", company="Hetzner", amount=11.9, doc_date="2026-11-02")]
    r = bank.match(s + d + n, docs)
    assert len(r.paid) == 1 and r.paid[0].doc.id == 1 and r.paid[0].sure, r.paid
    assert {m.doc.id for m in r.covered} == {3, 4}, r.covered
    assert [x.name for x in r.missing] == ["OBI"] and len(r.unknown_in) == 1
    assert bank.parse_amount("1,234.56") == 1234.56 and bank.parse_amount("12,50-") == -12.5


def test_foreign_and_number():
    """USD-Rechnung in Euro bezahlt: Zuordnung über die Rechnungsnummer; abweichender Euro-Betrag ist ok."""
    out = Doc(id=1, direction="out", company="Studio Limonade", amount=393.57, currency="USD", invoice_no="HM-2025-0008",
              doc_date="2025-05-20")
    eur = Doc(id=2, direction="out", company="Alba Handelskontor", amount=100.0, invoice_no="HM-2025-0001",
              doc_date="2025-05-20")
    inc = Doc(id=3, direction="in", company="Papierhaus West", amount=957.01, currency="USD", invoice_no="RE-2025-0007",
              doc_date="2025-07-13")
    txs = [bank.Tx("2025-06-01", 362.08, "Studio Limonade", "HM-2025-0008"),
           bank.Tx("2025-06-02", 80.0, "Alba Handelskontor", "HM-2025-0001"),
           bank.Tx("2025-07-20", -880.45, "Papierhaus West GmbH", "RE-2025-0007 Mustermann Media")]
    r = bank.match(txs, [out, eur, inc])
    by = {m.doc.id: m for m in r.paid}
    assert by[1].sure and "USD" in by[1].why, by
    assert not by[2].sure, "Teilzahlung muss geprüft werden"
    assert r.covered and r.covered[0].doc.id == 3 and r.covered[0].sure and not r.missing, r


if __name__ == "__main__":
    test_all()
    test_foreign_and_number()
    print("ok  Kontoauszug Sparkasse/DKB/N26 + Abgleich")
