"""Wechselkurse: EZB-Referenzkurse (Historie seit 1999), lokal zwischengespeichert.

Die Datei wird nur auf Anforderung geladen (Knopf „Kurs vorschlagen“), höchstens einmal pro Tag.
Danach funktioniert das Nachschlagen offline. Die EZB veröffentlicht: 1 EUR = x Fremdwährung.
"""
from __future__ import annotations

import csv
import io
import time
import urllib.request
import zipfile
from datetime import date, timedelta

from .config import APPDATA

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
CACHE = APPDATA / "fx" / "eurofxref-hist.csv"
MAX_AGE = 20 * 3600

_rates: dict[str, dict[str, float]] | None = None  # {"2026-11-19": {"USD": 1.0849, ...}}


def cache_age() -> float | None:
    try:
        return time.time() - CACHE.stat().st_mtime
    except OSError:
        return None


def _ssl_context():
    """Zertifikate über Windows prüfen (lädt fehlende Zwischenzertifikate nach)."""
    import ssl
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def download(force: bool = False) -> None:
    """Lädt die Kurshistorie der EZB (ca. 600 KB). Wirft OSError bei Netzproblemen."""
    global _rates
    age = cache_age()
    if not force and age is not None and age < MAX_AGE:
        return
    req = urllib.request.Request(ECB_URL, headers={"User-Agent": "REO/1.0"})
    with urllib.request.urlopen(req, timeout=15, context=_ssl_context()) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        csv_bytes = z.read(name)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_bytes(csv_bytes)
    tmp.replace(CACHE)
    _rates = None


def _load() -> dict[str, dict[str, float]]:
    global _rates
    if _rates is not None:
        return _rates
    out: dict[str, dict[str, float]] = {}
    try:
        text = CACHE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        _rates = {}
        return _rates
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader, [])]
    for row in reader:
        if not row:
            continue
        day = row[0].strip()
        vals = {}
        for cur, v in zip(header[1:], row[1:]):
            v = v.strip()
            if cur and v and v != "N/A":
                try:
                    vals[cur] = float(v)
                except ValueError:
                    pass
        out[day] = vals
    _rates = out
    return out


def has_cache() -> bool:
    return CACHE.exists()


def rate_for(currency: str, day: str) -> tuple[float, str] | None:
    """(Kurs 1 EUR = x Fremdwährung, tatsächliches Kursdatum) – an Wochenenden/Feiertagen
    der letzte Kurs davor (max. 10 Tage zurück)."""
    if currency == "EUR":
        return 1.0, day
    rates = _load()
    if not rates:
        return None
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return None
    for back in range(0, 11):
        key = (d - timedelta(days=back)).isoformat()
        r = rates.get(key, {}).get(currency)
        if r:
            return r, key
    return None


def to_eur(amount: float, currency: str, day: str) -> tuple[float, float, str] | None:
    """(Euro-Betrag, Kurs, Kursdatum) oder None."""
    hit = rate_for(currency, day)
    if hit is None:
        return None
    rate, used = hit
    return round(amount / rate, 2), rate, used
