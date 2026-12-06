"""E-Rechnungen lesen – ZUGFeRD / Factur-X (PDF mit eingebetteter XML) und XRechnung (CII oder UBL).

Seit 2025 müssen Firmen in Deutschland E-Rechnungen empfangen können. Die Rechnungsdaten stehen dort
maschinenlesbar drin – REO übernimmt Betrag, Netto, MwSt, Nummer, Datum, Fälligkeit und Firma exakt,
statt sie aus dem Text zu schätzen. Komplett offline, ohne Zusatzbibliotheken.
"""
from __future__ import annotations

import re
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_XML = 8 * 1024 * 1024
MAX_PDF = 60 * 1024 * 1024
_MARKERS = (b"CrossIndustryInvoice", b"urn:oasis:names:specification:ubl:schema:xsd:Invoice",
            b"urn:oasis:names:specification:ubl:schema:xsd:CreditNote")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el, *path):
    """Erstes Element entlang eines Pfads aus lokalen Namen (Namensräume egal); '**' = beliebig tief."""
    cur = [el]
    for name in path:
        nxt = []
        for c in cur:
            it = c.iter() if name.startswith("**") else list(c)
            want = name.lstrip("*")
            nxt.extend(x for x in it if x is not c and _local(x.tag) == want)
        if not nxt:
            return None
        cur = nxt
    return cur[0]


def _text(el, *path) -> str:
    x = _find(el, *path) if path else el
    return (x.text or "").strip() if x is not None else ""


def _num(s: str) -> float | None:
    try:
        return round(float(s.replace(",", ".")), 2) if s else None
    except ValueError:
        return None


def _date(s: str) -> str:
    s = (s or "").strip()
    if re.fullmatch(r"\d{8}", s):
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else ""


# ------------------------------------------------------------------ XML -> Daten
def parse_xml(data: bytes) -> dict | None:
    if len(data) > MAX_XML or not any(m in data[:200_000] for m in _MARKERS):
        return None
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return None
    kind = _local(root.tag)
    if kind == "CrossIndustryInvoice":
        return _parse_cii(root)
    if kind in ("Invoice", "CreditNote"):
        return _parse_ubl(root, kind)
    return None


def _parse_cii(r) -> dict:
    doc = _find(r, "ExchangedDocument")
    tx = _find(r, "SupplyChainTradeTransaction")
    agr = _find(tx, "ApplicableHeaderTradeAgreement") if tx is not None else None
    stl = _find(tx, "ApplicableHeaderTradeSettlement") if tx is not None else None
    summ = _find(stl, "SpecifiedTradeSettlementHeaderMonetarySummation") if stl is not None else None
    type_code = _text(doc, "TypeCode") if doc is not None else ""
    rate = _num(_text(stl, "ApplicableTradeTax", "RateApplicablePercent")) if stl is not None else None
    # bei mehreren Steuersätzen gibt es mehrere TaxTotalAmount-Elemente (eins je Währung) – das in Rechnungswährung
    vat = None
    cur = _text(stl, "InvoiceCurrencyCode") if stl is not None else ""
    if summ is not None:
        for el in summ:
            if _local(el.tag) == "TaxTotalAmount" and (not el.get("currencyID") or el.get("currencyID") == cur
                                                        or vat is None):
                vat = _num((el.text or "").strip())
    d = {
        "format": "ZUGFeRD/XRechnung (CII)",
        "invoice_no": _text(doc, "ID") if doc is not None else "",
        "credit": type_code in ("381", "261", "262", "396", "532"),
        "date": _date(_text(doc, "IssueDateTime", "DateTimeString")) if doc is not None else "",
        "seller": _text(agr, "SellerTradeParty", "Name") if agr is not None else "",
        "buyer": _text(agr, "BuyerTradeParty", "Name") if agr is not None else "",
        "order_no": _text(agr, "BuyerOrderReferencedDocument", "IssuerAssignedID") if agr is not None else "",
        "currency": cur or "EUR",
        "net": _num(_text(summ, "TaxBasisTotalAmount")) if summ is not None else None,
        "vat": vat,
        "gross": _num(_text(summ, "GrandTotalAmount")) if summ is not None else None,
        "due_amount": _num(_text(summ, "DuePayableAmount")) if summ is not None else None,
        "due_date": _date(_text(stl, "SpecifiedTradePaymentTerms", "DueDateDateTime", "DateTimeString"))
        if stl is not None else "",
        "vat_rate": rate,
        "iban": _text(stl, "**PayeePartyCreditorFinancialAccount", "IBANID") if stl is not None else "",
        "items": [_text(li, "**SpecifiedTradeProduct", "Name")
                  for li in (tx.iter() if tx is not None else []) if _local(li.tag) == "IncludedSupplyChainTradeLineItem"],
    }
    return d


