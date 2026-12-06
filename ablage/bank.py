"""Kontoauszug abgleichen (Zusatzfunktion): CSV aus dem Online-Banking lesen und mit den Belegen vergleichen.

* Zahlungseingänge  -> offene Kundenrechnungen (Betrag gleich, Rechnungsnummer/Kunde im Verwendungszweck)
* Abbuchungen       -> vorhandene Belege (Betrag gleich, Datum passt)  – der Rest „ohne Beleg“

Erkennt die üblichen deutschen Exporte (Sparkasse, Volksbank, ING, DKB, comdirect, Postbank, N26 …) an den
Spaltennamen. Alles bleibt lokal.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

COLS = {
    "date": ("buchungstag", "buchungsdatum", "buchung", "datum", "booking date", "date", "valutadatum",
             "wertstellung", "valuta"),
    "amount": ("betrag", "betrag (€)", "betrag (eur)", "betrag in eur", "umsatz", "umsatz in eur", "amount",
               "amount (eur)", "betrag eur"),
    "name": ("beguenstigter/zahlungspflichtiger", "begünstigter/zahlungspflichtiger", "name zahlungsbeteiligter",
             "zahlungsempfänger*in", "zahlungspflichtige*r", "auftraggeber / begünstigter", "auftraggeber/begünstigter",
             "auftraggeber/empfänger", "auftraggeber / empfänger", "empfänger", "zahlungsempfänger", "payee",
             "partner name", "name", "gegenkonto name", "auftraggeber"),
    "purpose": ("verwendungszweck", "vorgang/verwendungszweck", "beschreibung", "payment reference", "reference",
                "buchungsdetails", "text"),
    "sign": ("soll/haben", "s/h"),
}


@dataclass
class Tx:
    day: str                 # YYYY-MM-DD
    amount: float            # + Eingang, − Abbuchung
    name: str = ""
    purpose: str = ""
    line: int = 0


@dataclass
class Match:
    tx: Tx
    doc: object
    sure: bool
    why: str = ""


@dataclass
class Result:
    txs: list[Tx] = field(default_factory=list)
    paid: list[Match] = field(default_factory=list)        # Eingang -> offene Kundenrechnung
    covered: list[Match] = field(default_factory=list)     # Abbuchung -> Beleg vorhanden
    missing: list[Tx] = field(default_factory=list)        # Abbuchung ohne Beleg
    unknown_in: list[Tx] = field(default_factory=list)     # Eingang ohne passende Rechnung


def parse_amount(s: str) -> float | None:
    s = (s or "").strip().replace("€", "").replace("EUR", "").replace(" ", "").replace(" ", "")
    if not s:
        return None
    neg = s.startswith("-") or s.endswith("-")
    s = s.strip("+-")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def parse_date(s: str) -> str:
    s = (s or "").strip()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", (h or "").strip().strip('"').lower())


def _col(header: list[str], kind: str) -> int | None:
    names = [_norm(h) for h in header]
    for cand in COLS[kind]:
        if cand in names:
            return names.index(cand)
    for i, h in enumerate(names):          # Teiltreffer, z.B. „Betrag (EUR)“ mit anderer Schreibweise
        if any(h.startswith(c) for c in COLS[kind] if len(c) > 4):
            return i
    return None


def read_csv(path: Path) -> list[Tx]:
    text = _decode(Path(path).read_bytes())
    lines = text.splitlines()
    # Kopfzeile suchen (viele Banken schreiben erst Kontoinfos darüber)
    head_i, delim = None, ";"
    for i, ln in enumerate(lines[:40]):
        low = ln.lower()
        if any(k in low for k in ("betrag", "amount", "umsatz")) and any(k in low for k in ("datum", "date", "buchung")):
            head_i = i
            delim = max((";", ",", "\t"), key=ln.count)
            break
    if head_i is None:
        raise ValueError("Keine Umsatz-Tabelle gefunden (Spalten „Datum“ und „Betrag“ fehlen).")
    rows = list(csv.reader(io.StringIO("\n".join(lines[head_i:])), delimiter=delim))
    header = rows[0]
    c_date, c_amt = _col(header, "date"), _col(header, "amount")
    c_purp, c_sign = _col(header, "purpose"), _col(header, "sign")
    # mehrere Namensspalten möglich (z.B. DKB: Zahlungspflichtige*r und Zahlungsempfänger*in) -> zusammen
    c_names = [i for i, h in enumerate(header) if _norm(h) in COLS["name"]]
    if not c_names and _col(header, "name") is not None:
        c_names = [_col(header, "name")]
    if c_date is None or c_amt is None:
        raise ValueError("Spalten „Datum“ und „Betrag“ nicht gefunden.")
    out = []
    for n, r in enumerate(rows[1:], start=head_i + 2):
        if len(r) <= max(c_date, c_amt):
            continue
        day, amt = parse_date(r[c_date]), parse_amount(r[c_amt])
        if not day or amt is None:
            continue
        if c_sign is not None and len(r) > c_sign and r[c_sign].strip().upper().startswith("S") and amt > 0:
            amt = -amt
        get = lambda c: r[c].strip() if c is not None and len(r) > c else ""  # noqa: E731
        name = " / ".join(x for x in (get(c) for c in c_names) if x)
        out.append(Tx(day, round(amt, 2), name, re.sub(r"\s+", " ", get(c_purp)), n))
    return out


def _words(s: str) -> set[str]:
    stop = {"gmbh", "und", "der", "die", "das", "mbh", "e.v.", "ev", "co", "kg", "ag", "ug", "se", "von", "für"}
    return {w for w in re.findall(r"[a-zäöüß0-9]{3,}", (s or "").lower()) if w not in stop}


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def _no_in(d, hay: str) -> bool:
    no = (d.invoice_no or "").lower()
    return len(no) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(no)}(?![a-z0-9])", hay) is not None


def _same(a: float | None, b: float) -> bool:
    return a is not None and abs(a - b) < 0.01


def _foreign_open(d) -> bool:
    """Fremdwährung ohne bekannten Euro-Betrag: Betrag kann nicht verglichen werden."""
    return (d.currency or "EUR") != "EUR" and d.eur()[0] is None


def match(txs: list[Tx], docs: list) -> Result:
    res = Result(txs=txs)
    open_out = [d for d in docs if d.direction == "out" and not d.paid_date and d.amount is not None]
    ins = [d for d in docs if d.direction != "out" and d.doc_date and d.amount is not None]
    used: set[int] = set()
    for tx in sorted(txs, key=lambda t: t.day):
        hay = f"{tx.name} {tx.purpose}".lower()
        if tx.amount > 0:
            scored = []
            for d in open_out:
                if d.id in used:
                    continue
                same = _same(d.eur()[0], tx.amount)
                by_no = _no_in(d, hay)
                if not (same or by_no):
                    continue
                score, why = 0, []
                if by_no:
                    score += 3
                    why.append("Rechnungsnr.")
                if _words(d.company) & _words(hay):
                    score += 2
                    why.append("Kunde")
                if same:
                    score += 1
                elif _foreign_open(d):
                    why.append(f"{d.currency} → €")
                else:
                    score -= 2
                    why.append("Betrag abweichend")
                scored.append((score, same, d, why))
            scored.sort(key=lambda x: (-x[0], not x[1]))
            if scored and (scored[0][0] >= 3 or (scored[0][1] and len(scored) == 1)):
                sc, same, d, why = scored[0]
                used.add(d.id)
                ok = sc >= 3 and (same or _foreign_open(d))
                res.paid.append(Match(tx, d, sure=ok, why=" + ".join(why) or "nur Betrag"))
            else:
                res.unknown_in.append(tx)
        elif tx.amount < 0:
            amt = -tx.amount
            cands = []
            for d in ins:
                if d.id in used:
                    continue
                gap = _days(tx.day, d.doc_date)
                by_no = _no_in(d, hay)
                same = _same(d.eur()[0], amt)
                if by_no and -10 <= gap <= 150:
                    cands.append((5 - abs(gap) / 100, d, "Rechnungsnr. im Verwendungszweck"))
                elif same and -10 <= gap <= 75:
                    bonus = 2 if _words(d.company) & _words(hay) else 0
                    cands.append((bonus - abs(gap) / 100, d, "Betrag" + (" + Firma" if bonus else "")))
            if cands:
                cands.sort(key=lambda x: -x[0])
                sc, d, why = cands[0]
                used.add(d.id)
                res.covered.append(Match(tx, d, sure=sc > 1, why=why))
            else:
                res.missing.append(tx)
    return res
