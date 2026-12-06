"""Bilder für den Installer (dunkles Modern-Design): großes Seitenbild für Willkommen/Fertig,
kleines Symbol oben rechts, und die Lizenzbedingungen mit ausgefüllten Herstellerangaben.
Wird von build.py vor Inno Setup aufgerufen. Ausgabe: installer/img/*.png, installer/Lizenzbedingungen.txt"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

BG = "#141516"


def main() -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QRadialGradient
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from ablage.ui import about, brand, theme
    pal = theme.current("modern")
    out = HERE / "img"
    out.mkdir(exist_ok=True)

    def glow(p, cx, cy, r, color, alpha):
        g = QRadialGradient(QPointF(cx, cy), r)
        c = QColor(color)
        c.setAlpha(alpha)
        g.setColorAt(0, c)
        c2 = QColor(color)
        c2.setAlpha(0)
        g.setColorAt(1, c2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), r, r)

    # großes Seitenbild 164x314 (100 %), 246x471 (150 %), 328x628 (200 %)
    for f, (w, h) in ((1.0, (164, 314)), (1.5, (246, 471)), (2.0, (328, 628))):
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(BG))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        glow(p, w * 0.15, h * 0.18, w * 0.9, "#A35CFF", 95)      # Lichter wie im Modern-Design
        glow(p, w * 0.95, h * 0.62, w * 0.8, "#2E9BFF", 80)
        glow(p, w * 0.30, h * 1.02, w * 0.8, "#19D3C5", 70)
        lw = w * 0.78
        brand.paint(p, QRectF((w - lw) / 2, h * 0.36, lw, lw / 2.9), pal, glow=True)
        fnt = QFont("Inter", 1)
        fnt.setPixelSize(round(10.5 * f))
        fnt.setWeight(QFont.Weight.DemiBold)
        p.setFont(fnt)
        p.setPen(QColor("#E8E9EC"))
        p.drawText(QRectF(0, h * 0.62, w, 40 * f), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                   "Rechnungen einfach\norganisieren")
        fnt.setPixelSize(round(8.5 * f))
        fnt.setWeight(QFont.Weight.Normal)
        p.setFont(fnt)
        p.setPen(QColor("#8C9099"))
        p.drawText(QRectF(0, h - 26 * f, w, 20 * f), Qt.AlignmentFlag.AlignHCenter,
                   f"lokal · privat · {about.maker().get('marke', '')}")
        p.end()
        img.save(str(out / f"wizard_{int(f * 100)}.png"))

    # kleines Bild oben rechts 55 / 83 / 110 px
    for s in (55, 83, 110):
        img = QImage(s, s, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        brand.paint(p, QRectF(0, 0, s, s), pal, tile=True)
        p.end()
        img.save(str(out / f"small_{s}.png"))

    # Lizenzbedingungen für die Lizenzseite (Platzhalter ausgefüllt, fließender Text)
    d = about.maker()
    (HERE / "Lizenzbedingungen.txt").write_text(about._read("Lizenzbedingungen.txt", d), encoding="utf-8-sig")
    print("Installer-Bilder erstellt")


if __name__ == "__main__":
    main()
