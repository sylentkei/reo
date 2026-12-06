"""Handyfotos von Rechnungen und Kassenbons lesbar machen – offline, mit der Windows-Texterkennung.

Fotos sind selten perfekt: hochkant/quer/kopfüber, schief, weit weg, blasses Thermopapier.
Ablauf:
  1. EXIF-Drehung anwenden (Handys speichern quer und merken sich nur „drehen“).
  2. Beste Ausrichtung suchen (0/90/180/270°) – bewertet wird, wie viel sinnvoller Text herauskommt.
  3. Schräglage ausgleichen (Winkel liefert die Texterkennung selbst).
  4. Auf den Textbereich zuschneiden und vergrößern (Beleg klein im Bild).
  5. Bei blassem Druck: Graustufen + Kontrast.
Das Ergebnis mit dem meisten sinnvollen Text gewinnt. Die gefundene Drehung wird gemerkt, damit
auch die Vorschau den Beleg richtig herum zeigt.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from .config import APPDATA

ORIENT_FILE = APPDATA / "ausrichtung.json"
_orient_lock = threading.Lock()
OCR_SIDE = 3200          # Arbeitsgröße für die Texterkennung (Windows-Grenze 10000; 3000–3500 ist am treffsichersten)


# ------------------------------------------------------------------ Bewertung
_RX_WORD = re.compile(r"[A-Za-zÄÖÜäöüß]{3,}")
_RX_MONEY = re.compile(r"\d+[,.]\d{2}(?!\d)")
_RX_DATE = re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b")
_RX_KEY = re.compile(r"summe|gesamt|total|mwst|ust|netto|brutto|rechnung|bon|kasse|datum|betrag|bar|karte|eur",
                     re.I)


def score(text: str) -> float:
    """Wie „lesbar“ ein OCR-Ergebnis ist: echte Wörter, Beträge, Daten, typische Beleg-Begriffe."""
    good = 0
    for w in _RX_WORD.findall(text):
        lw = w.lower()
        if re.search(r"[aeiouäöüy]", lw) and not re.search(r"(.)\1\1", lw) and \
                not re.search(r"[bcdfghjklmnpqrstvwxz]{5}", lw):
            good += 1
    return good + 3 * len(_RX_MONEY.findall(text)) + 3 * len(_RX_DATE.findall(text)) + \
        2 * len(_RX_KEY.findall(text))


# ------------------------------------------------------------------ Windows-OCR
@dataclass
class OcrRun:
    text: str = ""
    words: list = field(default_factory=list)       # (text, x, y, w, h)
    angle: float | None = None
    score: float = 0.0


def _engine():
    from .extract import _engine as eng
    return eng()


def ocr_pil(im: Image.Image) -> OcrRun:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter
    eng = _engine()
    if eng is None:
        return OcrRun()
    im = im.convert("RGBA")
    if max(im.size) > 9800:
        im.thumbnail((9800, 9800), Image.Resampling.LANCZOS)
    dw = DataWriter()
    dw.write_bytes(im.tobytes())
    bmp = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.RGBA8, im.width, im.height)

    async def run():
        return await eng.recognize_async(bmp)

    res = asyncio.run(run())
    words = []
    lines = []
    for line in res.lines:
        lines.append(line.text)
        for w in line.words:
            r = w.bounding_rect
            words.append((w.text, r.x, r.y, r.width, r.height))
    angle = None
    try:
        ta = res.text_angle
        angle = float(ta.value if hasattr(ta, "value") else ta) if ta is not None else None
    except Exception:
        angle = None
    text = fix_ocr(rows_to_text(words) if words else "\n".join(lines))
    return OcrRun(text, words, angle, score(text))


_RX_DOT_DEC = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+)\.(\d{2})(?![\d.,])")   # 9.424.23 -> 9.424,23
_RX_EURO_MISREAD = re.compile(r"(\d[.,]\d{2})\s?(?:c|C|e|E|€|EUR)?\s*(?:c|C|e|E)\b")  # 9.424,23 c -> €


def fix_ocr(text: str) -> str:
    """Typische Lesefehler bei Fotos: Tausenderpunkt + Dezimalpunkt, „€“ als c/e gelesen, O statt 0 in Zahlen."""
    text = _RX_DOT_DEC.sub(r"\1,\2", text)
    text = _RX_EURO_MISREAD.sub(r"\1 €", text)
    text = re.sub(r"(?<=\d)[Oo](?=\d)|(?<=\d[.,])[Oo](?=\d)|(?<=\d[.,]\d)[Oo]\b", "0", text)
    return text


def rows_to_text(words: list) -> str:
    """Wörter nach ihrer Lage zu Zeilen zusammensetzen, wie man sie auf dem Papier liest.
    Die Windows-Erkennung liefert Tabellen spaltenweise („Gesamt“ … später „8.168,08 €“) –
    für die Betragserkennung müssen Beschriftung und Betrag in derselben Zeile stehen."""
    hs = sorted(w[4] for w in words if w[4] > 0)
    mh = hs[len(hs) // 2] if hs else 10.0
    items = sorted(words, key=lambda w: w[2] + w[4] / 2)
    rows: list[list] = []
    for w in items:
        cy = w[2] + w[4] / 2
        if rows:
            last = rows[-1]
            rcy = sum(x[2] + x[4] / 2 for x in last) / len(last)
            if abs(cy - rcy) <= mh * 0.55:
                last.append(w)
                continue
        rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: w[1])
        parts = [row[0][0]]
        for prev, cur in zip(row, row[1:]):
            gap = cur[1] - (prev[1] + prev[3])
            parts.append("   " if gap > mh * 1.5 else " ")
            parts.append(cur[0])
        out.append("".join(parts))
    return "\n".join(out)


# ------------------------------------------------------------------ Bildschritte
def load(path: Path) -> Image.Image | None:
    try:
        im = Image.open(path)
        im = ImageOps.exif_transpose(im)        # Handy-Drehung aus den EXIF-Daten
        return im.convert("RGB")
    except Exception:
        return None


def _fit(im: Image.Image, side: int = OCR_SIDE) -> Image.Image:
    if max(im.size) > side:
        im = im.copy()
        im.thumbnail((side, side), Image.Resampling.LANCZOS)
    return im


def _rotate(im: Image.Image, deg: float) -> Image.Image:
    if deg % 360 == 0:
        return im
    if deg % 90 == 0:
        return im.rotate(deg, expand=True)
    return im.rotate(deg, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white")


def _enhance(im: Image.Image) -> Image.Image:
    g = ImageOps.grayscale(im)
    g = ImageOps.autocontrast(g, cutoff=1)
    return g.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3)).convert("RGB")


def _text_box(run: OcrRun, size) -> tuple[int, int, int, int] | None:
    """Bereich mit dem meisten Text (Ausreißer am Rand ignorieren)."""
    ws = [w for w in run.words if len(w[0]) >= 2]
    if len(ws) < 4:
        return None
    xs0 = sorted(w[1] for w in ws)
    ys0 = sorted(w[2] for w in ws)
    xs1 = sorted(w[1] + w[3] for w in ws)
    ys1 = sorted(w[2] + w[4] for w in ws)
    k = max(0, int(len(ws) * 0.03))
    x0, y0 = xs0[k], ys0[k]
    x1, y1 = xs1[-1 - k], ys1[-1 - k]
    W, H = size
    mx, my = (x1 - x0) * 0.06 + 20, (y1 - y0) * 0.06 + 20
    box = (max(0, int(x0 - mx)), max(0, int(y0 - my)), min(W, int(x1 + mx)), min(H, int(y1 + my)))
    if (box[2] - box[0]) * (box[3] - box[1]) > 0.8 * W * H:
        return None                       # Text füllt das Bild schon – Zuschnitt bringt nichts
    return box


def _median_h(run: OcrRun) -> float:
    hs = sorted(w[4] for w in run.words if len(w[0]) >= 2)
    return hs[len(hs) // 2] if hs else 0.0


# ------------------------------------------------------------------ Hauptablauf
@dataclass
class PhotoResult:
    text: str
    rotation: int          # 0/90/180/270 (nach EXIF) – für die Vorschau
    score: float


def _paper_box(im: Image.Image) -> tuple[int, int, int, int] | None:
    """Heller Beleg auf dunklerem Untergrund: Bereich des Papiers (in Koordinaten von im)."""
    small = ImageOps.grayscale(im)
    small.thumbnail((360, 360))
    w, h = small.size
    px = small.load()
    hist = small.histogram()
    # Otsu-Schwelle
    total = w * h
    sum_all = sum(i * c for i, c in enumerate(hist))
    wb = sb = 0.0
    best_t, best_v = 128, -1.0
    for t in range(256):
        wb += hist[t]
        if wb == 0:
            continue
        wf = total - wb
        if wf == 0:
            break
        sb += t * hist[t]
        mb, mf = sb / wb, (sum_all - sb) / wf
        v = wb * wf * (mb - mf) ** 2
        if v > best_v:
            best_v, best_t = v, t
    cols = [sum(1 for y in range(h) if px[x, y] > best_t) / h for x in range(w)]
    rows = [sum(1 for x in range(w) if px[x, y] > best_t) / w for y in range(h)]

    def run(vals, thr):
        best, cur, start = (0, 0), None, 0
        for i, v in enumerate(vals + [0]):
            if v >= thr and cur is None:
                cur = i
            elif v < thr and cur is not None:
                if i - cur > best[1] - best[0]:
                    best = (cur, i)
                cur = None
        return best
    x0, x1 = run(cols, max(0.06, max(cols) * 0.5))
    y0, y1 = run(rows, max(0.06, max(rows) * 0.5))
    if x1 - x0 < w * 0.08 or y1 - y0 < h * 0.08:
        return None
    if (x1 - x0) * (y1 - y0) > 0.85 * w * h:
        return None                      # Papier füllt das Bild – kein Zuschnitt nötig
    k = im.width / w
    px_, py_ = (x1 - x0) * 0.12 + 4, (y1 - y0) * 0.12 + 4     # großzügig: Rand schadet nicht, Abschneiden schon
    return (max(0, int((x0 - px_) * k)), max(0, int((y0 - py_) * k)),
            min(im.width, int((x1 + px_) * k)), min(im.height, int((y1 + py_) * k)))


def _orient(img: Image.Image) -> tuple[int, OcrRun]:
    """Beste Lage (0/90/180/270°). Verkehrt herum liefert die Erkennung oft „etwas“ – daher alle
    Lagen probieren, solange das Ergebnis nicht eindeutig gut ist."""
    best_rot, best = 0, ocr_pil(img)
    if best.score < 150:
        for rot in (180, 90, 270):
            r = ocr_pil(_rotate(img, rot))
            if r.score > best.score * 1.15 + 2:
                best_rot, best = rot, r
    return best_rot, best


def read_photo(path: Path) -> PhotoResult:
    im0 = load(path)
    if im0 is None:
        return PhotoResult("", 0, 0)
    # Quellen: ganzes Bild; bei schwachem Ergebnis zusätzlich kontrastverstärkt und der Papier-Zuschnitt
    full, enhance = im0, False
    base = _fit(full)
    rot, best = _orient(base)
    if best.score < 60:
        r_rot, r = _orient(_enhance(base))
        if r.score > best.score:
            rot, best, enhance = r_rot, r, True
    if best.score < 60:
        box = _paper_box(im0)
        if box is not None:
            paper = im0.crop(box)
            if max(paper.size) < 2600:     # Beleg klein im Bild: hochrechnen, sonst ist die Schrift zu klein
                f = min(4.0, 2600 / max(paper.size))
                paper = paper.resize((int(paper.width * f), int(paper.height * f)), Image.Resampling.LANCZOS)
            for enh in (False, True):
                src = _fit(_enhance(paper) if enh else paper)
                r_rot, r = _orient(src)
                if r.score > best.score:
                    full, enhance, base, rot, best = paper, enh, _fit(paper), r_rot, r
    prep = (lambda x: _enhance(x)) if enhance else (lambda x: x)
    work = _rotate(prep(base), rot)
    skew = 0.0
    # Schräglage ausgleichen (Richtung ausprobieren – die Vorzeichen-Konvention ist nicht garantiert)
    if best.angle is not None and 1.5 <= abs(best.angle) <= 45:
        cand = None
        for deg in (best.angle, -best.angle):
            tilted = _rotate(work, deg)
            r = ocr_pil(tilted)
            if r.score > best.score:
                best, skew, cand = r, deg, tilted
        if cand is not None:
            work = cand
    # Zuschnitt auf den Text, aus der Quelle in voller Auflösung, Schrift auf ~32 px bringen
    box = _text_box(best, work.size)
    mh = _median_h(best)
    if box is not None or (mh and mh < 22):
        ratio = max(full.size) / max(base.size)
        k = ratio if ratio > 1.01 else 1.0
        big = _rotate(_rotate(prep(full), rot), skew) if k > 1 else work
        if box is None:
            box = (0, 0, work.width, work.height)
        fb = [int(v * k) for v in box]
        crop = big.crop((max(0, fb[0]), max(0, fb[1]), min(big.width, fb[2]), min(big.height, fb[3])))
        if mh:
            factor = max(0.4, min(3.0, 32 / (mh * k)))
            if abs(factor - 1) > 0.08:
                crop = crop.resize((max(1, int(crop.width * factor)), max(1, int(crop.height * factor))),
                                   Image.Resampling.LANCZOS)
        crop = _fit(crop, 6000)
        r = ocr_pil(crop)
        if r.score > best.score:
            best, work = r, crop
    # blasser Druck: zum Schluss noch einmal mit Kontrast
    if best.score < 60 and not enhance:
        r = ocr_pil(_enhance(work))
        if r.score > best.score:
            best = r
    # Drehung für die Vorschau nur merken, wenn das ganze Bild gedreht werden muss
    return PhotoResult(best.text, rot, best.score)


# ------------------------------------------------------------------ Ausrichtung merken (für Vorschau)
def _key(path: Path) -> str:
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            h.update(f.read(256 * 1024))
        return f"{h.hexdigest()}-{path.stat().st_size}"
    except OSError:
        return ""


def remember_rotation(path: Path, rotation: int) -> None:
    k = _key(path)
    if not k:
        return
    with _orient_lock:
        try:
            data = json.loads(ORIENT_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if rotation:
            data[k] = rotation
        else:
            data.pop(k, None)
        if len(data) > 5000:
            data = dict(list(data.items())[-4000:])
        try:
            APPDATA.mkdir(parents=True, exist_ok=True)
            ORIENT_FILE.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass


def rotation_for(path: Path) -> int:
    k = _key(path)
    if not k:
        return 0
    try:
        return int(json.loads(ORIENT_FILE.read_text(encoding="utf-8")).get(k, 0))
    except (OSError, ValueError):
        return 0
