"""Auto-Orga-Effekt: ein Rechnungsblatt fliegt aus dem Eingang in seinen Ordner in der Seitenleiste."""
from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QWidget


def sheet_pixmap(img: QImage | None, accent: str, width: int = 74, ratio: float = 1.0) -> QPixmap:
    """Kleines Blatt mit Schatten: Vorschau der ersten Seite oder ein stilisiertes Papier."""
    h = int(width * 1.36)
    pad = 10
    W, H = int((width + 2 * pad) * ratio), int((h + 2 * pad) * ratio)
    pm = QPixmap(W, H)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(ratio, ratio)
    page = QRectF(pad, pad, width, h)
    # Leuchten in Akzentfarbe + Schatten
    glow = QColor(accent)
    for i in range(6, 0, -1):
        glow.setAlpha(14)
        path = QPainterPath()
        path.addRoundedRect(page.adjusted(-i, -i + 2, i, i + 2), 6 + i, 6 + i)
        p.fillPath(path, glow)
    path = QPainterPath()
    path.addRoundedRect(page, 5, 5)
    p.fillPath(path, QColor("#FFFFFF"))
    p.setClipPath(path)
    if img is not None and not img.isNull():
        p.drawImage(page, img.scaled(int(width * ratio * 2), int(h * ratio * 2),
                                     Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                     Qt.TransformationMode.SmoothTransformation))
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#D9D4CA"))
        for i, w in enumerate((0.7, 0.5, 0.62, 0.4, 0.55)):
            p.drawRoundedRect(QRectF(pad + 10, pad + 16 + i * 14, (width - 20) * w, 6), 3, 3)
        p.setBrush(QColor(accent))
        p.drawRoundedRect(QRectF(pad + width - 34, pad + h - 22, 24, 8), 4, 4)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


class SheetFlight(QLabel):
    """Fliegt auf einer Bogenbahn von start nach end, wird dabei kleiner, dreht sich leicht und blendet aus."""

    def __init__(self, parent: QWidget, pix: QPixmap, start: QPointF, end: QPointF, duration: int,
                 on_land=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.pix = pix
        self.start_pt, self.end_pt = start, end
        self.on_land = on_land
        # Kontrollpunkt: hoher Bogen nach oben-links (die Seitenleiste liegt links)
        mid_x = (start.x() + end.x()) / 2
        top = min(start.y(), end.y()) - 160
        self.ctrl = QPointF(mid_x, top)
        self.opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity)
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(duration)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._land)
        self._step(0.0)
        self.show()
        self.raise_()

    def start(self):
        self.anim.start()

    def _step(self, t: float):
        t = float(t)
        a, b, c = self.start_pt, self.ctrl, self.end_pt
        x = (1 - t) ** 2 * a.x() + 2 * (1 - t) * t * b.x() + t ** 2 * c.x()
        y = (1 - t) ** 2 * a.y() + 2 * (1 - t) * t * b.y() + t ** 2 * c.y()
        scale = 1.0 - 0.72 * t                    # schrumpft auf ~28 %
        angle = -10 + 26 * math.sin(t * math.pi * 0.9)
        tr = QTransform().rotate(angle)
        src = self.pix
        dpr = src.devicePixelRatio()
        w = max(4, int(src.width() * scale))
        h = max(4, int(src.height() * scale))
        pm = src.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pm = pm.transformed(tr, Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        self.setPixmap(pm)
        lw, lh = pm.width() / dpr, pm.height() / dpr
        self.setGeometry(int(x - lw / 2), int(y - lh / 2), int(lw) + 1, int(lh) + 1)
        self.opacity.setOpacity(1.0 if t < 0.8 else max(0.0, 1.0 - (t - 0.8) / 0.2))

    def _land(self):
        if self.on_land:
            self.on_land()
        self.deleteLater()
