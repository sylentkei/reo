"""Steuern (Deutschland): Kategorien, Jahressummen, Steuerpaket, Amazon-Bestellbericht.

Hinweis: Hilfsmittel zum Sammeln und Summieren – keine Steuerberatung.
"""
from __future__ import annotations

import csv
import html
import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .db import Database, Doc

# key: (Bezeichnung, Gruppe, Formular/Hinweis, Modus)
CATEGORIES: dict[str, tuple[str, str, str, str]] = {
    # ---- Angestellt (Einkommensteuer)
    "N-Arbeitsmittel": ("Arbeitsmittel", "Werbungskosten", "Anlage N", "employee"),
    "N-Fortbildung": ("Fortbildung & Fachliteratur", "Werbungskosten", "Anlage N", "employee"),
    "N-Homeoffice": ("Arbeitszimmer / Homeoffice", "Werbungskosten", "Anlage N", "employee"),
    "N-Fahrt": ("Fahrt- & Reisekosten", "Werbungskosten", "Anlage N", "employee"),
    "N-Bewerbung": ("Bewerbung & Umzug", "Werbungskosten", "Anlage N", "employee"),
    "N-Telefon": ("Telefon & Internet (anteilig)", "Werbungskosten", "Anlage N", "employee"),
    "N-Sonstige": ("Sonstige Werbungskosten", "Werbungskosten", "Anlage N", "employee"),
    "SA-Vorsorge": ("Versicherungen & Vorsorge", "Sonderausgaben", "Anlage Vorsorgeaufwand", "employee"),
    "SA-Spenden": ("Spenden & Mitgliedsbeiträge", "Sonderausgaben", "Anlage Sonderausgaben", "employee"),
    "SA-Kinderbetreuung": ("Kinderbetreuung", "Sonderausgaben", "Anlage Kind", "employee"),
    "SA-Schulgeld": ("Schulgeld (Privatschule)", "Sonderausgaben", "Anlage Kind", "employee"),
    "AB-Krankheit": ("Krankheitskosten", "Außergewöhnliche Belastungen", "Anlage Außergewöhnliche Belastungen", "employee"),
    "AB-Pflege": ("Pflege & Behinderung", "Außergewöhnliche Belastungen", "Anlage Außergewöhnliche Belastungen", "employee"),
    "AB-Sonstige": ("Sonstige (z.B. Bestattung)", "Außergewöhnliche Belastungen", "Anlage Außergewöhnliche Belastungen", "employee"),
    "35a-Haushalt": ("Haushaltsnahe Dienstleistungen", "§35a EStG", "Anlage Haushaltsnahe Aufwendungen", "employee"),
    "35a-Handwerker": ("Handwerkerleistungen", "§35a EStG", "Anlage Haushaltsnahe Aufwendungen", "employee"),
    # ---- Selbstständig / Firma (EÜR)
    "B-Waren": ("Wareneinkauf & Material", "Betriebsausgaben", "EÜR", "business"),
    "B-Buero": ("Bürobedarf", "Betriebsausgaben", "EÜR", "business"),
    "B-GWG": ("Geringwertige Wirtschaftsgüter (≤ 800 € netto)", "Betriebsausgaben", "EÜR", "business"),
    "B-AfA": ("Anlagevermögen (AfA)", "Betriebsausgaben", "EÜR / Anlage AVEÜR", "business"),
    "B-Software": ("Software & Abos", "Betriebsausgaben", "EÜR", "business"),
    "B-Telefon": ("Telefon & Internet", "Betriebsausgaben", "EÜR", "business"),
    "B-Raum": ("Miete & Raumkosten", "Betriebsausgaben", "EÜR", "business"),
    "B-Kfz": ("Kfz-Kosten", "Betriebsausgaben", "EÜR", "business"),
    "B-Reise": ("Reisekosten", "Betriebsausgaben", "EÜR", "business"),
    "B-Bewirtung": ("Bewirtung (70 % abziehbar)", "Betriebsausgaben", "EÜR", "business"),
    "B-Werbung": ("Werbung & Marketing", "Betriebsausgaben", "EÜR", "business"),
    "B-Fremd": ("Fremdleistungen", "Betriebsausgaben", "EÜR", "business"),
    "B-Versicherung": ("Betriebliche Versicherungen", "Betriebsausgaben", "EÜR", "business"),
    "B-Beratung": ("Rechts- & Steuerberatung", "Betriebsausgaben", "EÜR", "business"),
    "B-Fortbildung": ("Fortbildung", "Betriebsausgaben", "EÜR", "business"),
    "B-Gebuehren": ("Gebühren & Beiträge", "Betriebsausgaben", "EÜR", "business"),
    "B-Porto": ("Porto & Versand", "Betriebsausgaben", "EÜR", "business"),
    "B-Sonstige": ("Sonstige Betriebsausgaben", "Betriebsausgaben", "EÜR", "business"),
    "E-Einnahmen": ("Betriebseinnahmen (Ausgangsrechnungen)", "Betriebseinnahmen", "EÜR", "business"),
}


