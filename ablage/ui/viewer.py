"""Dokument-Viewer innerhalb von REO: PDF (alle Seiten, Zoom), Bilder, Notizen/Text.

Öffnet sich als Ebene über dem ganzen Fenster. Esc schließt, + / − zoomen, 0 = Breite einpassen.
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from ..extract import IMAGE_EXT, PDF_EXT
from . import theme


class DocViewer(QFrame):
    """Vollflächige Ebene mit Werkzeugleiste und Inhalt."""
    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("viewer")
        self.hide()
        self._zoom = 1.0
        self._img: QImage | None = None
        self._pdf = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("viewerBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 10, 14, 10)
        bl.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("sectionTitle")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bl.addWidget(self.title, 1)
        self.page_lbl = QLabel("")
        self.page_lbl.setObjectName("muted")
        bl.addWidget(self.page_lbl)

        def btn(text, tip, slot, obj=""):
            b = QPushButton(text)
            b.setToolTip(tip)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(slot)
            bl.addWidget(b)
            return b
        btn("−", "Verkleinern (−)", lambda: self._zoom_by(1 / 1.2))
        self.zoom_lbl = QLabel("100 %")
        self.zoom_lbl.setObjectName("muted")
        self.zoom_lbl.setMinimumWidth(52)
        self.zoom_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(self.zoom_lbl)
        btn("+", "Vergrößern (+)", lambda: self._zoom_by(1.2))
        btn("Breite", "An die Breite anpassen (0)", self._fit_width)
        btn("Extern öffnen", "Mit dem Standardprogramm von Windows öffnen", self._open_external)
        btn("Schließen", "Schließen (Esc)", self.close_viewer, "cream")
        lay.addWidget(bar)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        # PDF
        from PySide6.QtPdfWidgets import QPdfView
        self.pdf_view = QPdfView()
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf_view.setPageSpacing(18)
        self.pdf_view.pageNavigator().currentPageChanged.connect(self._page_changed)
        self.stack.addWidget(self.pdf_view)
        # Bild
        self.img_area = QScrollArea()
        self.img_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_label = QLabel()
        self.img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_area.setWidget(self.img_label)
        self.img_area.setWidgetResizable(False)
        self.stack.addWidget(self.img_area)
        # Text / Notiz
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setObjectName("viewerText")
        self.stack.addWidget(self.text)

        for key, fn in (("Escape", self.close_viewer), ("+", lambda: self._zoom_by(1.2)),
                        ("=", lambda: self._zoom_by(1.2)), ("-", lambda: self._zoom_by(1 / 1.2)),
                        ("0", self._fit_width)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        parent.installEventFilter(self)
        self._path: Path | None = None

    # ------------------------------------------------------------ öffnen / schließen
    def open(self, path: Path, title: str = ""):
        self._path = Path(path)
        self.title.setText(title or self._path.stem)
        ext = self._path.suffix.lower()
        self.page_lbl.setText("")
        pal = theme.current(self.window().lib.settings.theme) if hasattr(self.window(), "lib") else theme.DARK
        if ext in PDF_EXT:
            from PySide6.QtPdf import QPdfDocument
            from PySide6.QtPdfWidgets import QPdfView
            self._pdf = QPdfDocument(self)
            self._pdf.load(str(self._path))
            self.pdf_view.setDocument(self._pdf)
            p = self.pdf_view.palette()
            p.setColor(QPalette.ColorRole.Dark, QColor(pal.side))
            p.setColor(QPalette.ColorRole.Window, QColor(pal.side))
            self.pdf_view.setPalette(p)
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self._zoom = 1.0
            self.zoom_lbl.setText("passend")
            self._page_changed(0)
            self.stack.setCurrentWidget(self.pdf_view)
        elif ext in IMAGE_EXT:
            from ..extract import load_image
            self._img = load_image(self._path)
            self.stack.setCurrentWidget(self.img_area)
            self._fit_width()
        else:
            try:
                txt = self._path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                txt = "(Datei kann nicht gelesen werden)"
            self.text.setPlainText(txt)
            self.stack.setCurrentWidget(self.text)
            self.zoom_lbl.setText("")
        self._sync_geometry()
        self.show()
        self.raise_()
        self.setFocus()

    def close_viewer(self):
        self.hide()
        if self._pdf is not None:
            self.pdf_view.setDocument(None)
            self._pdf.close()
            self._pdf.deleteLater()
            self._pdf = None
        self._img = None
        self.closed.emit()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize and self.isVisible():
            self._sync_geometry()
        return False

    def _sync_geometry(self):
        self.setGeometry(self.parentWidget().rect())
        if self.stack.currentWidget() is self.img_area and self._img is not None:
            self._show_image()

    # ------------------------------------------------------------ Zoom
    def _zoom_by(self, f: float):
        if self.stack.currentWidget() is self.pdf_view:
            from PySide6.QtPdfWidgets import QPdfView
            cur = self.pdf_view.zoomFactor() if self.pdf_view.zoomMode() == QPdfView.ZoomMode.Custom else \
                self._current_fit_factor()
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
            self._zoom = max(0.25, min(6.0, cur * f))
            self.pdf_view.setZoomFactor(self._zoom)
            self.zoom_lbl.setText(f"{round(self._zoom * 100)} %")
        elif self.stack.currentWidget() is self.img_area and self._img is not None:
            self._zoom = max(0.05, min(8.0, self._zoom * f))
            self._show_image()
        elif self.stack.currentWidget() is self.text:
            font = self.text.font()
            font.setPointSizeF(max(7, min(40, font.pointSizeF() * f)))
            self.text.setFont(font)

    def _current_fit_factor(self) -> float:
        """Ungefähren Zoomfaktor der Breiten-Einpassung schätzen (für den Wechsel zu „Custom“)."""
        if self._pdf is None or self._pdf.pageCount() == 0:
            return 1.0
        pts = self._pdf.pagePointSize(0)
        px_per_pt = self.logicalDpiX() / 72
        return max(0.25, (self.pdf_view.viewport().width() - 40) / (pts.width() * px_per_pt))

    def _fit_width(self):
        if self.stack.currentWidget() is self.pdf_view:
            from PySide6.QtPdfWidgets import QPdfView
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.zoom_lbl.setText("passend")
        elif self._img is not None and not self._img.isNull():
            avail = max(100, self.img_area.viewport().width() - 40)
            self._zoom = min(avail / self._img.width(), 2.0)  # an die Breite, höchstens doppelt so groß
            self._show_image()

    def _show_image(self):
        if self._img is None or self._img.isNull():
            self.img_label.setText("Bild kann nicht angezeigt werden")
            return
        dpr = self.devicePixelRatioF()
        w = max(1, int(self._img.width() * self._zoom))
        pm = QPixmap.fromImage(self._img.scaledToWidth(int(w * dpr), Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        self.img_label.setPixmap(pm)
        self.img_label.resize(pm.size() / dpr)
        self.zoom_lbl.setText(f"{round(self._zoom * 100)} %")

    def _page_changed(self, page: int):
        if self._pdf is not None and self._pdf.pageCount() > 1:
            self.page_lbl.setText(f"Seite {page + 1} / {self._pdf.pageCount()}")
        else:
            self.page_lbl.setText("")

    def _open_external(self):
        if self._path:
            try:
                os.startfile(str(self._path))  # noqa: S606
            except OSError:
                pass