def _parse_ubl(r, kind: str) -> dict:
    def party(role):
        p = _find(r, role, "Party")
        if p is None:
            return ""
        return _text(p, "PartyName", "Name") or _text(p, "PartyLegalEntity", "RegistrationName")
    total = _find(r, "LegalMonetaryTotal")
    taxt = _find(r, "TaxTotal")
    cur = _text(r, "DocumentCurrencyCode") or "EUR"
    due = _text(r, "DueDate") or _text(r, "PaymentMeans", "PaymentDueDate")
    return {
        "format": "XRechnung (UBL)",
        "invoice_no": _text(r, "ID"),
        "credit": kind == "CreditNote" or _text(r, "InvoiceTypeCode") in ("381",),
        "date": _date(_text(r, "IssueDate")),
        "seller": party("AccountingSupplierParty"),
        "buyer": party("AccountingCustomerParty"),
        "order_no": _text(r, "OrderReference", "ID"),
        "currency": cur,
        "net": _num(_text(total, "TaxExclusiveAmount")) if total is not None else None,
        "vat": _num(_text(taxt, "TaxAmount")) if taxt is not None else None,
        "gross": _num(_text(total, "TaxInclusiveAmount")) if total is not None else None,
        "due_amount": _num(_text(total, "PayableAmount")) if total is not None else None,
        "due_date": _date(due),
        "vat_rate": _num(_text(taxt, "**TaxSubtotal", "TaxCategory", "Percent")) if taxt is not None else None,
        "iban": _text(r, "PaymentMeans", "PayeeFinancialAccount", "ID"),
        "items": [_text(li, "Item", "Name") for li in r.iter() if _local(li.tag) in ("InvoiceLine", "CreditNoteLine")],
    }


# ------------------------------------------------------------------ Dateien
def _pdf_xml(raw: bytes) -> bytes | None:
    """Eingebettete Rechnungs-XML in einer PDF finden (Streams entpacken, ohne PDF-Bibliothek)."""
    for m in re.finditer(rb"stream\r?\n", raw):
        start = m.end()
        end = raw.find(b"endstream", start)
        if end < 0:
            break
        chunk = raw[start:end].rstrip(b"\r\n")
        head = chunk[:400]
        if any(k in head for k in _MARKERS) or b"<?xml" in head[:20]:
            data = chunk
        else:
            try:
                dobj = zlib.decompressobj()
                peek = dobj.decompress(chunk, 4096)
            except zlib.error:
                continue
            if not (peek.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<") and
                    (any(k in peek for k in _MARKERS) or b"<?xml" in peek[:60])):
                continue
            try:
                data = zlib.decompress(chunk)
            except zlib.error:
                continue
        if any(k in data[:200_000] for k in _MARKERS):
            return data
    return None


