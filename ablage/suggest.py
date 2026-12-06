"""Vorschläge aus dem erkannten Text – ohne KI, komplett offline.

Erkennt Dokumentart, Firma, Datum, Beträge (brutto/netto/MwSt, rechnet Fehlendes aus),
Währung, Rechnungs- und Amazon-Bestellnummer. Was der Nutzer beim Ablegen bestätigt,
wird gelernt (Tabelle ``learned``) und hat beim nächsten Dokument derselben Firma Vorrang.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path

from .db import Database, Doc

SUGGEST_VERSION = 5  # erhöhen, wenn sich die Erkennung ändert -> Eingang wird neu ausgewertet

INVOICE_TYPES = {"Rechnung", "Quittung", "Gutschrift", "Mahnung"}
ALL_TYPES = ["Rechnung", "Quittung", "Gutschrift", "Mahnung", "Lohnsteuerbescheinigung", "Lohnabrechnung",
             "Steuerbescheid", "Spendenquittung", "Kontoauszug", "Kündigung", "Versicherungsschein", "Arztbrief",
             "Angebot", "Auftragsbestätigung", "Lieferschein", "Vertrag", "Bescheinigung", "Brief", "Dokument"]

# ------------------------------------------------------------------ Dokumentart
_RX = lambda p: re.compile(p, re.I | re.M)  # noqa: E731
RX_RECEIPT = _RX(r"kassenbon|kassenbeleg|tse[\s-]*signatur|tse[\s-]*transaktion|bon[\s-]*nr|^\s*bon\s*:|"
                 r"\bkasse\s*:|barbeleg|quittung|beleg[\s-]*nr")
RX_INVOICE = _RX(r"rechnungs[\s-]*(?:nummer|nr|datum)|rechnungs-/|^\s*rechnung\b|invoice\s*(?:number|no|#|date)|"
                 r"\binvoice\b|tax invoice|rechnungsbetrag|bruttorechnungsbetrag|\brechnung\s*(?:nr|/)")
RX_CREDIT = _RX(r"^\s*gutschrift\b|gutschrifts?[\s-]*(?:nummer|nr)|rechnungskorrektur|stornorechnung|credit note")
RX_OFFER = _RX(r"angebots?[\s-]*(?:nummer|nr|datum)|^\s*angebot\b|unser angebot|kostenvoranschlag")
TYPE_RULES: list[tuple[str, re.Pattern]] = [
    ("Mahnung", _RX(r"\bmahnung\b|zahlungserinnerung")),
    ("Gutschrift", RX_CREDIT),
    ("Lohnsteuerbescheinigung", _RX(r"lohnsteuerbescheinigung")),
    ("Lohnabrechnung", _RX(r"lohnabrechnung|gehaltsabrechnung|entgeltabrechnung|verdienstabrechnung")),
    ("Steuerbescheid", _RX(r"steuerbescheid|einkommensteuerbescheid")),
    ("Spendenquittung", _RX(r"zuwendungsbestätigung|spendenbescheinigung|spendenquittung")),
    ("Kontoauszug", _RX(r"kontoauszug")),
    ("Quittung", RX_RECEIPT),
    ("Rechnung", RX_INVOICE),
    ("Kündigung", _RX(r"kündigungsbestätigung|^\s*kündigung\b|hiermit kündige")),
    ("Versicherungsschein", _RX(r"versicherungsschein|versicherungspolice")),
    ("Arztbrief", _RX(r"arztbrief|befundbericht|\bdiagnose\b")),
    ("Angebot", RX_OFFER),
    ("Auftragsbestätigung", _RX(r"auftragsbestätigung|bestellbestätigung|order confirmation")),
    ("Lieferschein", _RX(r"lieferschein")),
    ("Vertrag", _RX(r"\bvertrag\b|vertragsnummer|vereinbarung")),
    ("Bescheinigung", _RX(r"bescheinigung|nachweis")),
    ("Brief", _RX(r"sehr geehrte|mit freundlichen grüßen")),
]

# ------------------------------------------------------------------ Firma
LEGAL_FORMS = (r"GmbH\s*&\s*Co\.?\s*KGaA|GmbH\s*&\s*Co\.?\s*KG|B\.V\.\s*&\s*Co\.?\s*KG|gGmbH|GmbH|AG|KGaA|KG|OHG"
               r"|UG(?:\s*\(haftungsbeschränkt\))?|SE|e\.\s?V\.|eG|e\.\s?K\.|Inc\.?|Ltd\.?|Limited|LLC|Corp\.?"
               r"|S\.à\s?r\.l\.|S\.a\.?\s?r\.l\.|S\.A\.R\.L\.?|B\.V\.|N\.V\.|S\.A\.|S\.p\.A\.|S\.L\.|plc|s\.\s?r\.\s?o\."
               r"|a\.\s?s\.|S\.R\.L\.?|SRL|Sp\.\s?z\s?o\.\s?o\.|ApS|GesmbH")
RE_LEGAL = re.compile(rf"([A-Za-zÄÖÜäöü0-9][\w&.\-+' ]{{0,48}}?)\s*,?\s+({LEGAL_FORMS})(?=[\s,.;)|*]|$)")
TLDS = r"de|com|at|ch|eu|net|org|io|shop|ro|cz|ie|nl|fr|it|es|pl|be|dk|se|co\.uk|uk|info|biz|store|app"
RE_DOMAIN = re.compile(rf"(?<![\w.@-])(?:https?://)?(?:www\.)?([a-z0-9][a-z0-9\-]{{1,40}})\.(?:{TLDS})\b|"
                       rf"@(?:[a-z0-9\-]+\.)?([a-z0-9][a-z0-9\-]{{1,40}})\.(?:{TLDS})\b", re.I)
GENERIC_DOMAINS = {"gmail", "googlemail", "gmx", "web", "outlook", "hotmail", "yahoo", "icloud", "posteo", "mailbox",
                   "freenet", "aol", "live", "protonmail", "proton", "t-online", "elster", "paypal", "google",
                   "facebook", "instagram", "linkedin", "twitter", "xing", "youtube", "bzst", "sparkasse", "stripe",
                   "klarna", "apple", "tcpdf", "mzp", "gov", "europa", "bundesfinanzministerium", "visa",
                   "mastercard", "office", "mail", "service", "info", "support"}
RX_SUPPLIER = _RX(r"^\s*(?:supplier|lieferant|verkäufer|seller|sold by|verkauft von|rechnungssteller|vendor"
                  r"|leistungserbringer|from|absender)\s*:?\s*(.*)$")
RX_CUSTOMER = _RX(r"^\s*(?:customer|kunde|rechnungsadresse|lieferadresse|versandadresse|bill(?:ed)? to|ship to"
                  r"|rechnungsempfänger|empfänger|invoice to|sold to|delivery address)\b")

# ------------------------------------------------------------------ Datum
MONTHS = {"januar": 1, "jan": 1, "january": 1, "jänner": 1, "februar": 2, "feb": 2, "february": 2, "märz": 3,
          "maerz": 3, "mär": 3, "march": 3, "mar": 3, "april": 4, "apr": 4, "mai": 5, "may": 5, "juni": 6,
          "jun": 6, "june": 6, "juli": 7, "jul": 7, "july": 7, "august": 8, "aug": 8, "september": 9, "sep": 9,
          "sept": 9, "oktober": 10, "okt": 10, "october": 10, "oct": 10, "november": 11, "nov": 11,
          "dezember": 12, "dez": 12, "december": 12, "dec": 12}
RE_DATE_DE = re.compile(r"(?<!\d)(\d{1,2})\s?\.\s?(\d{1,2})\s?\.\s?(\d{4}|\d{2})(?!\d)")
RE_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})")
RE_DATE_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
RE_DATE_WORD = re.compile(r"\b(\d{1,2})\.?\s+([A-Za-zÄäÖöÜü]{3,10})\.?,?\s+(\d{4})\b")
RE_DATE_US = re.compile(r"\b([A-Za-zÄäÖöÜü]{3,10})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
DATE_STRONG = ("rechnungsdatum", "invoice date", "date of issue", "issue date", "belegdatum", "ausstellungsdatum",
               "ausgestellt am", "datum der rechnung", "rechnungs-/lieferdatum", "leistungsdatum")
DATE_MEDIUM = ("datum", "date", "ausgestellt")
DATE_WEAK = ("vom", "am ")
DATE_BAD = ("geburt", "fällig", "faellig", "due", "bis zum", "gültig bis", "zahlbar bis", "umtausch", "kundennummer",
            "lieferzeitraum", "leistungszeitraum", "valid", "mitglied seit", "tse")

# ------------------------------------------------------------------ Beträge
RE_MONEY = re.compile(r"(?<![\d.,])(-?\d{1,3}(?:[.\s']\d{3})+,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})+\.\d{2}"
                      r"|-?\d+\.\d{2})(?![\d%])")
TOTAL_KEYS = ["zahlbetrag", "zu zahlen", "zahlungsbetrag", "bruttorechnungsbetrag", "rechnungsbetrag", "gesamtbetrag",
              "gesamtsumme", "endbetrag", "rechnungssumme", "amount due", "total amount", "grand total", "total due",
              "gesamtpreis", "summe brutto", "bruttobetrag", "total", "gesamt", "summe", "brutto", "betrag"]
TOTAL_EXCLUDE = ("netto", "zwischensumme", "subtotal", "sub-total", "excluding", "excl", "exkl", "ohne", "ust-id",
                 "teilbetrag", "versand", "rabatt", "discount", "artikel gesamt", "anzahl", "positionen", "mwst",
                 "umsatzsteuer", "vat", "tax", "erhalten", "gegeben", "rückgeld")
NET_KEYS = ["nettobetrag", "summe netto", "gesamt netto", "netto gesamt", "total excluding tax", "excluding tax",
            "total excl", "zwischensumme netto", "zwischensumme (ohne", "warenwert netto", "netto", "subtotal"]
VAT_KEYS = ["umsatzsteuer", "mehrwertsteuer", "mwst", "ust", "vat", "tax"]
VAT_EXCLUDE = ("ust-id", "ust.-id", "ustid", "ust-idnr", "identifikation", "steuernummer", "st.-nr", "steuer-nr",
               "vat number", "vat no", "vat reg", "vat id", "tax id", "excluding", "excl", "ohne", "tax document",
               "vat:", "steuer-id")
RE_RATE = re.compile(r"(?<![\d,.])(19|7|16|5|20|21|10|0)(?:[.,]0+)?\s?%")
RX_NO_VAT = _RX(r"§\s?19\s?ustg|kleinunternehmer|reverse[\s-]?charge|steuerschuldnerschaft des leistungsempf|"
                r"nicht steuerbar|umsatzsteuerbefreit|steuerfreie? (?:innergemeinschaftliche|ausfuhr)")

RE_INVOICE_NO = re.compile(
    r"(?:rechnungs?|invoice|beleg|document|dokument|gutschrift|receipt|quittungs?)[\w\s/.\-]{0,26}?"
    r"(?:nummer|nr|no|number|#)\.?\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,30}(?: \d{3,8}){0,4})"
    r"|^\s*bon\s*:?\s*(?:nr\.?\s*)?(\d{2,})", re.I | re.M)
RE_AMAZON_ORDER = re.compile(r"\b(\d{3}-\d{7}-\d{7})\b")
RE_SELLER = re.compile(r"verkauft\s+von\s*:?\s*([^\n,]{2,60})", re.I)


def parse_money(s: str) -> float | None:
    s = s.replace(" ", "").replace("'", "").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


CURRENCY_SIGN = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF"}


def fmt_money(v: float | None, currency: str = "EUR") -> str:
    if v is None:
        return ""
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {CURRENCY_SIGN.get(currency or 'EUR', currency)}"


# ------------------------------------------------------------------ Art
def guess_doctype(text: str) -> str:
    head = text[:3000]
    for area in (head, text):
        for name, rx in TYPE_RULES:
            if rx.search(area):
                return name
    if re.search(r"rechnung|invoice", text, re.I):
        return "Rechnung"
    return "Dokument"


# ------------------------------------------------------------------ Firma
def short_company(name: str) -> str:
    """'Telekom Deutschland GmbH' -> 'Telekom Deutschland'."""
    # Überschrift in derselben Zeile wie der Firmenname („Studio Komet RECHNUNG“)
    name = re.sub(r"\s+(?:RECHNUNG|INVOICE|QUITTUNG|GUTSCHRIFT|ANGEBOT|MAHNUNG)\s*$", "", name.strip())
    # Rechtsform nur als eigenes Wort abschneiden („Papierboot Verlag“ bleibt, nicht „Verl“ + AG)
    name = re.sub(rf"(?:\s*,\s*|\s+)({LEGAL_FORMS})\s*$", "", name.strip(), flags=re.I)
    name = re.sub(r"^(firma|fa\.|von|from|sc|the)\s+", "", name, flags=re.I)
    return name.strip(" -,.;:*|")


def _customer_lines(lines: list[str]) -> set[int]:
    """Zeilen im Empfänger-/Kundenblock (dort steht nicht der Absender)."""
    out: set[int] = set()
    for i, line in enumerate(lines):
        if RX_CUSTOMER.search(line):
            out.update(range(i, min(i + 6, len(lines))))
    return out


def _domain_display(dom: str, text: str) -> str:
    for m in re.finditer(re.escape(dom), text, re.I):
        s = m.group(0)
        if any(c.isupper() for c in s):
            return s
    return dom.capitalize() if len(dom) > 3 else dom.upper()


def _fuzzy_in(word: str, hay: str) -> bool:
    """word kommt in hay vor – exakt oder mit höchstens einem fehlenden/falschen Zeichen (OCR, Bildrand)."""
    if word in hay:
        return True
    if len(word) < 6:
        return False
    for i in range(len(word)):            # ein Zeichen fehlt
        if word[:i] + word[i + 1:] in hay:
            return True
    n = len(word)
    for j in range(0, max(0, len(hay) - n) + 1):   # ein Zeichen falsch
        if sum(a != b for a, b in zip(word, hay[j:j + n])) <= 1 and len(hay[j:j + n]) == n:
            return True
    return False


_RX_SENDER_SPLIT = re.compile(r"\s*[·•|∙▪●/]\s*|\s+[-–—]\s+|\s*,\s+")
_RX_PLZ = re.compile(r"^(?:D[-\s]?)?\d{5}\s+[A-ZÄÖÜ]|^[A-Z]{1,2}-?\d{4,5}\s+[A-ZÄÖÜ]|^\d{4}\s+[A-ZÄÖÜ]")
_RX_SENDER_BAD = re.compile(r"^(?:tel|fon|fax|mobil|e-?mail|www|http|iban|bic|ust|steuer|hrb|amtsgericht|sitz|"
                            r"geschäftsführ|inhaber|bank|seite|page|rechnung|datum|kunden)", re.I)


def sender_line(lines: list[str]) -> tuple[str, int] | None:
    """Absenderzeile im Briefkopf (klein über der Anschrift):
    „Musterfirma · Hauptstraße 5 · 12345 Musterstadt“ -> („Musterfirma“, Zeilennummer)."""
    for i, line in enumerate(lines[:45]):
        s = line.strip().strip("_")
        if not (12 <= len(s) <= 140) or _RX_SENDER_BAD.match(s):
            continue
        parts = [p.strip(" _") for p in _RX_SENDER_SPLIT.split(s) if p.strip(" _")]
        if not (2 <= len(parts) <= 6):
            continue
        plz = next((k for k, p in enumerate(parts) if _RX_PLZ.match(p)), None)
        if plz is None or plz == 0:
            continue
        # Straße mit Hausnummer (oder Postfach) direkt vor der PLZ
        if not re.search(r"[A-Za-zÄÖÜäöüß.]\s*\d+\s*[a-zA-Z]?\b|postfach", parts[plz - 1], re.I):
            continue
        name = " ".join(parts[:plz - 1]) if plz >= 2 else ""
        if not name:                       # „Musterfirma Hauptstraße 5, 12345 Ort“ -> Name vor der Straße
            m = re.match(r"(.+?)\s+\S*(?:str\.|straße|strasse|weg|platz|allee|gasse|ring|damm)\s*\d", parts[0], re.I)
            name = m.group(1) if m else ""
        name = name.strip(" -,.")
        if 2 <= len(name) <= 60 and re.search(r"[A-Za-zÄÖÜäöü]{2}", name) and not re.search(r"\d{3}", name):
            return name, i
    return None


def guess_company(text: str, db: Database | None) -> tuple[str, float]:
    """(Firma, Sicherheit 0..1)."""
    low = text.lower()
    # 1) Gelernte Firmen haben Vorrang
    if db is not None:
        best, best_score = "", 0.0
        for row in db.learned():
            key = row["key"]
            if len(key) < 3:
                continue
            n = len(re.findall(rf"(?<!\w){re.escape(key)}(?!\w)", low))
            if n:
                score = n + (2 if low.find(key) < 1500 else 0) + min(row["count"], 5) * 0.3
                if score > best_score:
                    best, best_score = row["company"], score
        if best:
            return best, min(1.0, 0.6 + best_score / 10)
    # 2) Spezialfälle
    if "amazon" in low and ("bestellnummer" in low or "amazon eu" in low or "amazon.de" in low
                            or RE_AMAZON_ORDER.search(text)):
        return "Amazon", 0.9

    lines = text.splitlines()
    skip = _customer_lines(lines)
    cands: dict[str, float] = {}
    display: dict[str, str] = {}

    def add(name: str, score: float):
        name = short_company(name)
        key = re.sub(r"[^a-z0-9äöü]", "", name.lower())
        if len(key) < 2 or key in ("die", "der", "und", "the", "co", "page", "seite"):
            return
        cands[key] = cands.get(key, 0) + score
        display.setdefault(key, name)

    pos = 0
    for i, line in enumerate(lines):
        head = pos < 1500
        pos += len(line) + 1
        if i in skip:
            continue
        # "Supplier: X" / "Verkäufer:" -> X oder nächste Zeile
        m = RX_SUPPLIER.match(line)
        if m:
            nxt = m.group(1).strip() or next((ln.strip() for ln in lines[i + 1:i + 3] if ln.strip()), "")
            if nxt:
                add(nxt, 4)
        for m in RE_LEGAL.finditer(line):
            words = m.group(1).split()
            name = " ".join(words[-4:])
            add(name, 1 + (2 if head else 0))
    # Absenderzeile über der Anschrift („Musterfirma · Hauptstr. 5 · 12345 Ort“) nennt den Absender direkt
    sl = sender_line(lines)
    if sl and sl[1] not in skip:
        add(sl[0], 5)
    # Logo / Schriftzug ganz oben (bei PDFs aus dem Logo-Bild gelesen, siehe extract.logo_text)
    top_line = next((ln for i, ln in enumerate(lines[:3]) if ln.strip() and i not in skip), "")
    tl = top_line.strip()
    if (2 <= len(tl) <= 32 and len(tl.split()) <= 3 and re.fullmatch(r"[\w&.\-+' ]+", tl)
            and re.search(r"[^\W\d_]{3}", tl) and not RE_DATE_DE.search(tl)
            and not re.match(r"(rechnung|invoice|quittung|kassenbon|beleg|gutschrift|angebot|mahnung|seite|page|"
                             r"lieferschein|auftragsbest|kunde|datum|tel|fax|www)\b", tl, re.I)):
        tkey = re.sub(r"[^a-z0-9äöü]", "", short_company(tl).lower())
        hit = next((k for k in cands if k.startswith(tkey) or tkey.startswith(k)), None)
        if hit and len(tkey) >= 3:
            cands[hit] += 2
        else:
            add(tl, 1.5)
    # Domains / E-Mail-Adressen (Marke) – verstärken Rechtsform-Kandidaten mit gleichem ersten Wort
    for m in RE_DOMAIN.finditer(text):
        dom = (m.group(1) or m.group(2) or "").lower()
        if not dom or dom in GENERIC_DOMAINS or dom.isdigit():
            continue
        dkey = dom.replace("-", "")
        hit = next((k for k in cands if k.startswith(dkey) or
                    re.sub(r"[^a-z0-9]", "", display[k].split()[0].lower()) == dkey), None)
        is_mail = m.group(2) is not None
        score = (0.8 if is_mail else 1.6) + (1.0 if m.start() < 1500 else 0)
        # Website als eigene Zeile im Briefkopf (z.B. "SoftwareKing24.com") = Marke
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        if not is_mail and text[line_start:line_end if line_end >= 0 else None].strip() == m.group(0).strip():
            score += 3
        if not is_mail and re.search(r"ist ein angebot (?:der|von)", text[m.end():m.end() + 40], re.I):
            score += 4
        # Marke steht ganz oben im Briefkopf und passt zur Website ("MediaMarkt Mannheim" + mediamarkt.de)
        # -> Marke statt Konzerngesellschaft ("Media-Saturn Deutschland GmbH")
        # (auch bei E-Mail-Adressen; bei Fotos ist der Rand oft angeschnitten: „EDIA MARKT“ -> 1 Zeichen Toleranz)
        if len(dkey) >= 5 and _fuzzy_in(dkey, re.sub(r"[^a-z0-9]", "", top_line.lower())):
            score += 2 if not is_mail else 2.6
        if hit:
            cands[hit] += score
            first = display[hit].split()[0]
            if re.sub(r"[^a-z0-9]", "", first.lower()) == dkey and len(display[hit].split()) > 1:
                display[hit] = first  # "Telekom Deutschland" + telekom.de -> "Telekom"
        else:
            cands[dkey] = cands.get(dkey, 0) + score
            display.setdefault(dkey, _domain_display(dom, text))
    if cands:
        key, score = max(cands.items(), key=lambda kv: kv[1])
        name = display[key]
        if name.islower():
            name = name[:1].upper() + name[1:]
        return name, min(0.85, 0.3 + score / 10)
    # Notlösung: erste sinnvolle Zeile
    for i, line in enumerate(lines[:8]):
        line = line.strip()
        if i in skip or not (3 <= len(line) <= 40) or "#" in line or RE_DATE_DE.search(line):
            continue
        if re.match(r"(rechnung|invoice|seite|page|tax|beleg|quittung|kassenbon)\b", line, re.I):
            continue
        if re.search(r"[A-Za-zÄÖÜ]{3}", line):
            return short_company(line), 0.15
    return "", 0.0


# ------------------------------------------------------------------ Datum
def _valid_date(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000 if y < 70 else 1900
    try:
        dt = date(y, m, d)
    except ValueError:
        return None
    if dt.year < 1990 or dt > date.today() + timedelta(days=60):
        return None
    return dt


def _dates_in(line: str) -> list[date]:
    out = []
    for m in RE_DATE_DE.finditer(line):
        out.append(_valid_date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
    for m in RE_DATE_ISO.finditer(line):
        out.append(_valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in RE_DATE_SLASH.finditer(line):
        out.append(_valid_date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
    for m in RE_DATE_WORD.finditer(line):
        mon = MONTHS.get(m.group(2).lower().rstrip("."))
        if mon:
            out.append(_valid_date(int(m.group(3)), mon, int(m.group(1))))
    for m in RE_DATE_US.finditer(line):
        mon = MONTHS.get(m.group(1).lower().rstrip("."))
        if mon:
            out.append(_valid_date(int(m.group(3)), mon, int(m.group(2))))
    return [d for d in out if d]


def guess_date(text: str) -> date | None:
    found: list[tuple[float, date]] = []
    lines = text.splitlines()
    for li, line in enumerate(lines):
        low = line.lower()
        dates = _dates_in(line)
        prev = lines[li - 1].lower() if li else ""
        if not dates:
            continue
        score = 0.0
        if any(k in low for k in DATE_STRONG) or (len(prev) < 40 and any(k in prev for k in DATE_STRONG)):
            score += 8
        elif any(k in low for k in DATE_MEDIUM):
            score += 5
        elif any(k in low for k in DATE_WEAK):
            score += 3
        if any(k in low for k in DATE_BAD):
            score -= 6
        for dt in dates:
            found.append((score - li * 0.02, dt))
    if not found:
        return None
    return max(found, key=lambda t: t[0])[1]


# ------------------------------------------------------------------ Beträge
def _has_key(low: str, key: str) -> bool:
    if len(key) <= 6:  # kurze Schlüssel als ganzes Wort
        return re.search(rf"(?<![a-zäöü]){re.escape(key)}(?![a-zäöü])", low) is not None
    return key in low


def _amount_for(text: str, keys: list[str], exclude: tuple[str, ...] = ()) -> float | None:
    lines = text.splitlines()
    for key in keys:
        hits: list[float] = []
        for i, line in enumerate(lines):
            low = line.lower()
            if not _has_key(low, key) or any(x in low for x in exclude if x not in key):
                continue
            nums = [parse_money(m.group(1)) for m in RE_MONEY.finditer(line)]
            nums = [n for n in nums if n is not None]
            if not nums and len(line.strip()) <= 40 and i + 1 < len(lines):
                # Betrag steht in der nächsten Zeile (häufig bei OCR / Tabellen)
                nums = [n for n in (parse_money(m.group(1)) for m in RE_MONEY.finditer(lines[i + 1]))
                        if n is not None]
            if nums:
                hits.append(nums[-1])
        if hits:
            return hits[-1]  # der letzte Treffer ist meist die Endsumme
    return None


def _table_amounts(text: str) -> dict[str, float]:
    """Kleine Steuertabellen wie auf Kassenbons:
         MwSt.% MwSt. Netto Gesamt
         19,00  6,86  36,12 42,98      -> {vat: 6.86, net: 36.12, gross: 42.98}"""
    out: dict[str, float] = {}
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        if RE_MONEY.search(line) or len(line.strip()) > 70:
            continue
        cols = line.lower().split()
        if not (2 <= len(cols) <= 6) or not any(c.startswith(("mwst", "ust", "netto", "brutto", "steuer", "vat"))
                                                  for c in cols):
            continue
        nums = [parse_money(m.group(1)) for m in RE_MONEY.finditer(lines[i + 1])]
        if len(nums) != len(cols) or any(n is None for n in nums):
            continue
        for col, n in zip(cols, nums):
            if "%" in col or col.startswith(("satz", "rate")):
                continue
            if col.startswith(("netto", "net")):
                out["net"] = n
            elif col.startswith(("brutto", "gesamt", "summe", "total")):
                out["gross"] = n
            elif col.startswith(("mwst", "ust", "steuer", "vat", "tax")):
                out["vat"] = n
    return out


def _close(a: float, b: float, tol: float = 0.05) -> bool:
    return abs(a - b) <= tol


def guess_amounts(text: str) -> tuple[float | None, float | None, float | None, float | None, bool]:
    """(brutto, netto, mwst, satz, satz_angenommen)"""
    gross = _amount_for(text, TOTAL_KEYS, TOTAL_EXCLUDE)
    net = _amount_for(text, NET_KEYS, ("brutto", "ust-id"))
    vat = _amount_for(text, VAT_KEYS, VAT_EXCLUDE)
    table = _table_amounts(text)
    if table.get("vat") is not None and (gross is None or "gross" not in table or _close(table["gross"], gross)):
        gross = table.get("gross", gross)
        vat = table["vat"]
        net = table.get("net", net)
    rates = [int(m.group(1)) for m in RE_RATE.finditer(text) if int(m.group(1)) in (19, 7, 16, 5, 20, 21, 10)]
    rate = float(max(set(rates), key=rates.count)) if rates else None
    no_vat = RX_NO_VAT.search(text) is not None
    assumed = False

    if gross is None:
        money = [parse_money(m.group(1)) for m in re.finditer(
            r"(\d[\d.\s]*,\d{2}|\d+\.\d{2})\s?(?:€|eur\b|usd\b)", text, re.I)]
        money = [m for m in money if m is not None]
        if money:
            gross = max(money)
    if gross is None and net is not None and vat is not None and 0 < vat < net:
        gross = round(net + vat, 2)
    if gross is None:
        return None, net, vat, rate, False

    # Unplausibles verwerfen
    if vat is not None and (vat <= 0 or vat >= gross * 0.3):
        vat = None
    if net is not None and (net >= gross or net < gross * 0.6):
        net = None
    if no_vat:
        return gross, gross, 0.0, 0.0, False

    if net is not None and vat is not None and not _close(net + vat, gross):
        # passt nicht zusammen -> MwSt (meist eindeutiger) gewinnt
        net = None
    if vat is not None and net is None:
        net = round(gross - vat, 2)
    elif net is not None and vat is None:
        vat = round(gross - net, 2)
    elif net is None and vat is None:
        if rate is None:
            rate, assumed = 19.0, True  # deutscher Regelsatz angenommen
        net = round(gross / (1 + rate / 100), 2)
        vat = round(gross - net, 2)
    # Satz aus den Beträgen ableiten bzw. prüfen
    if net:
        r = vat / net * 100
        derived = next((float(x) for x in (19, 7, 16, 5, 20, 21, 10, 0) if abs(r - x) < 0.6), None)
        if derived is not None:
            rate = derived
        elif rate is not None and not assumed:
            # gemischte Sätze (z.B. 7 % + 19 %) -> Satz offen lassen
            rate = None
    return gross, net, vat, rate, assumed


def guess_currency(text: str) -> str:
    low = text.lower()
    counts = {
        "EUR": low.count("€") + len(re.findall(r"\beur\b", low)),
        "USD": low.count("$") + len(re.findall(r"\busd\b", low)),
        "GBP": low.count("£") + len(re.findall(r"\bgbp\b", low)),
        "CHF": len(re.findall(r"\bchf\b", low)),
    }
    best = max(counts, key=counts.get)
    return best if counts[best] > counts["EUR"] else "EUR"


def guess_invoice_no(text: str) -> str:
    for m in RE_INVOICE_NO.finditer(text):
        v = (m.group(1) or m.group(2) or "").strip(".:-/ ")
        if not any(c.isdigit() for c in v) or RE_DATE_DE.fullmatch(v):
            continue
        return v
    return ""


# ------------------------------------------------------------------ Gesamtvorschlag
# ------------------------------------------------------------------ Kundenrechnungen (eigene Rechnungen)
RX_DUE = re.compile(r"(?:zahlbar|fällig|faellig|zahlungsziel|zahlungsfrist|überweisen|ueberweisen|due date|payment due|"
                    r"pay by)[^\n]{0,45}?(\d{1,2}\s?\.\s?\d{1,2}\s?\.\s?\d{2,4}|\d{4}-\d{2}-\d{2})", re.I)
RX_DUE_DAYS = re.compile(r"(?:innerhalb|binnen)\s+(?:von\s+)?(\d{1,3})\s+tag|(\d{1,3})\s+tage\s+(?:netto|ohne\s+abzug|nach)"
                         r"|within\s+(\d{1,3})\s+days|net\s+(\d{1,3})", re.I)
RX_ISSUER_HINT = re.compile(r"iban|bic|ust-?id|steuer-?nr|steuernummer|inhaber|geschäftsführ|bankverbindung|www\.|@|"
                            r"tel\.|telefon|handelsregister|amtsgericht", re.I)
RX_STREET = re.compile(r"(str\.|straße|strasse|weg|platz|allee|gasse|ring|damm|ufer)\s*\d|\b\d{5}\s+[A-ZÄÖÜ]", re.I)


def own_names(settings) -> list[str]:
    return [n.strip().lower() for n in (getattr(settings, "own_names", "") or "").split(",") if len(n.strip()) >= 3]


RX_TITLE_LINE = re.compile(r"^\s*(rechnung|invoice|quittung|beleg|gutschrift|proforma)", re.I)
RX_HOUSE_NO = re.compile(r"^(?:[A-Za-zÄÖÜäöüß.\-]+\s){0,3}[A-Za-zÄÖÜäöüß.\-]+\s+\d{1,4}\s?[a-zA-Z]?(?:\s?[-/]\s?\d{1,4})?$")


def is_own_invoice(text: str, settings) -> bool:
    """Eigene Rechnung, wenn ein eigener Name als Absender auftaucht: ganz oben im Briefkopf (erste Zeile)
    oder in der Absender-Fußzeile mit IBAN/USt-ID/E-Mail … – nicht, wenn er nur im Empfängerblock steht
    (der kann auch ohne „Rechnungsempfänger:“ direkt unter dem Lieferanten stehen)."""
    names = own_names(settings)
    if not names:
        return False
    lines = text.splitlines()
    skip = _customer_lines(lines)
    first = next((i for i, ln in enumerate(lines) if ln.strip() and not RX_TITLE_LINE.match(ln)), None)
    for i, ln in enumerate(lines):
        low = ln.lower()
        if i in skip or not any(n in low for n in names):
            continue
        if i == first or RX_ISSUER_HINT.search(ln):
            return True
    return False


def guess_customer(text: str, settings) -> str:
    """Kunde einer eigenen Rechnung: Zeile nach „Rechnung an / Kunde / Empfänger“ oder vor der Anschrift."""
    names = own_names(settings)
    lines = [ln.strip() for ln in text.splitlines()]

    def ok(ln: str) -> bool:
        low = ln.lower()
        return bool(2 < len(ln) <= 60 and not any(n in low for n in names) and re.search(r"[A-Za-zÄÖÜäöü]{2}", ln)
                    and not RX_CUSTOMER.search(ln) and not RE_DATE_DE.search(ln) and not RX_STREET.search(ln)
                    and not RX_HOUSE_NO.match(ln)
                    and not re.match(r"(rechnung|invoice|datum|seite|page|nr|kundennummer)\b", low)
                    and not re.match(r"(z\.\s?hd|zu händen|attn|c/o|herr|frau|ansprechpartner)\b", low))
    label = re.compile(r"^\s*(?:rechnung\s+an|rechnungsanschrift|leistungsempfänger)\b|" + RX_CUSTOMER.pattern,
                       re.I | re.M)
    for i, ln in enumerate(lines):
        if label.search(ln):
            rest = label.sub("", ln).strip(" :")
            if rest and ok(rest):
                return short_company(rest)
            for nxt in lines[i + 1:i + 4]:
                if nxt and ok(nxt):
                    return short_company(nxt)
    for i, ln in enumerate(lines[:25]):
        if RX_STREET.search(ln) and i > 0:
            for back in range(i - 1, max(-1, i - 3), -1):
                if lines[back] and ok(lines[back]):
                    return short_company(lines[back])
    stripped = "\n".join(ln for ln in lines if not any(n in ln.lower() for n in names))
    return guess_company(stripped, None)[0]


def guess_due(text: str, doc_date: date, default_days: int) -> str:
    for m in RX_DUE.finditer(text):
        ds = _dates_in(m.group(1))
        if ds and ds[0] >= doc_date:
            return ds[0].isoformat()
    m = RX_DUE_DAYS.search(text)
    if m:
        n = int(next(g for g in m.groups() if g))
        if 0 < n <= 180:
            return (doc_date + timedelta(days=n)).isoformat()
    return (doc_date + timedelta(days=int(default_days or 14))).isoformat()


def suggest(text: str, src: Path, db: Database | None, settings, force_out: bool = False) -> tuple[Doc, dict]:
    """Doc mit Vorschlägen + Info (folder, confidence, auto_ok, Hinweise)."""
    d = Doc()
    d.text = text
    d.size = src.stat().st_size if src.exists() else 0
    company, conf = guess_company(text, db)
    d.company = company
    d.doctype = guess_doctype(text)
    found_date = guess_date(text)
    dt = found_date
    if dt is None:
        try:
            dt = datetime.fromtimestamp(src.stat().st_mtime).date()
        except OSError:
            dt = date.today()
    d.doc_date = dt.isoformat()
    d.invoice_no = guess_invoice_no(text)
    m = RE_AMAZON_ORDER.search(text) if "amazon" in text.lower() else None
    if m:
        d.order_no = m.group(1)
    d.currency = guess_currency(text)
    assumed = False
    if d.doctype in INVOICE_TYPES or d.doctype in ("Auftragsbestätigung", "Lieferschein") or d.order_no:
        d.amount, d.net, d.vat, d.vat_rate, assumed = guess_amounts(text)
    if company == "Amazon":
        sellers = {s.strip() for s in RE_SELLER.findall(text)}
        if sellers:
            d.notes = "Verkauft von: " + ", ".join(sorted(sellers))
        if d.doctype != "Gutschrift":
            d.doctype = "Rechnung"

    # Eigene Rechnung an einen Kunden? (Einnahme)
    is_out = force_out or is_own_invoice(text, settings)
    if is_out:
        d.direction = "out"
        company = guess_customer(text, settings) or company
        d.company = company
        conf = 0.6 if company else 0.0
        if d.doctype not in ("Gutschrift", "Mahnung"):
            d.doctype = "Rechnung"
        if d.amount is None:
            d.amount, d.net, d.vat, d.vat_rate, assumed = guess_amounts(text)
        if getattr(settings, "vat_mode", "small") == "small" and d.amount is not None:
            d.net, d.vat, d.vat_rate, assumed = d.amount, 0.0, 0.0, False  # Kleinunternehmer: keine USt
        d.due_date = guess_due(text, dt, getattr(settings, "payment_days", 14))

    folder = ""
    auto_ok = False
    tax_hint = ""
    learned_row = None
    if db is not None and company and not is_out:
        learned_row = next((r for r in db.learned() if r["key"] == company.lower()), None)
    if is_out:
        d.tax_relevant = 1
        d.tax_category = "E-Einnahmen"
    elif learned_row is not None:
        if learned_row["doctype"] and d.doctype in ("Dokument", "Brief", learned_row["doctype"]):
            d.doctype = learned_row["doctype"]
        folder = learned_row["folder"] or ""
        d.tax_category = learned_row["tax_category"] or ""
        d.tax_relevant = learned_row["tax_relevant"] or 0
        d.tags = [t for t in (learned_row["tags"] or "").split(",") if t]
        auto_ok = settings.auto_file_known and learned_row["count"] >= 2 and conf >= 0.6
    else:
        from .tax import default_category
        cat = default_category(d, settings.tax_mode)
        if cat:
            d.tax_category = cat
            d.tax_relevant = 1
            from .tax import label as _label
            tax_hint = f"Steuer-Kategorie „{_label(cat, with_group=False)}“ vorgeschlagen "                        f"(erkannt an „{getattr(d, '_tax_rule_hit', '') or cat}“) – bitte kurz prüfen."
        elif d.doctype in INVOICE_TYPES and settings.invoices_tax_relevant:
            d.tax_relevant = 1
    if d.tax_relevant:
        d.tax_year = dt.year
    if company == "Amazon" and d.order_no and settings.auto_file_amazon and d.amount is not None:
        auto_ok = True

    # Hinweise für die Kontrolle vor dem Ablegen
    warnings = []
    if not company or conf < 0.3:
        warnings.append("Kunde unsicher" if is_out else "Firma unsicher")
    if found_date is None:
        warnings.append("Datum nicht gefunden – Dateidatum verwendet")
    if d.doctype in INVOICE_TYPES:
        if d.amount is None:
            warnings.append("Betrag nicht gefunden")
        if not d.invoice_no and d.doctype != "Quittung":
            warnings.append("Keine Rechnungsnummer gefunden")
        if assumed:
            warnings.append("MwSt nicht ausgewiesen – mit 19 % berechnet")
    if d.currency != "EUR" and d.amount is not None:
        # Euro-Betrag aus den lokal gespeicherten EZB-Kursen vorschlagen (offline, falls schon geladen)
        from . import fx
        conv = fx.to_eur(d.amount, d.currency, d.doc_date) if fx.has_cache() else None
        if conv:
            d.amount_eur, d.fx_rate, used = conv
            d.fx_source = f"EZB-Kurs {used[8:10]}.{used[5:7]}.{used[:4]}"
            warnings.append(f"Betrag in {d.currency} – Euro-Betrag nach EZB-Kurs berechnet; "
                            "der Betrag laut Kontoauszug ist genauer")
        else:
            warnings.append(f"Betrag in {d.currency} – Euro-Betrag eintragen (Kontoauszug) "
                            "oder „Kurs vorschlagen“")
    return d, {"folder": folder, "confidence": conf, "auto_ok": auto_ok and not warnings,
               "warnings": warnings, "vat_assumed": assumed, "learned": learned_row is not None,
               "tax_hint": tax_hint if settings.tax_enabled else "",
               "direction": d.direction,
               "v": SUGGEST_VERSION}


# ------------------------------------------------------------------ Dateinamen
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean_part(s: str) -> str:
    s = INVALID.sub("", s or "").strip(" .")
    s = re.sub(r"\s+", " ", s)
    return s[:60]


def apply_pattern(pattern: str, d: Doc) -> str:
    dt = d.doc_date or ""
    parts = {
        "firma": clean_part(d.company) or "Unbekannt",
        "art": clean_part(d.doctype) or "Dokument",
        "datum": dt,
        "jahr": dt[:4],
        "monat": dt[5:7],
        "tag": dt[8:10],
        "nummer": clean_part(d.invoice_no or d.order_no),
        "titel": clean_part(d.title),
    }
    out = pattern
    for k, v in parts.items():
        out = out.replace("{" + k + "}", v)
    out = re.sub(r"[-_ ]{2,}", lambda m: m.group(0)[0], out).strip(" -_")
    return clean_part(out)


def folder_from_pattern(pattern: str, d: Doc) -> str:
    segs = [apply_pattern(seg, d) for seg in re.split(r"[\\/]", pattern) if seg.strip()]
    return "/".join(s for s in segs if s)
