"""E-Rechnung: CII (ZUGFeRD/XRechnung) und UBL parsen, aus PDF-Anhang holen."""
import sys, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablage import einvoice

CII = b"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
 xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
 xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
 <rsm:ExchangedDocument><ram:ID>2026-0815</ram:ID><ram:TypeCode>380</ram:TypeCode>
  <ram:IssueDateTime><udt:DateTimeString format="102">20261102</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
 <rsm:SupplyChainTradeTransaction>
  <ram:IncludedSupplyChainTradeLineItem><ram:SpecifiedTradeProduct><ram:Name>Hosting November</ram:Name></ram:SpecifiedTradeProduct></ram:IncludedSupplyChainTradeLineItem>
  <ram:ApplicableHeaderTradeAgreement>
   <ram:SellerTradeParty><ram:Name>Hetzner Online GmbH</ram:Name></ram:SellerTradeParty>
   <ram:BuyerTradeParty><ram:Name>mustermedia</ram:Name></ram:BuyerTradeParty>
  </ram:ApplicableHeaderTradeAgreement>
  <ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
   <ram:ApplicableTradeTax><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
   <ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime><udt:DateTimeString format="102">20261116</udt:DateTimeString></ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>
   <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    <ram:TaxBasisTotalAmount>10.00</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">1.90</ram:TaxTotalAmount>
    <ram:GrandTotalAmount>11.90</ram:GrandTotalAmount><ram:DuePayableAmount>11.90</ram:DuePayableAmount>
   </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
  </ram:ApplicableHeaderTradeSettlement>
 </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>"""

UBL = b"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ID>R-77</cbc:ID><cbc:IssueDate>2026-10-01</cbc:IssueDate><cbc:DueDate>2026-10-15</cbc:DueDate>
 <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
 <cac:AccountingSupplierParty><cac:Party><cac:PartyName><cbc:Name>Stadtwerke Musterstadt</cbc:Name></cac:PartyName></cac:Party></cac:AccountingSupplierParty>
 <cac:AccountingCustomerParty><cac:Party><cac:PartyLegalEntity><cbc:RegistrationName>Max Mustermann</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>
 <cac:TaxTotal><cbc:TaxAmount currencyID="EUR">7.00</cbc:TaxAmount><cac:TaxSubtotal><cac:TaxCategory><cbc:Percent>7</cbc:Percent></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>
 <cac:LegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="EUR">100.00</cbc:TaxExclusiveAmount>
  <cbc:TaxInclusiveAmount currencyID="EUR">107.00</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">107.00</cbc:PayableAmount></cac:LegalMonetaryTotal>
 <cac:InvoiceLine><cac:Item><cbc:Name>Strom Oktober</cbc:Name></cac:Item></cac:InvoiceLine>
</Invoice>"""


def test_cii():
    d = einvoice.parse_xml(CII)
    assert d["invoice_no"] == "2026-0815" and d["date"] == "2026-11-02" and d["due_date"] == "2026-11-16", d
    assert d["seller"] == "Hetzner Online GmbH" and d["gross"] == 11.9 and d["net"] == 10.0 and d["vat"] == 1.9
    assert d["vat_rate"] == 19 and d["items"] == ["Hosting November"] and not d["credit"]


def test_ubl():
    d = einvoice.parse_xml(UBL)
    assert d["invoice_no"] == "R-77" and d["seller"] == "Stadtwerke Musterstadt" and d["buyer"] == "Max Mustermann", d
    assert d["gross"] == 107.0 and d["vat"] == 7.0 and d["vat_rate"] == 7 and d["due_date"] == "2026-10-15"


def test_pdf_embedded(tmp):
    body = zlib.compress(CII)
    pdf = (b"%PDF-1.7\n1 0 obj\n<< /Type /EmbeddedFile /Subtype /text#2Fxml /Filter /FlateDecode /Length "
           + str(len(body)).encode() + b" >>\nstream\n" + body + b"\nendstream\nendobj\n"
           + b"2 0 obj\n<< /Length 5 >>\nstream\nhallo\nendstream\nendobj\n%%EOF")
    p = tmp / "zugferd.pdf"
    p.write_bytes(pdf)
    d = einvoice.from_path(p)
    assert d and d["gross"] == 11.9, d
    x = tmp / "x.xml"
    x.write_bytes(UBL)
    assert einvoice.looks_like_einvoice_file(x)
    assert "Strom Oktober" in einvoice.to_text(einvoice.from_path(x))


def test_apply():
    from ablage.db import Doc
    from ablage.config import Settings
    s = Settings(own_names="mustermedia")
    doc, info = Doc(company="Hetz", amount=5.0), {"warnings": ["Betrag nicht gefunden", "Firma unsicher", "x"]}
    einvoice.apply(doc, info, einvoice.parse_xml(CII), s)
    assert doc.company.startswith("Hetzner") and doc.amount == 11.9 and doc.invoice_no == "2026-0815", doc
    assert info["warnings"] == ["x"] and info["einvoice"]
    # eigene Rechnung (Verkäufer = eigener Name) -> Einnahme, Kunde = Käufer
    own = einvoice.parse_xml(CII.replace(b"Hetzner Online GmbH", b"mustermedia FPV").replace(
        b"<ram:Name>mustermedia</ram:Name>", b"<ram:Name>Drohnenclub Neckar e.V.</ram:Name>"))
    doc2, info2 = Doc(), {"warnings": []}
    einvoice.apply(doc2, info2, own, s)
    assert doc2.direction == "out" and "Drohnenclub" in doc2.company and doc2.due_date == "2026-11-16", doc2


if __name__ == "__main__":
    import tempfile
    test_cii(); test_ubl(); test_apply()
    with tempfile.TemporaryDirectory() as t:
        test_pdf_embedded(Path(t))
    print("ok  E-Rechnung CII/UBL/PDF")
