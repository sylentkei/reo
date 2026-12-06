"""Auswertungen für die Seite „Überblick“: wiederkehrende Rechnungen, Garantie-Kandidaten, Jahresrückblick."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

BILL_TYPES = ("Rechnung", "Quittung", "Lohnabrechnung", "Kontoauszug")
RHYTHMS = (  # (Name, min, max Tage Abstand, Kulanz in Tagen)
    ("monatlich", 20, 40, 12),
    ("alle 2 Monate", 50, 70, 15),
    ("vierteljährlich", 75, 105, 20),
    ("halbjährlich", 160, 200, 25),
    ("jährlich", 330, 400, 35),
)


@dataclass
class Recurring:
    company: str
    rhythm: str
    avg_amount: float | None
    last: str
    next_due: str
    status: str          # fehlt | bald | ok
    count: int
    last_id: int | None


def _d(iso: str) -> date | None:
    try:
        return date.fromisoformat(iso[:10])
    except (ValueError, TypeError):
        return None


def _similar(a, b) -> bool:
    x, y = a.eur()[0], b.eur()[0]
    return x is not None and y is not None and max(x, y) > 0 and min(x, y) / max(x, y) >= 0.8


def recurring(docs, today: date | None = None) -> list[Recurring]:
    """Firmen mit regelmäßigen Rechnungen erkennen und melden, wenn die nächste ausbleibt."""
    today = today or date.today()
    groups = defaultdict(list)
    for d in docs:
        if d.direction == "out" or not d.company or d.doctype not in BILL_TYPES or d.company.lower() == "amazon":
            continue
        dt = _d(d.doc_date)
        if dt:
            groups[d.company.strip().lower()].append((dt, d))
    out = []
    for _, items in groups.items():
        items.sort(key=lambda x: x[0])
        # gleicher Tag zählt einmal
        uniq = []
        for dt, d in items:
            if not uniq or (dt - uniq[-1][0]).days > 3:
                uniq.append((dt, d))
        if len(uniq) < 2:
            continue
        gaps = [(b[0] - a[0]).days for a, b in zip(uniq, uniq[1:])]
        g = median(gaps)
        for name, lo, hi, grace in RHYTHMS:
            if lo <= g <= hi:
                regular = sum(1 for x in gaps if lo * 0.8 <= x <= hi * 1.15) / len(gaps)
                need = 2 if name == "jährlich" else 3
                if len(uniq) == 2 and not _similar(uniq[0][1], uniq[1][1]):
                    break   # nur zwei Rechnungen mit ganz anderem Betrag: eher Zufall als Abo
                if len(uniq) >= need and regular >= 0.7:
                    last_dt, last_doc = uniq[-1]
                    nxt = last_dt + timedelta(days=round(g))
                    if today > nxt + timedelta(days=grace):
                        status = "fehlt"
                    elif today >= nxt - timedelta(days=3):
                        status = "bald"
                    else:
                        status = "ok"
                    # sehr alte Reihen (z.B. Vertrag gekündigt) nicht mehr anmahnen
                    if (today - nxt).days > max(120, 3 * g):
                        status = "beendet?"
                    amounts = [x[1].eur()[0] for x in uniq[-6:] if x[1].eur()[0] is not None]
                    out.append(Recurring(last_doc.company, name, round(sum(amounts) / len(amounts), 2)
                                         if amounts else None, last_dt.isoformat(), nxt.isoformat(), status,
                                         len(uniq), last_doc.id))
                break
    order = {"fehlt": 0, "bald": 1, "ok": 2, "beendet?": 3}
    out.sort(key=lambda r: (order[r.status], r.next_due))
    return out


# ------------------------------------------------------------------ Garantie
WARRANTY_SHOPS = re.compile(r"amazon|media ?markt|saturn|cyberport|notebooksbilliger|alternate|conrad|otto|"
                            r"apple|samsung|lenovo|dell|caseking|mindfactory|galaxus|euronics|expert|ikea|"
                            r"dji|bauhaus|obi|hornbach|toom|thomann|reichelt|bambu|idealo|ebay", re.I)


def warranty_candidates(docs, today: date | None = None) -> list:
    """Käufe der letzten 2 Jahre bei typischen Händlern, für die noch keine Garantie eingetragen ist."""
    today = today or date.today()
    since = (today - timedelta(days=730)).isoformat()
    out = []
    for d in docs:
        if d.direction == "out" or d.warranty_until or d.doc_date < since:
            continue
        if d.doctype not in ("Rechnung", "Quittung") or (d.eur()[0] or 0) < 25:
            continue
        if WARRANTY_SHOPS.search(f"{d.company} {d.notes}"):
            out.append(d)
    return sorted(out, key=lambda d: d.doc_date, reverse=True)


# ------------------------------------------------------------------ Jahresrückblick
@dataclass
class Review:
    year: int
    exp_month: list[float]
    inc_month: list[float]
    expenses: float
    income: float
    count: int
    top_companies: list[tuple[str, float, int]]
    top_categories: list[tuple[str, float]]
    biggest: object | None
    busiest_month: int | None


def review(docs, year: int, tax_enabled: bool = True) -> Review:
    from . import tax
    exp, inc = [0.0] * 12, [0.0] * 12
    comp = defaultdict(lambda: [0.0, 0])
    cats = defaultdict(float)
    biggest = None
    count = 0
    for d in docs:
        if d.direction == "out":
            if d.paid_date[:4] == str(year):
                inc[int(d.paid_date[5:7]) - 1] += d.eur()[0] or 0
            continue
        if d.doc_date[:4] != str(year) or d.doctype not in ("Rechnung", "Quittung", "Gutschrift"):
            continue
        g = d.eur()[0]
        if g is None:
            continue
        g = -g if d.doctype == "Gutschrift" else g
        count += 1
        exp[int(d.doc_date[5:7]) - 1] += g
        c = comp[d.company or "Unbekannt"]
        c[0] += g
        c[1] += 1
        if tax_enabled and d.tax_category:
            cats[tax.short_label(d.tax_category)] += g
        if biggest is None or g > (biggest.eur()[0] or 0):
            biggest = d
    top = sorted(((k, round(v[0], 2), v[1]) for k, v in comp.items()), key=lambda x: -x[1])[:6]
    topc = sorted(((k, round(v, 2)) for k, v in cats.items()), key=lambda x: -x[1])[:6]
    busiest = max(range(12), key=lambda i: exp[i]) if any(exp) else None
    return Review(year, [round(x, 2) for x in exp], [round(x, 2) for x in inc], round(sum(exp), 2),
                  round(sum(inc), 2), count, top, topc, biggest, busiest)