def looks_like_einvoice_file(path: Path) -> bool:
    """Schnelltest für .xml-Dateien (nur echte E-Rechnungen kommen in den Eingang)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    return any(m in head for m in _MARKERS)


def from_path(path: Path) -> dict | None:
    ext = path.suffix.lower()
    try:
        if ext == ".xml":
            if path.stat().st_size > MAX_XML:
                return None
            return parse_xml(path.read_bytes())
        if ext == ".pdf":
            if path.stat().st_size > MAX_PDF:
                return None
            raw = path.read_bytes()
            if b"EmbeddedFile" not in raw and not any(m in raw for m in _MARKERS):
                return None
            x = _pdf_xml(raw)
            return parse_xml(x) if x else None
    except OSError:
        return None
    return None


def to_text(d: dict) -> str:
    """Lesbarer Text für die Suche und die Vorschau von .xml-Rechnungen."""
    from .suggest import fmt_money
    lines = [f"{'Gutschrift' if d.get('credit') else 'Rechnung'} {d.get('invoice_no', '')}".strip(),
             f"E-Rechnung · {d.get('format', '')}", "",
             f"Von: {d.get('seller', '')}", f"An: {d.get('buyer', '')}"]
    if d.get("date"):
        lines.append(f"Rechnungsdatum: {d['date'][8:10]}.{d['date'][5:7]}.{d['date'][:4]}")
    if d.get("due_date"):
        lines.append(f"Fällig am: {d['due_date'][8:10]}.{d['due_date'][5:7]}.{d['due_date'][:4]}")
    if d.get("order_no"):
        lines.append(f"Bestellnummer: {d['order_no']}")
    items = [i for i in d.get("items", []) if i]
    if items:
        lines += ["", "Positionen:"] + [f"  · {i}" for i in items[:40]]
    cur = d.get("currency", "EUR")
    lines.append("")
    for label, key in (("Netto", "net"), ("MwSt", "vat"), ("Gesamt", "gross")):
        if d.get(key) is not None:
            lines.append(f"{label}: {fmt_money(d[key], cur)}")
    if d.get("iban"):
        lines.append(f"IBAN: {d['iban']}")
    return "\n".join(lines)


def apply(doc, info: dict, d: dict, settings, db=None) -> None:
    """Exakte Werte aus der E-Rechnung ins vorgeschlagene Dokument übernehmen."""
    from .suggest import own_names, short_company
    names = own_names(settings)
    seller, buyer = d.get("seller", ""), d.get("buyer", "")
    own = bool(names) and any(n in seller.lower() for n in names)
    old_company = doc.company
    if own:
        doc.direction = "out"
        doc.company = short_company(buyer) if buyer else doc.company
        doc.tax_relevant, doc.tax_category = 1, "E-Einnahmen"
    elif seller:
        doc.company = short_company(seller)
    doc.doctype = "Gutschrift" if d.get("credit") else "Rechnung"
    if d.get("invoice_no"):
        doc.invoice_no = d["invoice_no"]
    if d.get("order_no") and not doc.order_no:
        doc.order_no = d["order_no"]
    if d.get("date"):
        doc.doc_date = d["date"]
        if doc.tax_relevant:
            doc.tax_year = int(d["date"][:4])
    doc.currency = d.get("currency") or "EUR"
    gross = d.get("gross") if d.get("gross") is not None else d.get("due_amount")
    if gross is not None:
        doc.amount = gross
        doc.net = d.get("net") if d.get("net") is not None else (
            round(gross - d["vat"], 2) if d.get("vat") is not None else doc.net)
        doc.vat = d.get("vat") if d.get("vat") is not None else (
            round(gross - doc.net, 2) if doc.net is not None else doc.vat)
        doc.vat_rate = d.get("vat_rate") if d.get("vat_rate") is not None else doc.vat_rate
    if doc.direction == "out" and d.get("due_date"):
        doc.due_date = d["due_date"]
    # Firma hat sich geändert -> Gelerntes zur neuen Firma übernehmen
    if doc.company != old_company and doc.direction != "out" and db is not None:
        row = next((r for r in db.learned() if r["key"] == doc.company.lower()), None)
        if row is not None:
            info["folder"] = row["folder"] or ""
            if row["tax_category"]:
                doc.tax_category, doc.tax_relevant = row["tax_category"], row["tax_relevant"] or 0
            info["learned"] = True
        else:
            info["folder"] = ""
    drop = ("Betrag nicht gefunden", "Keine Rechnungsnummer", "MwSt nicht ausgewiesen", "Firma unsicher",
            "Kunde unsicher", "Datum nicht gefunden")
    info["warnings"] = [w for w in info.get("warnings", []) if not w.startswith(drop)]
    info["vat_assumed"] = False
    info["confidence"] = 1.0
    info["einvoice"] = d.get("format", "E-Rechnung")
