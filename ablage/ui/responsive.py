"""Bausteine für ein Layout, das sich der Fenstergröße anpasst.

FlowLayout   – Elemente nebeneinander, brechen in die nächste Zeile um, wenn der Platz nicht reicht.
CardGrid     – Karten in 1…n Spalten, je nach verfügbarer Breite (Raster oder „Mauerwerk“).
wrap_label   – Label mit Zeilenumbruch, das sich nicht breiter macht als nötig.
FitLabel     – große Zahl, die ihre Schrift verkleinert statt das Fenster breiter zu machen.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLayout, QSizePolicy, QVBoxLayout, QWidget


class FlowLayout(QLayout):
    def __init__(self, parent=None, hspacing: int = 14, vspacing: int = 6):
        super().__init__(parent)
        self._items = []
        self._h, self._v = hspacing, vspacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        line: list = []

        def place():
            # Elemente einer Zeile senkrecht mittig ausrichten (Titel, Auswahl und Knopf auf einer Linie)
            if not test:
                for item, px, sz_ in line:
                    item.setGeometry(QRect(QPoint(px, y + (line_h - sz_.height()) // 2), sz_))
            line.clear()

        for it in self._items:
            if it.widget() is not None and not it.widget().isVisibleTo(it.widget().parentWidget()):
                continue
            sz = it.sizeHint()
            if x + sz.width() > r.right() + 1 and line_h > 0:
                place()
                x, y = r.x(), y + line_h + self._v
                line_h = 0
            line.append((it, x, sz))
            x += sz.width() + self._h
            line_h = max(line_h, sz.height())
        place()
        return y + line_h - rect.y() + m.bottom()


def flow(*widgets, hspacing: int = 14, vspacing: int = 6) -> QWidget:
    w = QWidget()
    fl = FlowLayout(w, hspacing, vspacing)
    for x in widgets:
        fl.addWidget(x)
    w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    return w


def wrap_label(text: str = "", obj: str = "hint") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(obj)
    lab.setWordWrap(True)
    lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    lab.setMinimumWidth(0)
    return lab


class _EmptyHint(QLabel):
    def __init__(self, view):
        super().__init__(view.viewport())
        self.setObjectName("emptyHint")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        view.viewport().installEventFilter(self)

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.Type.Resize:
            self._place()
        return False

    def _place(self):
        vp = self.parentWidget()
        w = min(460, vp.width() - 40)
        self.setFixedWidth(max(120, w))
        self.adjustSize()
        self.move((vp.width() - self.width()) // 2, max(16, (vp.height() - self.height()) // 3))


def set_empty_hint(view, text: str):
    """Freundlicher Hinweis mitten in einer leeren Tabelle/Liste (leerer Text = ausblenden)."""
    hint = getattr(view, "_empty_hint", None)
    if hint is None:
        hint = view._empty_hint = _EmptyHint(view)
    hint.setText(text)
    hint.setVisible(bool(text))
    if text:
        hint._place()
        hint.raise_()


class FitLabel(QLabel):
    """Einzeilige Kennzahl: zeichnet sich kleiner, wenn die Karte schmal wird (bis 55 %), statt Nachbarn
    oder das Fenster zu verdrängen."""

    def minimumSizeHint(self):
        return QSize(48, super().minimumSizeHint().height())

    def sizeHint(self):
        sh = super().sizeHint()
        return QSize(min(sh.width(), 140), sh.height())

    def paintEvent(self, _e):
        p = QPainter(self)
        f = self.font()
        text = self.text()
        w = QFontMetricsF(f).horizontalAdvance(text)
        avail = self.contentsRect().width()
        if w > avail > 0:
            f.setPointSizeF(max(f.pointSizeF() * 0.55, f.pointSizeF() * avail / w))
        p.setFont(f)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.contentsRect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        p.end()


class CardGrid(QWidget):
    """Karten in so vielen Spalten, wie bei min_col Pixeln Mindestbreite hineinpassen (höchstens max_cols).
    masonry=True: jede Karte kommt in die gerade kürzeste Spalte (für unterschiedlich hohe Karten);
    sonst zeilenweise wie ein Raster (für gleich hohe Kennzahl-Karten)."""

    def __init__(self, min_col: int = 360, max_cols: int = 2, spacing: int = 14, masonry: bool = False):
        super().__init__()
        self.min_col, self.max_cols, self.spacing, self.masonry = min_col, max_cols, spacing, masonry
        self.cards: list[QWidget] = []
        self._cols = 0
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._inner: QWidget | None = None
        self._t = QTimer(self, singleShot=True, interval=0, timeout=self._relayout)

    def add(self, w: QWidget):
        self.cards.append(w)
        w.setParent(self)
        self._cols = 0
        self._t.start()

    def addWidget(self, w: QWidget, *_):     # wie QHBoxLayout.addWidget – Karten-Code bleibt unverändert
        self.add(w)

    def relayout(self):
        """Nach dem Ein-/Ausblenden von Karten neu verteilen."""
        self._cols = 0
        self._t.start()

    def _visible(self) -> list[QWidget]:
        return [c for c in self.cards if not c.isHidden()]

    def columns_for(self, width: int) -> int:
        n = len(self._visible()) or 1
        return max(1, min(self.max_cols, n, (width + self.spacing) // (self.min_col + self.spacing)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.columns_for(self.width()) != self._cols:
            self._t.start()

    def showEvent(self, e):
        super().showEvent(e)
        self._t.start()

    def _relayout(self):
        cols = self.columns_for(self.width() or self.min_col)
        if cols == self._cols and self._inner is not None:
            return
        self._cols = cols
        inner = QWidget(self)
        if self.masonry and cols > 1:
            row = QHBoxLayout(inner)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(self.spacing)
            colw = (max(self.width(), self.min_col) - (cols - 1) * self.spacing) // cols
            vs, hs = [], [0] * cols
            for _ in range(cols):
                v = QVBoxLayout()
                v.setSpacing(self.spacing)
                v.setContentsMargins(0, 0, 0, 0)
                row.addLayout(v, 1)
                vs.append(v)
            for c in self._visible():
                i = hs.index(min(hs))
                vs[i].addWidget(c)
                h = c.heightForWidth(colw) if c.hasHeightForWidth() else -1
                hs[i] += (h if h > 0 else c.sizeHint().height()) + self.spacing
            for v in vs:
                v.addStretch(1)
        else:
            g = QGridLayout(inner)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(self.spacing)
            for i, c in enumerate(self._visible()):
                g.addWidget(c, i // cols, i % cols)
            for c in range(cols):
                g.setColumnStretch(c, 1)
        for c in self.cards:      # ausgeblendete Karten mitnehmen, sonst würden sie mit dem alten Raster gelöscht
            if c.isHidden():
                c.setParent(inner)
                c.hide()
        old = self._inner
        self._box.addWidget(inner)
        self._inner = inner
        if old is not None:
            self._box.removeWidget(old)
            old.deleteLater()
        self.updateGeometry()
