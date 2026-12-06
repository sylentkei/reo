"""REO-Logo (Pille mit „reo“) als Dateien: SVG, PNG und das Programmsymbol assets/reo.ico.
Die Form kommt aus ablage/ui/brand.py – dieselbe Geometrie wie in der App.

    .venv\\Scripts\\python.exe assets\\logo\\make_reo_pill.py

Ausgabe (assets/logo):
  reo_pill.svg / .png             – Modern-Verlauf (Violett, Blau, Türkis), weiße Buchstaben
  reo_pill_orange.svg / .png      – REO-Orange, dunkle Buchstaben
  reo_pill_black.svg / .png       – schwarz mit weißen Buchstaben (wie die Skizze, für Druck)
  reo_pill_white.svg              – weiß mit ausgestanzten Buchstaben (für farbige Flächen)
  reo_pill_icon.svg / _256.png    – App-Kachel
  reo_pill_vorschau.png           – alle Designs auf einen Blick
und assets/reo.ico (Modern-Kachel, 16–256 px).
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from ablage.ui import brand, theme
    modern = theme.DESIGNS["modern"]

    files = {
        "reo_pill.svg": brand.svg("#A35CFF", "#2E9BFF", "#FFFFFF", mid="#19D3C5"),
        "reo_pill_orange.svg": brand.svg("#FF9A55", "#FF7B3A", "#17181C"),
        "reo_pill_black.svg": brand.svg("#141516", "#141516", "#FFFFFF"),
        "reo_pill_white.svg": brand.svg("#FFFFFF", "#FFFFFF", "#FFFFFF", knockout=True),
        "reo_pill_icon.svg": brand.svg("#A35CFF", "#2E9BFF", "#FFFFFF", mid="#19D3C5", tile=True),
    }
    for name, svg in files.items():
        (HERE / name).write_text(svg, encoding="utf-8")

    def png(pal, h, name, tile=False, glow=False):
        brand.pixmap(pal, h, 1.0, tile=tile, glow=glow).save(str(HERE / name))

    from dataclasses import replace
    png(modern, 400, "reo_pill.png")
    png(theme.DARK, 400, "reo_pill_orange.png")
    png(replace(modern, name="black", accent="#141516", grad_from="#2A2C30", accent_fg="#FFFFFF"), 400,
        "reo_pill_black.png")
    png(modern, 256, "reo_pill_icon_256.png", tile=True)

    # Programmsymbol: jede Größe einzeln gezeichnet (scharf auch bei 16 px)
    from PIL import Image
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    imgs = []
    for s_ in sizes:
        pm = brand.pixmap(modern, s_, 1.0, tile=True)
        f = HERE / f"_ico_{s_}.png"
        pm.save(str(f))
        imgs.append(Image.open(f).convert("RGBA"))
    imgs[-1].save(ROOT / "assets" / "reo.ico", sizes=[(s_, s_) for s_ in sizes], append_images=imgs[:-1])
    for s_ in sizes:
        (HERE / f"_ico_{s_}.png").unlink()

    # Vorschau
    pals = [theme.DARK, theme.LIGHT] + list(theme.DESIGNS.values())
    W, rowh = 980, 140
    sheet = QImage(W, rowh * len(pals), QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, pal in enumerate(pals):
        y = i * rowh
        p.fillRect(QRectF(0, y, W, rowh), QColor(pal.side))
        brand.paint(p, QRectF(30, y + 14, 380, rowh - 28), pal)
        for x, s_ in ((470, 96), (600, 48), (680, 32), (740, 16)):
            brand.paint(p, QRectF(x, y + (rowh - s_) / 2, s_, s_), pal, tile=True)
        p.setPen(QColor(pal.muted))
        p.setFont(QFont("Inter", 11))
        p.drawText(790, y + rowh // 2 + 5, pal.label)
    p.end()
    sheet.save(str(HERE / "reo_pill_vorschau.png"))
    print("fertig:", ", ".join(files), "+ reo.ico")


if __name__ == "__main__":
    main()
