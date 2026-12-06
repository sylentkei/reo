"""App-Symbol im Stil des KURA/TAX-Logos: dunkle Kachel, Logo-Rahmen, großes K, oranger TAX-Balken, Glitch.

    .venv\\Scripts\\python.exe assets\\logo\\make_kuratax_icon.py [zielordner]

Ausgabe: kuratax_icon.svg (ohne Glitch), kuratax_icon_256.png (mit Glitch), kuratax_icon_vorschau.png
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_kuratax_logo import CYAN, MAGENTA, ORANGE, letter, tint  # noqa: E402

TILE = "#17181C"


def icon_svg(glitch_layers: bool = True) -> str:
    S = 512
    # großes K (Buchstabenform aus dem Logo), skaliert und schräg gestellt wie dort
    k_paths, kw = letter("K", 0, 0)
    k_scale = 2.55
    kx = (S - kw * k_scale) / 2 + 12
    ky = 104
    k = "".join(f'<path d="{d}" fill="{{col}}" fill-rule="evenodd"/>' for d in k_paths)
    def k_group(col, dx=0.0, dy=0.0, op=1.0):
        return (f'<g opacity="{op}" transform="translate({kx + dx},{ky + dy}) skewX(-13) scale({k_scale})">'
                + k.replace("{col}", col) + "</g>")
    parts = [f'<rect x="16" y="16" width="480" height="480" rx="112" fill="{TILE}"/>',
             # Rahmen + Striche wie im Logo
             '<rect x="62" y="62" width="388" height="388" rx="64" fill="none" stroke="#FFFFFF" stroke-width="14"/>',
             '<path d="M352,92 l22,0 l-14,24 l-22,0 Z M388,92 l22,0 l-14,24 l-22,0 Z" fill="#FFFFFF"/>']
    if glitch_layers:
        parts.append(k_group(CYAN, -9, -3, 0.9))
        parts.append(k_group(MAGENTA, 9, 3, 0.9))
    parts.append(k_group("#FFFFFF"))
    # oranger „TAX“-Balken, schräg wie die Buchstaben
    parts.append(f'<path d="M150,392 L388,392 L378,420 L140,420 Z" fill="{ORANGE}"/>')
    if glitch_layers:
        parts.append(f'<rect x="96" y="232" width="150" height="6" fill="{CYAN}" opacity="0.85"/>')
        parts.append(f'<rect x="270" y="300" width="120" height="5" fill="{MAGENTA}" opacity="0.85"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}">' + "".join(parts) + "</svg>"


def render(svg: str, px: int) -> QImage:
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    return img


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    out.mkdir(parents=True, exist_ok=True)
    (out / "kuratax_icon.svg").write_text(icon_svg(False), encoding="utf-8")
    full = icon_svg(True)
    (out / "kuratax_icon_glitch.svg").write_text(full, encoding="utf-8")
    render(full, 256).save(str(out / "kuratax_icon_256.png"))
    # Vorschau: groß + Taskleisten-Größen, auf dunkel und hell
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
    prev.save(str(out / "kuratax_icon_vorschau.png"))
    print("ok", out)


if __name__ == "__main__":
    main()