def categories_for(mode: str) -> list[str]:
    if mode == "both":
        return list(CATEGORIES)
    return [k for k, v in CATEGORIES.items() if v[3] == mode]


SHORT = {
    "N-Arbeitsmittel": "Arbeitsmittel", "N-Fortbildung": "Fortbildung", "N-Homeoffice": "Homeoffice",
    "N-Fahrt": "Fahrtkosten", "N-Bewerbung": "Bewerbung", "N-Telefon": "Telefon", "N-Sonstige": "Werbungskosten",
    "SA-Vorsorge": "Vorsorge", "SA-Spenden": "Spenden", "SA-Kinderbetreuung": "Kinderbetreuung",
    "SA-Schulgeld": "Schulgeld", "AB-Krankheit": "Krankheit", "AB-Pflege": "Pflege", "AB-Sonstige": "Belastung",
    "35a-Haushalt": "Haushaltsnah", "35a-Handwerker": "Handwerker", "B-Waren": "Material", "B-Buero": "Büro",
    "B-GWG": "GWG", "B-AfA": "AfA", "B-Software": "Software", "B-Telefon": "Telefon", "B-Raum": "Miete",
    "B-Kfz": "Kfz", "B-Reise": "Reise", "B-Bewirtung": "Bewirtung", "B-Werbung": "Werbung",
    "B-Fremd": "Fremdleistung", "B-Versicherung": "Versicherung", "B-Beratung": "Beratung",
    "B-Fortbildung": "Fortbildung", "B-Gebuehren": "Gebühren", "B-Porto": "Porto", "B-Sonstige": "Betriebsausgabe",
    "E-Einnahmen": "Einnahme",
}


def short_label(key: str) -> str:
    """Kurzes Schild für Listen (der volle Name steht im Formular und in der Steuer-Übersicht)."""
    return SHORT.get(key) or label(key, with_group=False)


def label(key: str, with_group: bool = True) -> str:
    if key not in CATEGORIES:
        return key or "Ohne Kategorie"
    name, group, _, _ = CATEGORIES[key]
    return f"{group} · {name}" if with_group else name


def is_business(key: str) -> bool:
    return CATEGORIES.get(key, ("", "", "", ""))[3] == "business"


def default_category(d: Doc, mode: str) -> str:
    """Vorschlag aus dem Regelwerk (tax_rules.py); der Treffer steht danach in d._tax_rule_hit."""
    from .tax_rules import suggest_category
    net = d.net if d.net is not None else (round(d.amount / 1.19, 2) if d.amount else None)
    cat, hit = suggest_category(d.text, d.company, d.doctype, mode, net)
    try:
        d._tax_rule_hit = hit  # für Hinweise in der Oberfläche
    except AttributeError:
        pass
    return cat


# ------------------------------------------------------------------ Summen
@dataclass
class CatSum:
    key: str
    count: int = 0
    gross: float = 0.0
    net: float = 0.0
    vat: float = 0.0
    work_cost: float = 0.0
    missing_amount: int = 0


def summarize(docs: list[Doc]) -> dict[str, CatSum]:
    out: dict[str, CatSum] = {}
    for d in docs:
        cs = out.setdefault(d.tax_category or "", CatSum(d.tax_category or ""))
        cs.count += 1
        sign = -1 if d.doctype == "Gutschrift" else 1
        gross, net, vat = d.eur()  # immer in Euro (Fremdwährung umgerechnet)
        if gross is None:
            cs.missing_amount += 1
            continue
        cs.gross += sign * gross
        net = net if net is not None else gross - (vat or 0)
        cs.net += sign * net
        if vat is not None:
            cs.vat += sign * vat
        if d.tax_work_cost is not None:
            cs.work_cost += sign * d.tax_work_cost
    for cs in out.values():
        cs.gross, cs.net, cs.vat, cs.work_cost = (round(x, 2) for x in (cs.gross, cs.net, cs.vat, cs.work_cost))
    return out


