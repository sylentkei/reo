"""Erzeugt das KURA/TAX-Logo im Stil des Sorasonic-Glitch-Logos.

    .venv\\Scripts\\python.exe assets\\logo\\make_kuratax_logo.py

Ausgabe (in assets/logo):
  kuratax_logo.svg              – saubere Vektorfassung (weiß, ohne Glitch)
  kuratax_logo_glitch.png       – mit Cyan/Magenta-Versatz und Glitch-Streifen (transparent)
  kuratax_logo_glitch_orange.png – wie oben, „TAX“ in Signal-Orange
  kuratax_vorschau.png          – Vorschau auf dunklem und hellem Grund
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

OUT = Path(__file__).resolve().parent
H = 100        # Zeilenhöhe (Buchstabenhöhe)
T = 24         # Strichstärke
C = 16         # Fase an Ecken
SKEW = -13     # Neigung wie im Sorasonic-Logo
GAP = 12       # Abstand zwischen Buchstaben

CYAN = "#3FE0FF"
MAGENTA = "#FF3FD5"
ORANGE = "#FF7B3A"


def quad(p1, p2, h):
    """Schräger Balken von p1 nach p2 mit waagrechter Dicke h (Enden waagrecht, wie bei Techno-Schriften)."""
    (x1, y1), (x2, y2) = p1, p2
    return [(x1, y1), (x1 + h, y1), (x2 + h, y2), (x2, y2)]


def letter(ch: str, x0: float, y0: float) -> tuple[list[str], float]:
    """SVG-Pfade eines Buchstabens (eigene, kantige Formen) und seine Breite."""
    def P(pts):
        return "M" + " L".join(f"{x0 + x:.1f},{y0 + y:.1f}" for x, y in pts) + " Z"
    paths: list[str] = []
    if ch == "K":
        w = 80
        paths.append(P([(0, 0), (T, 0), (T, H), (0, H)]))
        paths.append(P(quad((T - 6, 62), (w - 34, 0), 34)))
        paths.append(P(quad((T - 6, 38), (w - 34, H), 34)))
    elif ch == "U":
        w = 80
        paths.append(P([(0, 0), (T, 0), (T, H - T), (w - T, H - T), (w - T, 0), (w, 0),
                        (w, H - C), (w - C, H), (C, H), (0, H - C)]))
    elif ch == "R":
        w = 82
        bowl = 62
        paths.append(P([(0, 0), (w - C, 0), (w, C), (w, bowl - C), (w - C, bowl), (0, bowl)])
                     + " " + P([(T, T - 2), (w - T, T - 2), (w - T, bowl - T + 2), (T, bowl - T + 2)]))
        paths.append(P([(0, bowl - 2), (T, bowl - 2), (T, H), (0, H)]))
        paths.append(P(quad((w * 0.36, bowl - 6), (w - 32, H), 32)))
    elif ch == "A":
        w = 84
        cross = 64
        paths.append(P([(0, H), (0, C + 6), (C + 6, 0), (w - C - 6, 0), (w, C + 6), (w, H), (w - T, H),
                        (w - T, cross), (T, cross), (T, H)])
                     + " " + P([(T, T), (w - T, T), (w - T, cross - 18), (T, cross - 18)]))
    elif ch == "T":
        w = 80
        paths.append(P([(0, 0), (w, 0), (w, T), (0, T)]))
        paths.append(P([((w - T) / 2, T - 1), ((w + T) / 2, T - 1), ((w + T) / 2, H), ((w - T) / 2, H)]))
    elif ch == "X":
        w = 88
        h = 34
        paths.append(P(quad((0, 0), (w - h, H), h)))
        paths.append(P(quad((w - h, 0), (0, H), h)))
    else:
        raise ValueError(ch)
    return paths, w


def build_svg(tax_color: str = "#FFFFFF", frame: bool = True, base: str = "#FFFFFF") -> tuple[str, float, float]:
    pad = 46
    lines = [("KURA", 30, base), ("TAX", 120, tax_color)]   # zweite Zeile eingerückt wie „ONIC“
    els = []
    max_w = 0
    for li, (word, indent, col) in enumerate(lines):
        x = pad + 24 + indent
        y = pad + 22 + li * (H + 22)
        word_paths = []
        for ch in word:
            ps, w = letter(ch, x, y)
            word_paths += ps
            x += w + GAP
        max_w = max(max_w, x - GAP)
        els += [f'<path d="{d}" fill="{col}" fill-rule="evenodd"/>' for d in word_paths]
    W = max_w + 24 + pad + 110   # rechts Platz für die „///“-Striche
    Hh = pad + 22 + 2 * H + 22 + 22 + pad
    deco = []
    if frame:
        fx, fy, fw, fh = pad - 14, pad - 8, W - 2 * pad + 28, Hh - 2 * pad + 16
        deco.append(f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="26" fill="none" '
                    f'stroke="{base}" stroke-width="9"/>')
        # kleine Schrägstriche wie „///“ oben rechts und unten links im Sorasonic-Logo
        for i in range(3):
            deco.append(f'<path d="M{fx + fw - 86 + i * 20},{fy + 22} l12,0 l-8,14 l-12,0 Z" fill="{base}"/>')
            deco.append(f'<path d="M{fx + 30 + i * 20},{fy + fh - 36} l12,0 l-8,14 l-12,0 Z" fill="{base}"/>')
        # Speed-Linien
        deco.append(f'<rect x="{fx + fw - 230}" y="{fy - 16}" width="120" height="6" fill="{base}"/>')
        deco.append(f'<rect x="{fx + 30}" y="{fy + fh + 10}" width="150" height="6" fill="{base}"/>')
    cx = W / 2
    cy = Hh / 2
    body = "\n".join(deco) + f'\n<g transform="translate({cx},{cy}) skewX({SKEW}) translate({-cx},{-cy})">' \
        + "\n".join(els) + "</g>"
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {Hh:.0f}" ' \
          f'width="{W:.0f}" height="{Hh:.0f}">\n{body}\n</svg>'
    return svg, W, Hh


def render(svg: str, w: float, h: float, scale: float) -> QImage:
    img = QImage(int(w * scale), int(h * scale), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, img.width(), img.height()))
    p.end()
    return img


def tint(img: QImage, color: str) -> QImage:
    out = QImage(img)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), QColor(color))
    p.end()
    return out


def glitch(img: QImage, seed: int = 7) -> QImage:
    """Cyan/Magenta-Versatz + verschobene Streifen wie beim Sorasonic-Logo."""
    rnd = random.Random(seed)
    pad = int(img.width() * 0.04)
    W, Hh = img.width() + 2 * pad, img.height()
    off = max(4, int(img.width() * 0.006))
    out = QImage(W, Hh, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p.setOpacity(0.95)
    p.drawImage(pad - off, -off // 3, tint(img, CYAN))
    p.drawImage(pad + off, off // 3, tint(img, MAGENTA))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.setOpacity(1.0)
    p.drawImage(pad, 0, img)
    p.end()
    # Glitch-Streifen: waagrechte Bänder seitlich verschieben, Farbsaum bleibt sichtbar
    res = QImage(out)
    p = QPainter(res)
    for _ in range(7):
        y = rnd.randint(int(Hh * 0.08), int(Hh * 0.92))
        bh = rnd.randint(max(2, Hh // 90), max(4, Hh // 28))
        dx = rnd.choice([-1, 1]) * rnd.randint(off, off * 4)
        band = out.copy(0, y, W, bh)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillRect(0, y, W, bh, Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.drawImage(dx, y, band)
    # feine Leuchtlinien in Cyan/Magenta
    for _ in range(4):
        y = rnd.randint(int(Hh * 0.05), int(Hh * 0.95))
        x = rnd.randint(0, W // 2)
        col = QColor(rnd.choice([CYAN, MAGENTA]))
        col.setAlpha(180)
        p.fillRect(x, y, rnd.randint(W // 8, W // 3), max(2, Hh // 160), col)
    p.end()
    return res


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    svg, w, h = build_svg()
    (OUT / "kuratax_logo.svg").write_text(svg, encoding="utf-8")
    scale = 3.0
    white = glitch(render(svg, w, h, scale))
    white.save(str(OUT / "kuratax_logo_glitch.png"))
    svg_o, _, _ = build_svg(tax_color=ORANGE)
    orange = glitch(render(svg_o, w, h, scale))
    orange.save(str(OUT / "kuratax_logo_glitch_orange.png"))
    # helle Variante für den hellen Modus: Weiß wird Fast-Schwarz, TAX bleibt orange
    svg_l, _, _ = build_svg(tax_color=ORANGE, base="#17181C")
    light = glitch(render(svg_l, w, h, scale))
    light.save(str(OUT / "kuratax_logo_glitch_orange_light.png"))
    # Vorschau
    tw = 900
    th = int(white.height() * tw / white.width())
    prev = QImage(tw * 2 + 90, th * 2 + 90, QImage.Format.Format_ARGB32)
    prev.fill(QColor("#0F0F10"))
    p = QPainter(prev)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(QRectF(30, 30, tw, th), QColor("#17181C"))
    p.drawImage(QRectF(30, 30, tw, th), white)
    p.fillRect(QRectF(60 + tw, 30, tw, th), QColor("#17181C"))
    p.drawImage(QRectF(60 + tw, 30, tw, th), orange)
    p.fillRect(QRectF(30, 60 + th, tw, th), QColor("#EFECE6"))
    dark = tint(render(svg, w, h, 2), "#17181C")
    p.drawImage(QRectF(30 + tw * 0.06, 60 + th + th * 0.04, tw * 0.88, th * 0.92), dark)
    p.fillRect(QRectF(60 + tw, 60 + th, tw, th), QColor("#FF7B3A"))
    p.drawImage(QRectF(60 + tw + tw * 0.06, 60 + th + th * 0.04, tw * 0.88, th * 0.92), render(svg, w, h, 2))
    p.end()
    prev.save(str(OUT / "kuratax_vorschau.png"))
    print("ok", OUT)


if __name__ == "__main__":
    main()
