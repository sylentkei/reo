"""Gefüllte, farbige Symbole (wie Finder-Ordner): volle Farbfläche mit leichtem Verlauf,
dunklere Rückseite / hellere Details – keine Kontur, keine Kachel."""
from __future__ import annotations

import math

from PySide6.QtCore import QByteArray, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPixmap

# {c} Grundfarbe · {t} hellere Oberkante · {d} dunklere Rückseite · {x} tiefe Details · {l} helle Details
_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
         '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
         '<stop offset="0" stop-color="{t}"/><stop offset="1" stop-color="{c}"/></linearGradient></defs>')


def _gear(cx=12.0, cy=12.0, r_out=10.2, r_in=7.6, teeth=8) -> str:
    pts = []
    n = teeth * 4
    for i in range(n):
        a = 2 * math.pi * i / n - math.pi / 2
        r = r_out if (i % 4) in (1, 2) else r_in
        pts.append(f"{cx + r * math.cos(a):.2f},{cy + r * math.sin(a):.2f}")
    return "M" + " L".join(pts) + " Z"


SHAPES = {
    # Diagramm: Karte mit drei Balken (Überblick / Jahresrückblick)
    "chart": '<rect x="2.5" y="3" width="19" height="18" rx="3" fill="url(#g)"/>'
             '<rect x="6" y="12" width="3" height="6" rx="1" fill="{l}"/>'
             '<rect x="10.5" y="7" width="3" height="11" rx="1" fill="{l}"/>'
             '<rect x="15" y="10" width="3" height="8" rx="1" fill="{l}"/>',
    # Ordner: Rückwand mit Reiter dunkler, Vorderseite voll mit Verlauf
    "folder": '<path d="M2 6.2C2 5 3 4 4.2 4h5.1c.6 0 1.1.25 1.5.7L12.2 6.3H19.8C21 6.3 22 7.3 22 8.5V10H2z" fill="{d}"/>'
              '<path d="M2 9.2C2 8.2 2.8 7.6 3.8 7.6h16.4c1 0 1.8.6 1.8 1.6v8.6c0 1.2-1 2.2-2.2 2.2H4.2C3 20 2 19 2 17.8z" '
              'fill="url(#g)"/>',
    # Eingang: Ablagefach mit Pfeil nach unten
    "inbox": '<path d="M5.4 4h13.2c.9 0 1.6.5 1.9 1.3L22 10v7.8c0 1.2-1 2.2-2.2 2.2H4.2C3 20 2 19 2 17.8V10l1.5-4.7C3.8 4.5 4.5 4 5.4 4z" fill="url(#g)"/>'
             '<path d="M2 10h5.2l1.3 2.6h7l1.3-2.6H22v7.8c0 1.2-1 2.2-2.2 2.2H4.2C3 20 2 19 2 17.8z" fill="{d}"/>'
             '<path d="M12 4.6v5.2m-2.6-2.4L12 10l2.6-2.6" stroke="{l}" stroke-width="2" stroke-linecap="round" '
             'stroke-linejoin="round" fill="none"/>',
    # Dokumente: zwei Blätter, vorne mit Eselsohr
    "docs": '<path d="M7 2.5h8.5L20 7v11.5c0 1-.8 1.8-1.8 1.8H7z" fill="{d}" transform="translate(1.6 -0.6)"/>'
            '<path d="M5.8 3.5h8.2l4.6 4.6v11.6c0 1-.8 1.8-1.8 1.8H5.8c-1 0-1.8-.8-1.8-1.8V5.3c0-1 .8-1.8 1.8-1.8z" fill="url(#g)"/>'
            '<path d="M14 3.5v3.3c0 .7.6 1.3 1.3 1.3h3.3z" fill="{l}"/>'
            '<rect x="7" y="11.5" width="8.5" height="1.6" rx=".8" fill="{x}"/>'
            '<rect x="7" y="15" width="6" height="1.6" rx=".8" fill="{x}"/>',
    # Steuern: Beleg mit Zackenrand und €-Zeichen
    "tax": '<path d="M5 2.5h14c.6 0 1 .4 1 1v17.3l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3-2 1.3V3.5c0-.6.4-1 1-1z" fill="url(#g)"/>'
           '<path d="M14.6 8.2a3.6 3.6 0 1 0 0 5.6M8.2 10h4.6M8.2 12h4.6" stroke="{x}" stroke-width="1.7" '
           'stroke-linecap="round" fill="none"/>',
    # Kundenrechnungen: Rechnung mit Pfeil nach oben-rechts (geht raus)
    "invoice": '<path d="M5.8 2.5h8.2l4.6 4.6v12.6c0 1-.8 1.8-1.8 1.8H5.8c-1 0-1.8-.8-1.8-1.8V4.3c0-1 .8-1.8 1.8-1.8z" fill="url(#g)"/>'
               '<path d="M14 2.5v3.3c0 .7.6 1.3 1.3 1.3h3.3z" fill="{l}"/>'
               '<rect x="7" y="9" width="5" height="1.6" rx=".8" fill="{x}"/>'
               '<path d="M8.4 17.6l6-6m-4.2 0h4.2v4.2" stroke="{x}" stroke-width="2" stroke-linecap="round" '
               'stroke-linejoin="round" fill="none"/>',
    "upload": '<path d="M5.8 2.5h8.2l4.6 4.6v12.6c0 1-.8 1.8-1.8 1.8H5.8c-1 0-1.8-.8-1.8-1.8V4.3c0-1 .8-1.8 1.8-1.8z" fill="url(#g)"/>'
              '<path d="M14 2.5v3.3c0 .7.6 1.3 1.3 1.3h3.3z" fill="{l}"/>'
              '<path d="M11.3 17.5v-6.5m-2.8 2.8l2.8-2.8 2.8 2.8" stroke="{x}" stroke-width="2" stroke-linecap="round" '
              'stroke-linejoin="round" fill="none"/>',
    # Tag: Etikett mit Loch
    "tag": '<path d="M3 4.6V11c0 .6.2 1.1.7 1.5l8.6 8.6c.8.8 2 .8 2.8 0l6-6c.8-.8.8-2 0-2.8l-8.6-8.6C12.1 3.2 11.6 3 11 3H4.6C3.7 3 3 3.7 3 4.6z" fill="url(#g)"/>'
           '<circle cx="7.6" cy="7.6" r="1.9" fill="{x}"/>',
    # Kalender
    "calendar": '<rect x="3" y="4.5" width="18" height="16.5" rx="2.4" fill="url(#g)"/>'
                '<path d="M3 6.9c0-1.3 1.1-2.4 2.4-2.4h13.2c1.3 0 2.4 1.1 2.4 2.4V9.5H3z" fill="{d}"/>'
                '<rect x="6.6" y="2.5" width="2.2" height="4.6" rx="1.1" fill="{x}"/>'
                '<rect x="15.2" y="2.5" width="2.2" height="4.6" rx="1.1" fill="{x}"/>'
                '<g fill="{l}"><rect x="6.2" y="12" width="2.8" height="2.6" rx=".7"/><rect x="10.6" y="12" width="2.8" height="2.6" rx=".7"/>'
                '<rect x="15" y="12" width="2.8" height="2.6" rx=".7"/><rect x="6.2" y="16" width="2.8" height="2.6" rx=".7"/>'
                '<rect x="10.6" y="16" width="2.8" height="2.6" rx=".7"/></g>',
    # Notiz: Haftzettel mit umgeknickter Ecke
    "note": '<path d="M5 3h14c1.1 0 2 .9 2 2v10l-6 6H5c-1.1 0-2-.9-2-2V5c0-1.1.9-2 2-2z" fill="url(#g)"/>'
            '<path d="M21 15h-4c-1.1 0-2 .9-2 2v4z" fill="{d}"/>'
            '<rect x="6.5" y="7.5" width="11" height="1.6" rx=".8" fill="{x}"/>'
            '<rect x="6.5" y="11" width="7" height="1.6" rx=".8" fill="{x}"/>',
    # Uhr
    "clock": '<circle cx="12" cy="12" r="9.5" fill="url(#g)"/>'
             '<path d="M12 6.8V12l3.6 2.2" stroke="{x}" stroke-width="2.1" stroke-linecap="round" '
             'stroke-linejoin="round" fill="none"/>',
    # Warnung
    "warning": '<path d="M10.3 3.4c.8-1.3 2.6-1.3 3.4 0l8 13.8c.8 1.3-.2 3-1.7 3H4c-1.5 0-2.5-1.7-1.7-3z" fill="url(#g)"/>'
               '<rect x="10.9" y="8" width="2.2" height="6.4" rx="1.1" fill="{x}"/>'
               '<circle cx="12" cy="17" r="1.3" fill="{x}"/>',
    # Pin (Reißzwecke)
    "pin": '<path d="M8 2.8h8c.6 0 .9.7.5 1.1L15 5.6v4.2l3 2.6c.4.4.2 1.1-.4 1.1H6.4c-.6 0-.8-.7-.4-1.1l3-2.6V5.6L7.5 3.9C7.1 3.5 7.4 2.8 8 2.8z" fill="url(#g)"/>'
           '<path d="M11 13.5h2l-.6 7.3c0 .5-.8.5-.8 0z" fill="{d}"/>',
    # Paket / Sicherung
    "package": '<path d="M12 2.2l9 4.5v10.6L12 21.8 3 17.3V6.7z" fill="url(#g)"/>'
               '<path d="M3 6.7l9 4.5 9-4.5L12 2.2z" fill="{l}"/>'
               '<path d="M12 11.2v10.6l9-4.5V6.7z" fill="{d}"/>',
    # Einstellungen: Zahnrad
    "settings": '<path d="{gear}" fill="url(#g)" fill-rule="evenodd"/><circle cx="12" cy="12" r="3.2" fill="{x}"/>',
    # Plus
    "add": '<circle cx="12" cy="12" r="9.5" fill="url(#g)"/>'
           '<path d="M12 7.5v9M7.5 12h9" stroke="{x}" stroke-width="2.2" stroke-linecap="round"/>',
    # Smartphone mit QR-Code (Handy-Scan)
    "phone": '<rect x="5.5" y="1.8" width="13" height="20.4" rx="2.6" fill="url(#g)"/>'
             '<rect x="7.3" y="4.4" width="9.4" height="13.8" rx="1" fill="{x}"/>'
             '<path d="M8.3 5.5h3v3h-3zM12.7 5.5h3v3h-3zM8.3 9.9h3v3h-3z" fill="{l}"/>'
             '<path d="M13 10.2h1.1v1.1H13zM14.6 11.7h1.1v1.1h-1.1zM12.7 12.6h1.1v1.1h-1.1z'
             'M8.3 14.6h1.1v1.1H8.3zM10.1 15.8h1.1v1.1h-1.1zM13.6 14.9h2.1v1.1h-2.1z" fill="{l}"/>'
             '<rect x="10" y="19.5" width="4" height="1.1" rx=".55" fill="{d}"/>',
    # Einkaufswagen
    "cart": '<path d="M2.5 3.5h2.4l2.4 11.2h11.2l2.2-8.4H6.2" fill="none" stroke="{d}" stroke-width="2" stroke-linejoin="round"/>'
            '<path d="M6.2 6.3h14.5l-2.2 8.4H8z" fill="url(#g)"/>'
            '<circle cx="9" cy="19" r="1.9" fill="{d}"/><circle cx="17" cy="19" r="1.9" fill="{d}"/>',
}
ALIASES = {"datefix": "calendar", "sum": "tax", "explorer": "folder", "open": "docs", "text": "note"}