def deductible_hint(key: str, cs: CatSum, small_business: bool = False) -> str:
    """Kurzer Hinweis, was davon typischerweise angesetzt wird."""
    from .suggest import fmt_money
    if small_business:                       # § 19 UStG: kein Vorsteuerabzug, keine Umsatzsteuer
        if key == "B-Bewirtung":
            return f"70 % von brutto: {fmt_money(round(cs.gross * 0.7, 2))} (Kleinunternehmer)"
        if key.startswith("B-") and key != "B-GWG":
            return f"Brutto {fmt_money(cs.gross)} als Betriebsausgabe (Kleinunternehmer)"
        if key.startswith("E-"):
            return f"Brutto {fmt_money(cs.gross)} · keine Umsatzsteuer (§ 19 UStG)"
    if key == "35a-Handwerker":
        return f"Nur Arbeitskosten: {fmt_money(cs.work_cost)} → 20 % = {fmt_money(round(cs.work_cost * 0.2, 2))} " \
               f"Steuerermäßigung (max. 1.200 €)"
    if key == "35a-Haushalt":
        base = cs.work_cost or cs.gross
        return f"20 % von {fmt_money(base)} = {fmt_money(round(base * 0.2, 2))} (max. 4.000 €)"
    if key == "B-Bewirtung":
        return f"70 % von netto: {fmt_money(round(cs.net * 0.7, 2))}; Vorsteuer voll: {fmt_money(cs.vat)}"
    if key == "B-GWG":
        return "Sofort abschreibbar bis 800 € netto je Gegenstand"
    if key.startswith("B-"):
        return f"Netto {fmt_money(cs.net)} · Vorsteuer {fmt_money(cs.vat)}"
    if key.startswith("E-"):
        return f"Netto {fmt_money(cs.net)} · Umsatzsteuer {fmt_money(cs.vat)}"
    return ""


# ------------------------------------------------------------------ Steuerpaket
def _de(v: float | None) -> str:
    return "" if v is None else f"{v:.2f}".replace(".", ",")


def build_package(db: Database, docs: list[Doc], year: int | None, dest: Path, mode: str,
                  small_business: bool = False) -> Path:
    """ZIP mit Belegen (sortiert nach Kategorie), Übersicht.csv und Übersicht.pdf."""
    from .suggest import clean_part, fmt_money
    dest = Path(dest)
    order = {k: i for i, k in enumerate(categories_for("both"))}
    docs = sorted(docs, key=lambda d: (order.get(d.tax_category, 999), d.doc_date or "", d.id or 0))
    sums = summarize(docs)
    rows = []
    cat_index: dict[str, int] = {}
    counters: dict[str, int] = defaultdict(int)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for d in docs:
            cat = d.tax_category or ""
            if cat not in cat_index:
                cat_index[cat] = len(cat_index) + 1
            folder = f"{cat_index[cat]:02d} {clean_part(label(cat, with_group=False))}"
            counters[cat] += 1
            src = db.library / d.relpath
            gross, net, vat = d.eur()
            amount = _de(gross).replace(",", "-") if gross is not None else "ohne-Betrag"
            name = f"{counters[cat]:03d}_{d.doc_date}_{clean_part(d.company) or 'Unbekannt'}_{amount}{src.suffix.lower()}"
            arc = f"Belege/{folder}/{name}"
            if src.exists():
                z.write(src, arc)
            foreign = (d.currency or "EUR") != "EUR"
            rows.append([f"{cat_index[cat]:02d}-{counters[cat]:03d}", d.doc_date, d.company, d.doctype,
                         d.invoice_no or d.order_no, label(cat), _de(net), _de(vat),
                         _de(d.vat_rate), _de(gross), _de(d.tax_work_cost),
                         f"{_de(d.amount)} {d.currency}" if foreign else "",
                         (d.fx_source or "Euro-Betrag fehlt") if foreign else "",
                         arc if src.exists() else "FEHLT", d.notes.replace("\n", " ")[:200]])
        # CSV (Excel-freundlich: Semikolon, deutsche Dezimalzahlen, UTF-8 mit BOM)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        w.writerow(["Nr", "Datum", "Firma", "Art", "Rechnungs-/Bestellnr.", "Kategorie", "Netto EUR", "MwSt EUR",
                    "MwSt-Satz %", "Brutto EUR", "Arbeitskosten (§35a)", "Originalbetrag", "Umrechnung", "Datei",
                    "Notiz"])
        w.writerows(rows)
        w.writerow([])
        w.writerow(["Summen"])
        for key, cs in sums.items():
            w.writerow(["", "", "", "", "", label(key), _de(cs.net), _de(cs.vat), "", _de(cs.gross),
                        _de(cs.work_cost) if cs.work_cost else "", "", "", f"{cs.count} Belege", ""])
        z.writestr("Übersicht.csv", "﻿" + buf.getvalue())
        z.writestr("Übersicht.pdf", _overview_pdf(docs, sums, year, rows, mode, small_business))
    return dest


