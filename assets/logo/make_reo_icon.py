"""App-Symbol für REO: dunkle Kachel, Logo-Rahmen, großes R (weiß) und kleines O (orange), Glitch.

    .venv\\Scripts\\python.exe assets\\logo\\make_reo_icon.py

Ausgabe: reo_icon.svg, reo_icon_glitch.svg, reo_icon_256.png, reo_icon_vorschau.png, ../reo.ico
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_kuratax_icon import render  # noqa: E402
from make_kuratax_logo import CYAN, MAGENTA, ORANGE  # noqa: E402
from make_reo_logo import reo_letter  # noqa: E402

TILE = "#17181C"


def icon_svg(glitch_layers: bool = True) -> str:
    S = 512
    # ganzer Schriftzug REO (RE weiß, O orange), so groß wie es die Kachel erlaubt
    sc = 1.24
    gap = 14
    letters = []
    x = 0.0
    for ch, col in (("R", "#FFFFFF"), ("E", "#FFFFFF"), ("O", ORANGE)):
        ps, w = reo_letter(ch, x, 0)
        letters.append((ps, col))
        x += w + gap
    word_w = (x - gap) * sc
    skew_shift = 0.2309 * 100 * sc            # tan(13°) · Höhe: so weit wandert die Oberkante nach rechts
    x0 = (S - word_w - skew_shift) / 2
    y0 = (S - 100 * sc) / 2 + 8

    def grp(col_override=None, dx=0.0, dy=0.0, op=1.0):
        inner = "".join(f'<path d="{d}" fill="{col_override or col}" fill-rule="evenodd"/>'
                        for ps, col in letters for d in ps)
        # Neigung um die Unterkante der Buchstaben (wie im Logo)
        return (f'<g opacity="{op}" transform="translate({x0 + dx},{y0 + dy}) scale({sc}) '
                f'translate(0,100) skewX(-13) translate(0,-100)">{inner}</g>')

    parts = [f'<rect x="16" y="16" width="480" height="480" rx="112" fill="{TILE}"/>',
             '<rect x="44" y="44" width="424" height="424" rx="82" fill="none" stroke="#FFFFFF" stroke-width="13"/>',
             '<path d="M366,90 l22,0 l-14,24 l-22,0 Z M402,90 l22,0 l-14,24 l-22,0 Z" fill="#FFFFFF"/>',
             '<path d="M92,398 l18,0 l-11,19 l-18,0 Z M122,398 l18,0 l-11,19 l-18,0 Z" fill="#FFFFFF"/>']
    if glitch_layers:
        parts.append(grp(CYAN, -8, -3, 0.9))
        parts.append(grp(MAGENTA, 8, 3, 0.9))
    parts.append(grp())
    if glitch_layers:
        parts.append(f'<rect x="70" y="{y0 + 44:.0f}" width="170" height="6" fill="{CYAN}" opacity="0.85"/>')
        parts.append(f'<rect x="268" y="{y0 + 96:.0f}" width="120" height="5" fill="{MAGENTA}" opacity="0.85"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}">' + "".join(parts) + "</svg>"


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    (HERE / "reo_icon.svg").write_text(icon_svg(False), encoding="utf-8")
    full = icon_svg(True)
    (HERE / "reo_icon_glitch.svg").write_text(full, encoding="utf-8")
    render(full, 256).save(str(HERE / "reo_icon_256.png"))
    # .ico mit allen gängigen Größen
    from PIL import Image
    big = HERE / "_reo_icon_512.png"
    render(full, 512).save(str(big))
    Image.open(big).save(str(HERE.parent / "reo.ico"),
                         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.unlink()
    prev = QImage(980, 340, QImage.Format.Format_ARGB32)
    prev.fill(QColor("#0F0F10"))
    p = QPainter(prev)
    for bx, bg in ((0, "#17181C"), (490, "#EFECE6")):
        p.fillRect(QRectF(bx + 10, 10, 470, 320), QColor(bg))
        p.drawImage(QRectF(bx + 30, 50, 240, 240), render(full, 480))
        x = bx + 300
        for s in (64, 32, 24, 16):
            p.drawImage(QRectF(x, 170 - s / 2, s, s), render(full, s))
            x += s + 18
    p.end()
    prev.save(str(HERE / "reo_icon_vorschau.png"))
    print("ok")


if __name__ == "__main__":
    main()