_CACHE: dict = {}
_ENGINES: list = []


def has(name: str) -> bool:
    return name in SHAPES or name in ALIASES


def vivid(color: str) -> QColor:
    """Knallige Variante: Sättigung und Helligkeit hoch (Grautöne bleiben grau)."""
    c = QColor(color)
    h, s, v, a = c.getHsvF()
    if s < 0.22 or h < 0:
        return c
    s = min(1.0, max(s * 1.3, 0.82))
    v = max(v, 0.96)
    return QColor.fromHsvF(h, s, v, a)


def svg_for(name: str, color: str, dark_bg: bool = True) -> str:
    name = ALIASES.get(name, name)
    base = vivid(color)
    body = SHAPES[name]
    # Verlauf nur leicht (oben minimal heller, unten satter) – sonst wirkt es ausgewaschen
    top = QColor.fromHsvF(base.hsvHueF(), max(0.0, base.hsvSaturationF() * 0.9), min(1.0, base.valueF() * 1.0))
    bottom = base.darker(112)
    vals = dict(c=bottom.name(), t=top.name(), d=base.darker(145).name(),
                x=base.darker(240).name(), l=QColor.fromHsvF(base.hsvHueF(), base.hsvSaturationF() * 0.45,
                                                              1.0).name(), gear=_gear())
    for k, v in vals.items():
        body = body.replace("{" + k + "}", v)
    return _HEAD.replace("{t}", vals["t"]).replace("{c}", vals["c"]) + body + "</svg>"