def _overview_pdf(docs, sums, year, rows, mode, small_business=False) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    from .suggest import fmt_money
    total_gross = sum(cs.gross for k, cs in sums.items() if not k.startswith("E-"))
    total_vat_in = sum(cs.vat for k, cs in sums.items() if k.startswith("B-"))
    total_income = sum(cs.gross for k, cs in sums.items() if k.startswith("E-"))
    e = html.escape
    parts = [f"""<html><body style="font-family:'Archivo','Segoe UI'; font-size:9pt; color:#222">
    <h2 style="font-family:'Archivo'; font-weight:600">Steuerbelege {year or ''}</h2>
    <p style="color:#666">Erstellt am {date.today().strftime('%d.%m.%Y')} mit REO · {len(docs)} Belege</p>
    <h3 style="font-family:'Archivo'; font-weight:600">Zusammenfassung</h3>
    <table width="100%" cellspacing="0" cellpadding="4" style="border-collapse:collapse">
    <tr style="background:#eee"><th align="left">Kategorie</th><th align="right">Belege</th>
    <th align="right">Netto</th><th align="right">MwSt</th><th align="right">Brutto</th><th align="left">Hinweis</th></tr>"""]
    for key, cs in sums.items():
        parts.append(f"<tr><td>{e(label(key))}</td><td align='right'>{cs.count}</td>"
                     f"<td align='right'>{fmt_money(cs.net)}</td><td align='right'>{fmt_money(cs.vat)}</td>"
                     f"<td align='right'><b>{fmt_money(cs.gross)}</b></td>"
                     f"<td style='color:#666'>{e(deductible_hint(key, cs, small_business))}</td></tr>")
    parts.append(f"<tr style='background:#f5f5f5'><td><b>Ausgaben gesamt</b></td><td></td><td></td>"
                 f"<td align='right'>{fmt_money(total_vat_in) if total_vat_in and not small_business else ''}</td>"
                 f"<td align='right'><b>{fmt_money(round(total_gross, 2))}</b></td><td></td></tr>")
    if total_income:
        parts.append(f"<tr><td><b>Einnahmen gesamt</b></td><td></td><td></td><td></td>"
                     f"<td align='right'><b>{fmt_money(round(total_income, 2))}</b></td><td></td></tr>")
    parts.append("</table>")
    if small_business and mode in ("business", "both"):
        parts.append("<p>Kleinunternehmer (§ 19 UStG): kein Vorsteuerabzug – Betriebsausgaben werden brutto "
                     f"angesetzt: <b>{fmt_money(round(total_gross, 2))}</b></p>")
    elif mode in ("business", "both") and total_vat_in:
        parts.append(f"<p>Vorsteuer aus Betriebsausgaben: <b>{fmt_money(round(total_vat_in, 2))}</b></p>")
    parts.append("""<h3 style="font-family:'Archivo'; font-weight:600">Belege</h3>
    <table width="100%" cellspacing="0" cellpadding="3" style="border-collapse:collapse">
    <tr style="background:#eee"><th align="left">Nr</th><th align="left">Datum</th><th align="left">Firma</th>
    <th align="left">Art / Nummer</th><th align="right">Netto</th><th align="right">MwSt</th><th align="right">Brutto</th></tr>""")
    last_cat = None
    for r in rows:
        if r[5] != last_cat:
            parts.append(f"<tr><td colspan='7' style='padding-top:8px'><b>{e(r[5])}</b></td></tr>")
            last_cat = r[5]
        dt = datetime.strptime(r[1], "%Y-%m-%d").strftime("%d.%m.%Y") if r[1] else ""
        orig = f"<br><span style='color:#888'>{e(r[11])} · {e(r[12])}</span>" if r[11] else ""
        parts.append(f"<tr><td>{e(r[0])}</td><td>{dt}</td><td>{e(r[2])}</td><td>{e(r[3])} {e(r[4])}{orig}</td>"
                     f"<td align='right'>{e(r[6])}</td><td align='right'>{e(r[7])}</td><td align='right'>{e(r[9])}</td></tr>")
    parts.append("</table><p style='color:#888; font-size:7pt'>Zusammenstellung zur eigenen Übersicht – "
                 "keine Steuerberatung. Beträge wurden automatisch erkannt und sollten geprüft werden.</p></body></html>")
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(buf)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))
    w.setResolution(300)
    w.setTitle(f"Steuerbelege {year or ''}")
    doc = QTextDocument()
    doc.setHtml("".join(parts))
    doc.setPageSize(QSizeF(w.width(), w.height()))
    doc.print_(w)
    del w
    buf.close()
    return bytes(buf.data())


