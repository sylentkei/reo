"""REO-Logo: breite, kräftige Buchstaben „reo“ in einer Pille.

Die Form ist exakte Geometrie (abgerundete Rechtecke, x-Höhe = 100) und wird zur Laufzeit
in den Farben des aktiven Designs gezeichnet: Pille im Akzent-Verlauf, Buchstaben in der
Kontrastfarbe, auf dunklen Designs mit weichem Leuchten. Dieselbe Geometrie liefert auch
SVG-Dateien und das Programmsymbol (assets/logo/make_reo_pill.py).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QTransform

# ---------------------------------------------------------------- Geometrie (x-Höhe 100)
XH = 100.0          # x-Höhe
T = 27.0            # Strichstärke (senkrecht)
TH = 25.0           # Strichstärke waagrecht (etwas dünner -> wirkt optisch gleich)
RO = 44.0           # Außenradius der Rundungen
RI = 14.0           # Innenradius
W_R, W_E, W_O = 98.0, 136.0, 136.0   # Buchstabenbreiten
GAP = 17.0          # Buchstabenabstand
PAD_X, PAD_Y = 64.0, 38.0            # Luft in der Pille
BAR = 21.0          # Dicke des e-Querstrichs
BAR_Y = 46.0        # Oberkante des e-Querstrichs
E_OPEN = 0.66       # e unten offen ab diesem Anteil der Breite


def _rrect(x, y, w, h, r) -> QPainterPath:
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), min(r, w / 2, h / 2), min(r, w / 2, h / 2))
    return p


def _rect(x, y, w, h) -> QPainterPath:
    p = QPainterPath()
    p.addRect(QRectF(x, y, w, h))
    return p


def _ring(x, w) -> QPainterPath:
    return _rrect(x, 0, w, XH, RO).subtracted(_rrect(x + T, TH, w - 2 * T, XH - 2 * TH, RI))


def letters() -> QPainterPath:
    """Buchstaben „reo“ als eine Fläche, links oben bei (0, 0), Höhe XH."""
    x = 0.0
    # r: linke obere Ecke eines großen Rahmens, Arm rechts gerade abgeschnitten
    frame = _rrect(x, 0, W_R + RO, XH * 2, RO).subtracted(_rrect(x + T, TH, W_R + RO, XH * 2, RI))
    r = frame.intersected(_rect(x, 0, W_R, XH))
    x += W_R + GAP
    # e: Ring + Querstrich, unten rechts offen (gerader Schnitt)
    e = _ring(x, W_E).united(_rect(x + T - 1, BAR_Y, W_E - 2 * T + 2, BAR))
    e = e.subtracted(_rect(x + W_E * E_OPEN, BAR_Y + BAR, W_E, XH))
    x += W_E + GAP
    o = _ring(x, W_O)
    path = r.united(e).united(o)          # Ergebnis der Mengenoperationen: OddEven -> Innenräume bleiben frei
    path.setFillRule(Qt.FillRule.OddEvenFill)
    return path


def letters_width() -> float:
    return W_R + W_E + W_O + 2 * GAP


def pill_rect() -> QRectF:
    return QRectF(-PAD_X, -PAD_Y, letters_width() + 2 * PAD_X, XH + 2 * PAD_Y)


def pill() -> QPainterPath:
    r = pill_rect()
    p = QPainterPath()
    p.addRoundedRect(r, r.height() / 2, r.height() / 2)
    return p


def tile_rect() -> QRectF:
    """Quadratische Kachel fürs Programmsymbol (Buchstaben mittig)."""
    w = letters_width() + 2 * 46
    return QRectF(-46, XH / 2 - w / 2, w, w)


# ---------------------------------------------------------------- Farben je Design
def colors(pal) -> tuple[str, str, str]:
    """(Verlauf von, Verlauf bis, Buchstaben) passend zum Design."""
    a = QColor(pal.accent)
    g = QColor(pal.grad_from) if pal.grad_from else a.lighter(118 if pal.dark else 108)
    return g.name(), a.name(), pal.accent_fg


def paint(p: QPainter, target: QRectF, pal, *, glow: bool | None = None, tile: bool = False,
          knockout: bool = False) -> None:
    """Logo in target zeichnen (Seitenverhältnis bleibt, mittig)."""
    src = tile_rect() if tile else pill_rect()
    glow = pal.dark if glow is None else glow
    margin = src.height() * (0.22 if glow and not tile else 0.0)
    full = src.adjusted(-margin, -margin, margin, margin)
    s = min(target.width() / full.width(), target.height() / full.height())
    tx = target.center().x() - full.center().x() * s
    ty = target.center().y() - full.center().y() * s
    tr = QTransform(s, 0, 0, s, tx, ty)
    g_from, g_to, ink = colors(pal)
    if tile:
        shape = QPainterPath()
        shape.addRoundedRect(src, src.width() * 0.23, src.width() * 0.23)
    else:
        shape = pill()
    shape_t = tr.map(shape)
    letters_t = tr.map(letters())
    b = shape_t.boundingRect()
    grad = QLinearGradient(b.topLeft(), b.bottomRight() if tile else b.topRight())
    grad.setColorAt(0.0, QColor(g_from))
    if getattr(pal, "name", "") == "modern":          # Modern: Violett -> Blau -> Türkis
        grad.setColorAt(0.55, QColor(g_to))
        grad.setColorAt(1.0, QColor("#19D3C5"))
    else:
        grad.setColorAt(1.0, QColor(g_to))
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if glow and not tile:
        _glow(p, shape_t, QColor(g_to), b.height() * 0.28)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawPath(shape_t.subtracted(letters_t) if knockout else shape_t)
    # feine Lichtkante oben (wirkt wie ein Knopf), kaum sichtbar
    hl = QLinearGradient(b.topLeft(), b.bottomLeft())
    c1 = QColor("#FFFFFF")
    c1.setAlpha(46 if pal.dark else 34)
    c2 = QColor("#FFFFFF")
    c2.setAlpha(0)
    hl.setColorAt(0.0, c1)
    hl.setColorAt(0.5, c2)
    p.setBrush(hl)
    p.drawPath(shape_t)
    if not knockout:
        p.setBrush(QColor(ink))
        p.drawPath(letters_t)
    p.restore()


def _glow(p: QPainter, shape: QPainterPath, color: QColor, blur: float) -> None:
    from PySide6.QtGui import QImage

    from .theme import _blurred
    b = shape.boundingRect().adjusted(-blur * 2, -blur * 2, blur * 2, blur * 2)
    dev = p.device()
    ratio = dev.devicePixelRatioF() if hasattr(dev, "devicePixelRatioF") else 1.0
    img = QImage(max(1, int(b.width() * ratio)), max(1, int(b.height() * ratio)),
                 QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    q = QPainter(img)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.scale(ratio, ratio)
    q.translate(-b.topLeft() + QPointF(0, blur * 0.25))
    c = QColor(color)
    c.setAlpha(150)
    q.setPen(Qt.PenStyle.NoPen)
    q.setBrush(c)
    q.drawPath(shape)
    q.end()
    img = _blurred(img, blur * ratio)
    p.save()
    p.setOpacity(0.55)
    p.drawImage(b, img)
    p.restore()


def pixmap(pal, height: int, ratio: float = 1.0, *, glow: bool | None = None, tile: bool = False) -> QPixmap:
    """Logo als Pixmap (Höhe in logischen Pixeln) – gestochen scharf für den Bildschirm."""
    src = tile_rect() if tile else pill_rect()
    glow = pal.dark if glow is None else glow
    m = src.height() * (0.22 if glow and not tile else 0.0)
    aspect = (src.width() + 2 * m) / (src.height() + 2 * m)
    w, h = round(height * aspect), height
    pm = QPixmap(max(1, round(w * ratio)), max(1, round(h * ratio)))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    paint(p, QRectF(0, 0, w, h), pal, glow=glow, tile=tile)
    p.end()
    return pm


# ---------------------------------------------------------------- SVG (für Druck, Web, Store)
def _svg_d(path: QPainterPath) -> str:
    out = []
    i = 0
    n = path.elementCount()
    while i < n:
        e = path.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            out.append(f"M{e.x:.2f} {e.y:.2f}")
            i += 1
        elif e.type == QPainterPath.ElementType.LineToElement:
            out.append(f"L{e.x:.2f} {e.y:.2f}")
            i += 1
        else:                                   # CurveTo + 2 Datenpunkte
            c1, c2, end = e, path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{c1.x:.2f} {c1.y:.2f} {c2.x:.2f} {c2.y:.2f} {end.x:.2f} {end.y:.2f}")
            i += 3
    return " ".join(out) + " Z"


def svg(fill_from: str, fill_to: str, ink: str, *, tile: bool = False, knockout: bool = False,
        mid: str = "") -> str:
    src = tile_rect() if tile else pill_rect()
    if tile:
        shape = QPainterPath()
        shape.addRoundedRect(src, src.width() * 0.23, src.width() * 0.23)
    else:
        shape = pill()
    lt = letters()
    stops = f'<stop offset="0" stop-color="{fill_from}"/>'
    if mid:
        stops += f'<stop offset="0.55" stop-color="{fill_to}"/><stop offset="1" stop-color="{mid}"/>'
    else:
        stops += f'<stop offset="1" stop-color="{fill_to}"/>'
    x2, y2 = (src.right(), src.bottom()) if tile else (src.right(), src.top())
    defs = (f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="{src.left():.1f}" y1="{src.top():.1f}" '
            f'x2="{x2:.1f}" y2="{y2:.1f}">{stops}</linearGradient></defs>')
    body = (f'<path fill="url(#g)" fill-rule="evenodd" d="{_svg_d(shape)} {_svg_d(lt)}"/>' if knockout else
            f'<path fill="url(#g)" d="{_svg_d(shape)}"/><path fill="{ink}" fill-rule="evenodd" d="{_svg_d(lt)}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{src.left():.1f} {src.top():.1f} '
            f'{src.width():.1f} {src.height():.1f}" width="{src.width():.0f}" height="{src.height():.0f}">'
            f'{defs}{body}</svg>')


# ---------------------------------------------------------------- eigenes Logo (Einstellungen → Darstellung)
LOGO_EXT = "Bilder (*.png *.svg *.jpg *.jpeg *.webp *.bmp)"


def load_custom(path: str, max_side: int = 1200):
    """Eigenes Logo als QImage (SVG gerendert, durchsichtige Ränder abgeschnitten) – oder None."""
    from pathlib import Path

    from PySide6.QtGui import QImage, QImageReader
    if not path or not Path(path).is_file():
        return None
    if path.lower().endswith(".svg"):
        from PySide6.QtSvg import QSvgRenderer
        r = QSvgRenderer(path)
        if not r.isValid():
            return None
        vb = r.viewBoxF()
        if vb.isEmpty():
            vb = QRectF(0, 0, r.defaultSize().width() or 1, r.defaultSize().height() or 1)
        f = max_side / max(vb.width(), vb.height())
        img = QImage(max(1, round(vb.width() * f)), max(1, round(vb.height() * f)),
                     QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r.render(p, QRectF(0, 0, img.width(), img.height()))
        p.end()
    else:
        rd = QImageReader(path)
        rd.setAutoTransform(True)
        img = rd.read()
        if img.isNull():
            return None
        if max(img.width(), img.height()) > max_side:
            img = img.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    opaque = not img.hasAlphaChannel()
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    if opaque:
        if _white_border(img):
            img = _key_white(img)          # JPG-Logo auf Weiß: Weiß wird durchsichtig
        else:
            return img.convertToFormat(QImage.Format.Format_RGB32)   # Foto o.ä.: bleibt ein Bild
    return _trim(img)


def _white_border(img) -> bool:
    """Rand fast komplett weiß? (typisch: Logo als JPG auf weißem Grund)"""
    w, h = img.width(), img.height()
    pts = [(x, y) for x in range(0, w, max(1, w // 40)) for y in (0, h - 1)] + \
          [(x, y) for y in range(0, h, max(1, h // 40)) for x in (0, w - 1)]
    white = sum(1 for x, y in pts if min(img.pixelColor(x, y).getRgb()[:3]) > 236)
    return white >= len(pts) * 0.92


def _key_white(img):
    """Weiß -> durchsichtig, mit weicher Kante (über Pillow, schnell auch bei großen Bildern)."""
    from PIL import Image, ImageChops
    from PySide6.QtGui import QImage
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    pil = Image.frombuffer("RGBA", (rgba.width(), rgba.height()), bytes(rgba.constBits()), "raw", "RGBA",
                           rgba.bytesPerLine(), 1)
    r, g, b, _ = pil.split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b)
    # Helligkeit 200..255 -> Deckkraft 255..0
    alpha = darkest.point(lambda m: 255 if m < 200 else max(0, round((255 - m) * 255 / 55)))
    pil = Image.merge("RGBA", (r, g, b, alpha))
    data = pil.tobytes()
    out = QImage(data, pil.width, pil.height, pil.width * 4, QImage.Format.Format_RGBA8888).copy()
    return out.convertToFormat(QImage.Format.Format_ARGB32)


def _trim(img):
    """Durchsichtige Ränder weg (viele Logos haben viel Luft drumherum)."""
    if not img.hasAlphaChannel():
        return img
    w, h = img.width(), img.height()
    step = max(1, max(w, h) // 300)
    xs, ys = [], []
    for y in range(0, h, step):
        for x in range(0, w, step):
            if img.pixelColor(x, y).alpha() > 12:
                xs.append(x)
                ys.append(y)
    if not xs:
        return img
    x0, x1 = max(0, min(xs) - step), min(w - 1, max(xs) + step)
    y0, y1 = max(0, min(ys) - step), min(h - 1, max(ys) + step)
    return img.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def _lum(c: QColor) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def _needs_plate(img, bg: str) -> str:
    """Hebt sich das Logo kaum vom Hintergrund ab (schwarzes Logo im dunklen Design)? -> Farbe einer
    hellen bzw. dunklen Unterlage, sonst ''. Bilder ohne Transparenz bekommen keine Unterlage."""
    if not img.hasAlphaChannel():
        return ""
    small = img.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio)
    tot = [0.0, 0.0, 0.0]
    n = 0
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            if c.alpha() > 128:
                tot[0] += c.red()
                tot[1] += c.green()
                tot[2] += c.blue()
                n += 1
    if not n:
        return ""
    mean = QColor(round(tot[0] / n), round(tot[1] / n), round(tot[2] / n))
    a, b = _lum(mean), _lum(QColor(bg))
    contrast = (max(a, b) + 0.05) / (min(a, b) + 0.05)
    if contrast >= 3.0:                      # 3 : 1 = Mindestkontrast für Grafiken (WCAG)
        return ""
    return "#F7F7F8" if a < 0.5 else "#141516"


def custom_pixmap(img, pal, max_w: float, max_h: float, ratio: float = 1.0) -> QPixmap:
    """Eigenes Logo eingepasst (Seitenverhältnis bleibt), bei Bedarf auf einer Unterlage
    mit Rundung des Designs; Fotos/JPGs mit abgerundeten Ecken."""
    plate = _needs_plate(img, pal.side)
    pad = max_h * 0.14 if plate else 0.0
    s = min((max_w - 2 * pad) / img.width(), (max_h - 2 * pad) / img.height())
    w, h = img.width() * s, img.height() * s
    W, H = w + 2 * pad, h + 2 * pad
    pm = QPixmap(max(1, round(W * ratio)), max(1, round(H * ratio)))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    rad = min(H / 2, 10 * max(0.3, pal.radius))
    if plate:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(plate))
        p.drawRoundedRect(QRectF(0, 0, W, H), rad, rad)
    target = QRectF(pad, pad, w, h)
    if not img.hasAlphaChannel():                 # Foto/JPG: Ecken runden, damit es nicht wie ein Kasten wirkt
        clip = QPainterPath()
        clip.addRoundedRect(target, rad * 0.8, rad * 0.8)
        p.setClipPath(clip)
    hi = img.scaled(max(1, round(w * ratio)), max(1, round(h * ratio)), Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
    p.drawImage(target, hi)
    p.end()
    return pm