class _SvgEngine(QIconEngine):
    """Zeichnet das Symbol bei jeder Anfrage als Vektor in genau der Pixelgröße des Bildschirms
    (z.B. 125 % Skalierung) – nie ein vorgerendertes Bild, das verkleinert und dadurch unscharf wird."""

    def __init__(self, svg: bytes):
        super().__init__()
        from PySide6.QtSvg import QSvgRenderer
        self._svg = svg
        self._r = QSvgRenderer(QByteArray(svg))
        self._pm: dict = {}

    def _target(self, rect: QRectF) -> QRectF:
        m = rect.width() * 0.06
        return rect.adjusted(m, m, -m, -m)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if mode == QIcon.Mode.Disabled:
            painter.setOpacity(0.4)
        self._r.render(painter, self._target(QRectF(rect)))
        painter.restore()

    def scaledPixmap(self, size, mode, state, scale):
        key = (size.width(), size.height(), mode == QIcon.Mode.Disabled, round(scale, 3))
        pm = self._pm.get(key)
        if pm is None:
            w, h = max(1, round(size.width() * scale)), max(1, round(size.height() * scale))
            pm = QPixmap(w, h)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            self.paint(p, QRect(0, 0, w, h), mode, state)
            p.end()
            pm.setDevicePixelRatio(scale)
            self._pm[key] = pm
        return pm

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def clone(self):
        return _SvgEngine(self._svg)


def solid_icon(name: str, color: str, size: int = 24, ratio: int = 2) -> QIcon:
    """size/ratio bleiben nur für ältere Aufrufe; das Symbol ist ein Vektor und passt sich jeder Größe an."""
    key = (name, color)
    if key in _CACHE:
        return _CACHE[key]
    eng = _SvgEngine(svg_for(name, color).encode())
    ic = QIcon(eng)
    _CACHE[key] = ic
    _ENGINES.append(eng)          # Python-Objekt am Leben halten, solange Qt die Engine benutzt
    return ic