# ------------------------------------------------------------------ Amazon-Bestellbericht (CSV)
def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9äöü]", "", h.lower())


def _find_col(headers: list[str], *needles: str) -> int | None:
    norm = [_norm(h) for h in headers]
    for n in needles:
        for i, h in enumerate(norm):
            if n in h:
                return i
    return None


def _parse_date(s: str) -> str:
    s = s.strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d.%m.%y"):
        head = s.split()[0] if s else ""
        head = head.split("T")[0]
        try:
            return datetime.strptime(head, fmt).date().isoformat()
        except ValueError:
            continue
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def parse_amazon_csv(path: Path) -> list[dict]:
    """Liest Bestellberichte von Amazon Business (DE/EN) und den Datenexport von Amazon.de.

    Spalten werden über ihre Namen erkannt; mehrere Zeilen pro Bestellung (eine je Artikel)
    werden zusammengefasst.
    """
    from .suggest import parse_money
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    delim = ";" if sample.count(";") > sample.count(",") else ("\t" if sample.count("\t") > sample.count(",") else ",")
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    headers = rows[0]
    c_id = _find_col(headers, "bestellnummer", "orderid", "bestellid", "bestellungsid")
    c_date = _find_col(headers, "bestelldatum", "orderdate", "datum", "date")
    c_total = _find_col(headers, "bestellsumme", "bestellungssummebrutto", "gesamtbetragderbestellung",
                        "ordertotal", "totalowed", "gesamtsumme", "bestellungsgesamt")
    c_item = _find_col(headers, "artikelzwischensumme", "artikelsumme", "itemtotal", "itemsubtotal",
                       "zwischensumme", "betrag", "preis", "price")
    c_title = _find_col(headers, "titel", "title", "productname", "artikelbezeichnung", "produktname", "artikel")
    c_account = _find_col(headers, "kontogruppe", "accountgroup", "konto", "käufername", "buyername")
    if c_id is None:
        raise ValueError("Keine Spalte mit Bestellnummer gefunden. Bitte einen Bestellbericht als CSV exportieren.")
    orders: dict[str, dict] = {}
    for r in rows[1:]:
        if c_id >= len(r):
            continue
        m = re.search(r"\d{3}-\d{7}-\d{7}", r[c_id])
        if not m:
            continue
        oid = m.group(0)
        o = orders.setdefault(oid, {"order_no": oid, "order_date": "", "amount": None, "items": [],
                                    "account": "", "_item_sum": 0.0})

        def cell(c):
            return r[c].strip() if c is not None and c < len(r) else ""
        if not o["order_date"]:
            o["order_date"] = _parse_date(cell(c_date))
        if c_total is not None:
            v = parse_money(re.sub(r"[^\d.,\-]", "", cell(c_total)))
            if v is not None:
                o["amount"] = max(o["amount"] or 0, v)
        if c_item is not None:
            v = parse_money(re.sub(r"[^\d.,\-]", "", cell(c_item)))
            if v is not None:
                o["_item_sum"] += v
        t = cell(c_title)
        if t and t not in o["items"]:
            o["items"].append(t)
        if not o["account"]:
            o["account"] = cell(c_account)
    out = []
    for o in orders.values():
        if o["amount"] is None and o["_item_sum"]:
            o["amount"] = round(o["_item_sum"], 2)
        o["items"] = " | ".join(o["items"])[:500]
        o.pop("_item_sum")
        out.append(o)
    return out


def amazon_order_url(order_no: str) -> str:
    return f"https://www.amazon.de/gp/your-account/order-details?orderID={order_no}"
