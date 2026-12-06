"""REO-Logo (Rechnungen einfach organisieren) im Sorasonic-Glitch-Stil – gleiche Buchstabenformen
wie das frühere KURA/TAX-Logo, „O“ in Signal-Orange, Unterzeile in JetBrains Mono.

    .venv\\Scripts\\python.exe assets\\logo\\make_reo_logo.py

Ausgabe (assets/logo):
  reo_logo.svg                  – saubere Vektorfassung (ohne Glitch, ohne Unterzeile)
  reo_logo_glitch.png           – Sidebar-Logo dunkel (weiß + orange, Glitch, transparent)
  reo_logo_glitch_light.png     – Sidebar-Logo hell (fast schwarz + orange)
  reo_logo_claim.png / _light   – mit Unterzeile „Rechnungen einfach organisieren“
  reo_vorschau.png              – Vorschau
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_kuratax_logo import C, CYAN, GAP, H, MAGENTA, ORANGE, SKEW, T, glitch, letter, render, tint  # noqa: E402

DARK_INK = "#17181C"
CLAIM = "RECHNUNGEN EINFACH ORGANISIEREN"


def reo_letter(ch: str, x0: float, y0: float):
    def P(pts):
        return "M" + " L".join(f"{x0 + x:.1f},{y0 + y:.1f}" for x, y in pts) + " Z"
    if ch == "E":
        w, m = 74, H / 2
        return [P([(C, 0), (w, 0), (w, T), (T, T), (T, m - T / 2), (w - 10, m - T / 2), (w - 10, m + T / 2),
                   (T, m + T / 2), (T, H - T), (w, H - T), (w, H), (C, H), (0, H - C), (0, C)])], w
    if ch == "O":
        w = 88
        outer = P([(C + 4, 0), (w - C - 4, 0), (w, C + 4), (w, H - C - 4), (w - C - 4, H), (C + 4, H), (0, H - C - 4),
                   (0, C + 4)])
        inner = P([(T, T), (w - T, T), (w - T, H - T), (T, H - T)])
        return [outer + " " + inner], w
    return letter(ch, x0, y0)


def build_svg(base: str = "#FFFFFF", accent: str = ORANGE, scale_letters: float = 1.0):
    pad = 46
    els = []
    x = pad + 40
    y = pad + 30
    for ch, col in (("R", base), ("E", base), ("O", accent)):
        ps, w = reo_letter(ch, x, y)
        els += [f'<path d="{d}" fill="{col}" fill-rule="evenodd"/>' for d in ps]
        x += w + GAP + 4
    word_w = x - GAP - 4 - (pad + 40)
    W = pad + 40 + word_w + 40 + pad + 40
    Hh = pad + 30 + H + 30 + pad
    fx, fy, fw, fh = pad - 14, pad - 8, W - 2 * pad + 28, Hh - 2 * pad + 16
    deco = [f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="24" fill="none" stroke="{base}" stroke-width="9"/>']
    for i in range(3):   # „///“ oben rechts und unten links
        deco.append(f'<path d="M{fx + fw - 80 + i * 20},{fy + 20} l12,0 l-8,14 l-12,0 Z" fill="{base}"/>')
        deco.append(f'<path d="M{fx + 26 + i * 20},{fy + fh - 34} l12,0 l-8,14 l-12,0 Z" fill="{base}"/>')
    deco.append(f'<rect x="{fx + fw - 170}" y="{fy - 16}" width="96" height="6" fill="{base}"/>')
    deco.append(f'<rect x="{fx + 26}" y="{fy + fh + 10}" width="120" height="6" fill="{base}"/>')
    cx, cy = W / 2, Hh / 2
    body = "\n".join(deco) + f'\n<g transform="translate({cx},{cy}) skewX({SKEW}) translate({-cx},{-cy})">' \
        + "\n".join(els) + "</g>"
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {Hh:.0f}" width="{W:.0f}" ' \
          f'height="{Hh:.0f}">\n{body}\n</svg>'
    return svg, W, Hh


def with_claim(img: QImage, ink: str, accent: str) -> QImage:
    """Unterzeile ohne Glitch darunter setzen (bleibt auch klein gut lesbar); R, E, O orange."""
    fam = "JetBrains Mono"
    f = QFont(fam)
    f.setWeight(QFont.Weight.Bold)
    f.setPixelSize(10)
    from PySide6.QtGui import QFontMetricsF
    # Schriftgröße so wählen, dass die Zeile so breit wird wie der Rahmen
    target = img.width() * 0.86
    w10 = QFontMetricsF(f).horizontalAdvance(CLAIM)
    f.setPixelSize(max(8, int(10 * target / w10)))
    fm = QFontMetricsF(f)
    line_h = fm.height()
    out = QImage(img.width(), int(img.height() + line_h * 1.5), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.drawImage(0, 0, img)
    p.setFont(f)
    x = (img.width() - fm.horizontalAdvance(CLAIM)) / 2
    y = img.height() + line_h * 0.9
    for i, word in enumerate(CLAIM.split(" ")):
        p.setPen(QColor(accent))
        p.drawText(int(x), int(y), word[0])
        x += fm.horizontalAdvance(word[0])
        p.setPen(QColor(ink))
        rest = word[1:] + (" " if i < 2 else "")
        p.drawText(int(x), int(y), rest)
        x += fm.horizontalAdvance(rest)
    p.end()
    return out


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    for ttf in (HERE.parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(ttf))
    svg, w, h = build_svg()
    (HERE / "reo_logo.svg").write_text(svg, encoding="utf-8")
    scale = 3.0
    dark = glitch(render(svg, w, h, scale), seed=11)
    dark.save(str(HERE / "reo_logo_glitch.png"))
    svg_l, _, _ = build_svg(base=DARK_INK)
    light = glitch(render(svg_l, w, h, scale), seed=11)
    light.save(str(HERE / "reo_logo_glitch_light.png"))
    claim_d = with_claim(dark, "#EFECE6", ORANGE)
    claim_d.save(str(HERE / "reo_logo_claim.png"))
    claim_l = with_claim(light, DARK_INK, "#F0611F")
    claim_l.save(str(HERE / "reo_logo_claim_light.png"))
    # Vorschau
    tw = 640
    th = int(claim_d.height() * tw / claim_d.width())
    prev = QImage(tw * 2 + 90, th + 60 + 140, QImage.Format.Format_ARGB32)
    prev.fill(QColor("#0F0F10"))
    p = QPainter(prev)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(QRectF(30, 30, tw, th), QColor("#17181C"))
    p.drawImage(QRectF(30, 30, tw, th), claim_d)
    p.fillRect(QRectF(60 + tw, 30, tw, th), QColor("#EFECE6"))
    p.drawImage(QRectF(60 + tw, 30, tw, th), claim_l)
    # klein wie in der Seitenleiste
    sh = 70
    sw = int(dark.width() * sh / dark.height())
    p.fillRect(QRectF(30, th + 50, tw, 120), QColor("#121317"))
    p.drawImage(QRectF(50, th + 75, sw, sh), dark)
    p.fillRect(QRectF(60 + tw, th + 50, tw, 120), QColor("#EFECE6"))
    p.drawImage(QRectF(80 + tw, th + 75, sw, sh), light)
    p.end()
    prev.save(str(HERE / "reo_vorschau.png"))
    print("ok", HERE)


if __name__ == "__main__":
    main()
