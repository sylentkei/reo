"""Hauptfenster: Seitenleiste · Eingang · Dokumente · Steuern."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QProcess, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPainterPath, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, __version__, tax
from ..library import Library
from ..suggest import fmt_money
from ..watcher import FolderWatcher
from . import theme
from .detail import DetailPanel, show_in_explorer
from .extras import DocList, NavList, NoteDialog, ReminderDialog, fmt_when, list_pdf, repeat_label
from .settings_dialog import SettingsDialog
from .tax_view import TaxView
from .invoices_view import InvoicesView

ROLE_DOC = Qt.ItemDataRole.UserRole
ROLE_SNIP = Qt.ItemDataRole.UserRole + 1
ROLE_INBOX = Qt.ItemDataRole.UserRole + 2
ROLE_NAV = Qt.ItemDataRole.UserRole + 2


def _parents(rel: str) -> list[str]:
    """'a/b/c' -> ['a/b', 'a'] (nächster zuerst)."""
    parts = rel.split("/")
    return ["/".join(parts[:i]) for i in range(len(parts) - 1, 0, -1)]


def _de_date(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(iso) == 10 else iso or ""


class ElideLabel(QLabel):
    """Überschrift, die bei schmalem Fenster mit „…“ endet, statt hart abgeschnitten zu werden
    (der volle Text steht dann im Tooltip)."""

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, e):
        p = QPainter(self)
        fm = QFontMetrics(self.font())
        full = self.text()
        if self.font().capitalization() == QFont.Capitalization.AllUppercase:
            full = full.upper()
        shown = fm.elidedText(full, Qt.TextElideMode.ElideRight, self.contentsRect().width())
        tip = self.text() if shown != full else ""
        if self.toolTip() != tip:
            self.setToolTip(tip)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        p.drawText(self.contentsRect(), int(self.alignment() | Qt.AlignmentFlag.AlignVCenter), shown)


class DocDelegate(QStyledItemDelegate):
    """Zweizeilige Dokumentzeile: Firma · Art  …  Betrag / Datum · Ordner · Tags."""

    def __init__(self, pal_getter, tax_on=lambda: True):
        super().__init__()
        self.pal = pal_getter
        self.tax_on = tax_on

    def sizeHint(self, option, index):
        return QSize(200, int(64 * theme.k()))

    def paint(self, p: QPainter, option, index):
        d = index.data(ROLE_DOC)
        if d is None:
            return
        c = self.pal()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(8, 2, -8, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hover:
            path = QPainterPath()
            path.addRoundedRect(r, theme.rad(10, 16), theme.rad(10, 16))
            p.fillPath(path, QColor(c.selected if selected else c.hover))
        kk = theme.k()
        inner = r.adjusted(14, int(9 * kk), -14, -int(9 * kk))
        base = theme.font()
        base.setPointSizeF(10.2 * kk)
        title_f = QFont(base)
        title_f.setWeight(QFont.Weight.Bold)
        small = QFont(base)
        small.setPointSizeF(8.8 * kk)

        amount = fmt_money(d.amount, d.currency) if d.amount is not None else ""
        p.setFont(title_f)
        fm = QFontMetrics(title_f)
        aw = fm.horizontalAdvance(amount) + 8 if amount else 0
        title = d.company or d.title
        p.setPen(QColor(c.text))
        p.drawText(QRect(inner.left(), inner.top(), inner.width() - aw, int(20 * kk)), Qt.AlignmentFlag.AlignLeft |
                   Qt.AlignmentFlag.AlignVCenter, fm.elidedText(title, Qt.TextElideMode.ElideRight, inner.width() - aw))
        if amount:
            p.drawText(QRect(inner.right() - aw, inner.top(), aw, int(20 * kk)),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, amount)

        p.setFont(small)
        sfm = QFontMetrics(small)
        y2 = inner.top() + int(25 * kk)
        ph = int(19 * kk)

        def pill(x, text, hex_color, right=False) -> int:
            """Zeichnet eine farbige Marke; gibt die Breite zurück."""
            w = sfm.horizontalAdvance(text) + 16
            rect = QRect(x - w if right else x, y2, w, ph)
            bg, fg = theme.pill_colors(hex_color, c)
            path = QPainterPath()
            path.addRoundedRect(rect, theme.rad(ph / 2, ph / 2), theme.rad(ph / 2, ph / 2))
            p.fillPath(path, bg)
            p.setPen(fg)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
            return w

        x_left = inner.left()
        doctype_w = sfm.horizontalAdvance(d.doctype) + 16 + 8 if d.doctype else 0
        # rechts: Marken von rechts nach links (Tags ganz rechts). Jede hat einen Rang: Wird das Fenster schmal,
        # fallen zuerst die unwichtigen weg – statt sich zu überlappen oder über die Art-Marke zu rutschen.
        marks: list[tuple[str, str, int]] = []          # (Text, Farbe, Rang: klein = wichtig)
        for i, t in enumerate(reversed(d.tags[:2])):
            marks.append((t, theme.hue_for(t), 5 + i))
        if d.remind_at and not (getattr(d, "direction", "") == "out"
                                and (getattr(d, "remind_note", "") or "").startswith("Bezahlt? ")):
            from datetime import datetime as _dt
            due = d.remind_at <= _dt.now().strftime("%Y-%m-%dT%H:%M")
            marks.append((("fällig " if due else "⏰ ") + fmt_when(d.remind_at), c.accent if due else c.faint,
                          2 if due else 4))
        if d.missing:
            marks.append(("Datei fehlt", c.danger, 0))
        if getattr(d, "direction", "") == "out":
            from datetime import date as _date
            due = getattr(d, "due_date", "")
            if getattr(d, "paid_date", ""):
                marks.append(("bezahlt", theme.HUES["green"], 1))
            elif due and due < _date.today().isoformat():
                marks.append(("überfällig", c.danger, 1))
            else:
                marks.append(("offen", theme.HUES["amber"], 1))
        if d.tax_relevant and self.tax_on():
            cat = tax.short_label(d.tax_category) if d.tax_category else f"Steuer {d.tax_year or ''}"
            col = theme.category_color(d.tax_category) if d.tax_category else c.faint
            marks.append((cat, col, 3))
        widths = [sfm.horizontalAdvance(t) + 16 + 5 for t, _, _ in marks]
        budget = inner.width() - int(70 * kk)            # etwas Platz für Datum/Ordner bleibt immer
        show_type = bool(d.doctype)
        while marks and sum(widths) + (doctype_w if show_type else 0) > budget:
            worst = max(range(len(marks)), key=lambda j: marks[j][2])
            if show_type and marks[worst][2] < 3:          # bevor Status/Fehler verschwinden: Art-Marke weg
                show_type = False
                continue
            del marks[worst], widths[worst]
        if show_type and doctype_w > budget:
            show_type = False
        if show_type:
            x_left += pill(x_left, d.doctype, theme.type_color(d.doctype)) + 8
        x_right = inner.right()
        for text, col, _ in marks:
            x_right -= pill(x_right, text, col, right=True) + 5

        snip = index.data(ROLE_SNIP)
        if snip:
            line2 = snip.replace("\n", " ")
        else:
            folder = str(Path(d.relpath).parent).replace(".", "") if "/" in d.relpath else ""
            line2 = "  ·  ".join(b for b in (_de_date(d.doc_date), folder) if b)
        p.setPen(QColor(c.muted))
        avail = x_right - x_left - 6
        if avail > 20:
            p.drawText(QRect(x_left, y2, avail, ph), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       sfm.elidedText(line2, Qt.TextElideMode.ElideRight, avail))
        p.restore()


class InboxDelegate(QStyledItemDelegate):
    """Eingangszeile wie in der Dokumentliste: Firma … Betrag / Art-Schild · Dateiname."""

    def __init__(self, pal_getter):
        super().__init__()
        self.pal = pal_getter

    def sizeHint(self, option, index):
        return QSize(200, int(64 * theme.k()))

    def paint(self, p: QPainter, option, index):
        info = index.data(ROLE_INBOX)
        if not info:
            return super().paint(p, option, index)
        c = self.pal()
        d = info["doc"]
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(4, 2, -4, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            path = QPainterPath()
            path.addRoundedRect(r, theme.rad(10, 16), theme.rad(10, 16))
            p.fillPath(path, QColor(c.selected if selected else c.hover))
        kk = theme.k()
        inner = r.adjusted(12, int(9 * kk), -12, -int(9 * kk))
        base = theme.font()
        base.setPointSizeF(10.2 * kk)
        title_f = QFont(base)
        title_f.setWeight(QFont.Weight.Bold)
        small = QFont(base)
        small.setPointSizeF(8.8 * kk)
        fm, sfm = QFontMetrics(title_f), QFontMetrics(small)

        amount = fmt_money(d.amount, d.currency) if d is not None and d.amount is not None else ""
        p.setFont(title_f)
        aw = fm.horizontalAdvance(amount) + 8 if amount else 0
        title = (d.company if d is not None else "") or Path(info["name"]).stem
        # schmale Spalte: lieber den ganzen Firmennamen zeigen und den Betrag in die zweite Zeile setzen
        amount_below = bool(amount) and fm.horizontalAdvance(title) > inner.width() - aw
        tw = inner.width() if amount_below else inner.width() - aw
        p.setPen(QColor(c.text if d is not None else c.faint))
        p.drawText(QRect(inner.left(), inner.top(), tw, int(20 * kk)),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, tw))
        if amount and not amount_below:
            p.drawText(QRect(inner.right() - aw, inner.top(), aw, int(20 * kk)),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, amount)

        p.setFont(small)
        y2 = inner.top() + int(25 * kk)
        ph = int(19 * kk)

        def pill(x, text, hex_color, right=False) -> int:
            w = sfm.horizontalAdvance(text) + 16
            rect = QRect(x - w if right else x, y2, w, ph)
            bg, fg = theme.pill_colors(hex_color, c)
            path = QPainterPath()
            path.addRoundedRect(rect, theme.rad(ph / 2, ph / 2), theme.rad(ph / 2, ph / 2))
            p.fillPath(path, bg)
            p.setPen(fg)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
            return w

        x_left, x_right = inner.left(), inner.right()
        if amount_below:
            amt_f = QFont(small)
            amt_f.setWeight(QFont.Weight.Bold)
            p.setFont(amt_f)
            p.setPen(QColor(c.text))
            aw2 = QFontMetrics(amt_f).horizontalAdvance(amount) + 4
            p.drawText(QRect(x_right - aw2, y2, aw2, ph), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       amount)
            x_right -= aw2 + 6
            p.setFont(small)
        # Marken nur zeichnen, solange sie passen (schmale Fenster: nichts überlappt)
        def fits(text: str) -> bool:
            return x_right - (sfm.horizontalAdvance(text) + 21) >= x_left + int(40 * kk)
        if info["warn"] and fits(f"⚠ {info['warn']}"):
            x_right -= pill(x_right, f"⚠ {info['warn']}", c.danger, right=True) + 5
        if info["auto"] and fits("auto"):
            x_right -= pill(x_right, "auto", theme.HUES["green"], right=True) + 5
        if d is not None and d.doctype and x_left + sfm.horizontalAdvance(d.doctype) + 24 <= x_right:
            x_left += pill(x_left, d.doctype, theme.type_color(d.doctype)) + 8
        if d is None:
            line2 = "wird gelesen …"
        else:
            line2 = "  ·  ".join(b for b in (_de_date(d.doc_date), info["name"]) if b)
        p.setPen(QColor(c.muted))
        avail = x_right - x_left - 6
        if d is not None and sfm.horizontalAdvance(line2) > avail:
            # lieber das Datum ganz zeigen als „08.10.202…“
            date = _de_date(d.doc_date)
            line2 = date if sfm.horizontalAdvance(date) <= avail else ""
        if avail > 20:
            p.drawText(QRect(x_left, y2, avail, ph), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       sfm.elidedText(line2, Qt.TextElideMode.ElideRight, avail))
        p.restore()


def _dir_icon(kind: str, color: str, size: int):
    """Kräftige Richtungssymbole: Pfeil hinein (eingehend), hinaus (ausgehend), beide."""
    from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPen, QPixmap
    scr = QApplication.primaryScreen()
    ratio = scr.devicePixelRatio() if scr else 1.0
    pm = QPixmap(round(size * ratio), round(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), max(1.6, size * 0.1), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
               Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = size
    tray = QPainterPath()                       # Ablage-Schale unten
    tray.moveTo(s * 0.2, s * 0.62)
    tray.lineTo(s * 0.2, s * 0.8)
    tray.lineTo(s * 0.8, s * 0.8)
    tray.lineTo(s * 0.8, s * 0.62)

    def arrow(x, y0, y1):
        p.drawLine(QPointF(x, y0), QPointF(x, y1))
        d = s * 0.13 * (1 if y1 > y0 else -1)
        p.drawLine(QPointF(x, y1), QPointF(x - abs(d), y1 - d))
        p.drawLine(QPointF(x, y1), QPointF(x + abs(d), y1 - d))
    if kind == "in":
        p.drawPath(tray)
        arrow(s * 0.5, s * 0.16, s * 0.6)
    elif kind == "out":
        p.drawPath(tray)
        arrow(s * 0.5, s * 0.6, s * 0.16)
    else:
        arrow(s * 0.34, s * 0.2, s * 0.78)
        arrow(s * 0.66, s * 0.78, s * 0.2)
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    _backup_done = Signal(str)

    def __init__(self, lib: Library):
        super().__init__()
        theme.load_fonts()
        self._backup_done.connect(self._on_backup_done)
        self.lib = lib
        self.s = lib.settings
        self.pal = theme.current(self.s.theme)
        self.setWindowTitle(f"{APP_NAME} – Rechnungen einfach organisieren")
        self.setWindowIcon(theme.app_icon())
        # Startgröße an den Bildschirm anpassen (kleine Laptops, hohe Skalierung)
        avail = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1360, int(avail.width() * 0.94)), min(860, int(avail.height() * 0.92)))
        self.setMinimumSize(min(640, avail.width()), min(460, avail.height()))
        self.setAcceptDrops(True)
        self._filter: tuple[str, str | None] = ("all", None)
        # Signale (aus Worker-Threads -> entprellt im GUI-Thread)
        self._t_docs = QTimer(self, singleShot=True, interval=150, timeout=self._on_docs_changed)
        self._t_inbox = QTimer(self, singleShot=True, interval=120, timeout=self.refresh_inbox)
        self._t_search = QTimer(self, singleShot=True, interval=220, timeout=self.refresh_docs)

        central = QWidget()
        self.setCentralWidget(central)
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_inbox())    # 0
        self.stack.addWidget(self._build_docs())     # 1
        self.taxview = TaxView(lib, lambda: self.pal)
        self.taxview.open_doc.connect(self.show_doc)
        self.stack.addWidget(self._scrollable(self.taxview))            # 2
        self.invoices = InvoicesView(lib, lambda: self.pal)
        self.invoices.open_doc.connect(self.show_doc)
        self.invoices.view_doc.connect(self._view_doc_id)
        self.invoices.add_files.connect(self._import_outgoing)
        self.stack.addWidget(self._scrollable(self.invoices))           # 3
        from .insights_view import InsightsView
        self.insights = InsightsView(lib, lambda: self.pal)
        self.insights.open_doc.connect(self.show_doc)
        self.stack.addWidget(self._scrollable(self.insights))           # 4

        self.overlay = QFrame(central)
        self.overlay.setObjectName("dropOverlay")
        ol = QVBoxLayout(self.overlay)
        ico = QLabel(theme.IC["upload"])
        ico.setObjectName("emptyIcon")
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt = QLabel(f"Loslassen – {APP_NAME} liest die Dokumente und schlägt Namen und Ordner vor")
        txt.setObjectName("sectionTitle")
        txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ol.addStretch(1)
        ol.addWidget(ico)
        ol.addWidget(txt)
        ol.addStretch(1)
        self.overlay.hide()

        # eigener Dokument-Viewer (Doppelklick)
        from .viewer import DocViewer
        self.viewer = DocViewer(central)
        self.detail.viewer_cb = self.open_viewer
        self.filer.viewer_cb = self.open_viewer

        self.busy_lbl = QLabel("")
        self.busy_lbl.setObjectName("muted")
        self.statusBar().addPermanentWidget(self.busy_lbl)
        self.statusBar().setSizeGripEnabled(False)
        # Statusleiste nur zeigen, wenn es etwas zu sagen gibt
        self.statusBar().messageChanged.connect(lambda *_: self._status_vis())
        self.statusBar().hide()

        lib.docs_changed.connect(self._t_docs.start)
        lib.inbox_changed.connect(self._t_inbox.start)
        lib.status.connect(lambda m: self.statusBar().showMessage(m, 7000))
        lib.busy.connect(self._on_busy)

        self.watcher = FolderWatcher()
        self.watcher.found.connect(lambda p: self.lib.add_paths([p], origin="watch"))
        self.watcher.set_folders(self.s.watch_folders)

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.add_files)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._palette)

        try:
            QApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        except Exception:
            pass
        if self.s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.s.window_geometry.encode()))
        self.apply_theme()
        self._apply_features()
        self.refresh_sidebar()
        self.refresh_docs()
        self.refresh_inbox()
        self.apply_tax_enabled()
        self._select_nav(("all", None) if not self.lib.inbox() else ("inbox", None))
        QTimer.singleShot(800, self.lib.rescan)
        self._setup_tray()
        self._notified: set[tuple[int, str]] = set()
        self._t_night = QTimer(self, interval=60_000, timeout=self._night_tick)
        self._t_night.start()
        self._t_remind = QTimer(self, interval=60_000, timeout=self._check_reminders)
        self._t_remind.start()
        QTimer.singleShot(3000, self._check_reminders)
        QTimer.singleShot(5000, self.lib.safety_backup)
        self._t_safety = QTimer(self, interval=6 * 3600_000, timeout=self.lib.safety_backup)
        self._t_safety.start()

    def _fit_add_btn(self):
        """Text des Hinzufügen-Knopfs so wählen, dass er nie abgeschnitten wird (jedes Design, jede Schrift)."""
        if getattr(self, "_compact", False):
            self.add_btn.setText("")
            return
        avail = self._side.width() - 20 - 16 - 40          # Ränder, Symbol, Innenabstand
        self.add_btn.ensurePolished()
        f = QFont(self.add_btn.font())
        f.setWeight(QFont.Weight.ExtraBold)                 # Stylesheet: font-weight 800
        fm = QFontMetrics(f)
        for text in ("  Dokumente hinzufügen", " Dokumente hinzufügen", "  Belege hinzufügen", "  Hinzufügen"):
            if fm.horizontalAdvance(text) <= avail:
                break
        self.add_btn.setText(text)

    # ================================================================ Aufbau
    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(236)
        self._side = side
        v = QVBoxLayout(side)
        v.setContentsMargins(10, 16, 10, 12)
        v.setSpacing(6)
        # REO-Logo im Sorasonic-Glitch-Stil (RE weiß, O orange)
        self.brand_logo = QLabel()
        self.brand_logo.setObjectName("brandLogo")
        self.brand_logo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.brand_logo.setToolTip(f"{APP_NAME} · Rechnungen einfach organisieren")
        v.addWidget(self.brand_logo)
        self.tagline = tagline = QLabel()
        tagline.setTextFormat(Qt.TextFormat.RichText)
        tagline.setObjectName("faint")
        tagline.setStyleSheet(f"font-family: '{theme.MONO}'; font-weight: 700; font-size: {theme.pt(6.5)};")
        tagline.setContentsMargins(7, 0, 0, 6)
        tagline.setToolTip("REO – Rechnungen einfach organisieren")
        v.addWidget(tagline)
        self.add_btn = QPushButton("  Dokumente hinzufügen")
        self.add_btn.setObjectName("primary")
        self.add_btn.clicked.connect(self.add_files)
        self.add_btn.setToolTip("Strg+O – oder Dateien einfach ins Fenster ziehen")
        v.addWidget(self.add_btn)
        # Handy-Scan gut sichtbar direkt unter „hinzufügen“ (nicht nur im Eingang)
        self.side_phone_btn = QPushButton("  Mit dem Handy scannen")
        self.side_phone_btn.setObjectName("sidePhone")
        self.side_phone_btn.setToolTip("QR-Code mit dem Handy scannen, Beleg fotografieren –\n"
                                       "er landet sofort im Eingang (gleiches WLAN)")
        self.side_phone_btn.clicked.connect(self._phone_scan)
        v.addWidget(self.side_phone_btn)
        v.addSpacing(6)
        self.nav = NavList()
        self.nav.setObjectName("nav")
        self.nav.docs_dropped.connect(self._docs_dropped_on_folder)
        self.nav.files_dropped.connect(self._files_dropped_on_folder)
        self.nav.setIconSize(QSize(30, 30))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.currentItemChanged.connect(self._nav_changed)
        self.nav.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.nav.customContextMenuRequested.connect(self._nav_menu)
        v.addWidget(self.nav, 1)
        self.settings_btn = QPushButton("  Einstellungen")
        self.settings_btn.setObjectName("ghost")
        self.settings_btn.setStyleSheet("text-align: left;")
        self.settings_btn.clicked.connect(self.open_settings)
        self.backup_btn = QPushButton("  Backup")
        self.backup_btn.setObjectName("ghost")
        self.backup_btn.setStyleSheet("text-align: left;")
        self.backup_btn.setToolTip("Ein Klick sichert alles: Dokumente, Ordner, Metadaten und Einstellungen (ZIP)")
        self.backup_btn.clicked.connect(self.make_backup)
        v.addWidget(self.backup_btn)
        v.addWidget(self.settings_btn)
        return side

    def make_backup(self):
        from datetime import date
        default = Path.home() / "Desktop" / f"{APP_NAME}-Backup-{date.today().isoformat()}.zip"
        fn, _ = QFileDialog.getSaveFileName(self, "Backup speichern", str(default), "ZIP-Archiv (*.zip)")
        if not fn:
            return
        dest = Path(fn)
        self.backup_btn.setEnabled(False)
        self.backup_btn.setText("  Backup läuft …")

        def job():
            try:
                self.lib.backup(dest, lambda i, n: self.lib.status.emit(f"Backup: {i} von {n} Dateien …"))
                size = dest.stat().st_size / 1e6
                self.lib.status.emit(f"Backup gespeichert: {dest.name} ({size:.1f} MB)")
                self._backup_done.emit(str(dest))
            except OSError as e:
                self.lib.status.emit(f"Backup fehlgeschlagen: {e}")
                self._backup_done.emit("")
        self.lib._start(job)

    def _on_backup_done(self, path: str):
        self.backup_btn.setEnabled(True)
        self.backup_btn.setText("  Backup")
        if path:
            show_in_explorer(Path(path))

    def _build_inbox(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        self.inbox_stack = QStackedWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.inbox_stack)

        # leer
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(1)
        ico = QLabel(theme.IC["inbox"])
        ico.setObjectName("emptyIcon")
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t = QLabel("Der Eingang ist leer")
        t.setObjectName("pageTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        st = QLabel(f"Zieh PDFs, Scans oder Fotos hierher. {APP_NAME} liest sie direkt auf deinem PC, schlägt Art, Firma,\n"
                    "Datum und Betrag vor und legt sie mit sauberem Namen in den richtigen Ordner.")
        st.setObjectName("muted")
        st.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b = QPushButton("Dateien auswählen …")
        b.clicked.connect(self.add_files)
        bw = QHBoxLayout()
        bw.addStretch(1)
        bw.addWidget(b)
        bw.addStretch(1)
        for w in (ico, t, st):
            el.addWidget(w)
        el.addSpacing(10)
        el.addLayout(bw)
        el.addStretch(2)
        self.inbox_stack.addWidget(empty)

        # Liste + Ablage-Panel
        work = QSplitter(Qt.Orientation.Horizontal)
        work.setHandleWidth(1)
        left = QWidget()
        self._inbox_left = left
        ll = QVBoxLayout(left)
        ll.setContentsMargins(16, 20, 8, 12)
        from .responsive import flow
        lt = QLabel("Eingang")
        lt.setObjectName("pageTitle")
        self.all_btn = QPushButton("  Auto-Orga")
        self.all_btn.setObjectName("primary")
        self.all_btn.setToolTip("Alle fertig gelesenen Dokumente automatisch in ihre Ordner sortieren\n"
                                "(unsichere bekommen den Tag „prüfen“)")
        self.all_btn.clicked.connect(self._auto_orga)
        self.phone_btn = QPushButton("  Handy-Scan")
        self.phone_btn.setToolTip("Beleg mit dem Handy fotografieren – landet direkt hier im Eingang")
        self.phone_btn.clicked.connect(self._phone_scan)
        ll.addWidget(flow(lt, self.all_btn, self.phone_btn, hspacing=14, vspacing=8))
        from .responsive import wrap_label
        self.inbox_hint = wrap_label("", "hint")
        ll.addWidget(self.inbox_hint)
        self.inbox_list = QListWidget()
        self.inbox_list.setObjectName("inboxList")
        self.inbox_list.setSpacing(2)
        self.inbox_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inbox_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.inbox_list.setItemDelegate(InboxDelegate(lambda: self.pal))
        self.inbox_list.setMouseTracking(True)
        self.inbox_list.currentItemChanged.connect(self._inbox_selected)
        ll.addWidget(self.inbox_list, 1)
        work.addWidget(left)
        self.filer = DetailPanel(self.lib, mode="file", horizontal=True)
        self.filer.filed.connect(self._after_file)
        self.filer.dismissed.connect(lambda *_: None)
        work.addWidget(self.filer)
        work.setSizes([330, 1000])
        work.setStretchFactor(1, 1)
        self._inbox_split = work
        self.inbox_stack.addWidget(work)
        return page

    def _build_docs(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(1)
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(16, 20, 12, 12)
        v.setSpacing(10)
        head = QHBoxLayout()
        self.docs_title = ElideLabel("Alle Dokumente")
        self.docs_title.setObjectName("pageTitle")
        self.docs_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.docs_title, 1)
        self.docs_count = QLabel("")
        self.docs_count.setObjectName("muted")
        head.addWidget(self.docs_count)
        v.addLayout(head)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Suchen – Firma, Inhalt, Tags, Notizen …   (Strg+F)")
        self.search.setClearButtonEnabled(True)
        self.search_action = QAction(self)
        self.search.addAction(self.search_action, QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._t_search_start)
        v.addWidget(self.search)
        self.docs = DocList(self.lib.path_of)
        self.docs.setObjectName("docList")
        self.docs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.docs.setMouseTracking(True)
        self.docs.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.docs.setItemDelegate(DocDelegate(lambda: self.pal, lambda: self.s.tax_enabled))
        self.docs.currentItemChanged.connect(self._doc_selected)
        self.docs.itemSelectionChanged.connect(self._selection_changed)
        self.docs.itemDoubleClicked.connect(self._doc_double_clicked)
        self.docs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.docs.customContextMenuRequested.connect(self._docs_menu)
        v.addWidget(self.docs, 1)

        self.selbar = QFrame()
        self.selbar.setObjectName("selectionBar")
        sb = QHBoxLayout(self.selbar)
        sb.setContentsMargins(14, 8, 8, 8)
        self.sel_lbl = QLabel("")
        sb.addWidget(self.sel_lbl, 1)
        self.sel_tax = QPushButton("Steuer-Kategorie …")
        self.sel_tax.clicked.connect(self._bulk_tax_menu)
        sb.addWidget(self.sel_tax)
        self.selbar.hide()
        v.addWidget(self.selbar)
        foot = QHBoxLayout()
        self.sum_lbl = QLabel("")
        self.sum_lbl.setObjectName("muted")
        foot.addWidget(self.sum_lbl, 1)
        self.pdf_btn = QPushButton("Liste als PDF …")
        self.pdf_btn.setObjectName("ghost")
        self.pdf_btn.clicked.connect(self._list_pdf)
        foot.addWidget(self.pdf_btn)
        v.addLayout(foot)

        # Liste oben, große Vorschau darunter, Infos rechts
        self.detail = DetailPanel(self.lib, mode="edit", horizontal=False, external_preview=True)
        self.detail.saved.connect(lambda *_: self._t_docs.start())
        self.detail.deleted.connect(self._t_docs.start)
        self.detail.setMinimumWidth(300)
        center = QSplitter(Qt.Orientation.Vertical)
        center.setHandleWidth(1)
        center.setChildrenCollapsible(False)
        center.addWidget(left)
        center.addWidget(self.detail.preview_host)
        center.setSizes([400, 450])
        split.addWidget(center)
        split.addWidget(self.detail)
        split.setSizes([760, 400])
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        self._docs_split = split
        return page

    def _t_search_start(self):
        self._t_search.start()

    # ================================================================ Theme
    def _effective_theme(self) -> str:
        """Gewähltes Design – oder abends das Nacht-Design (Einstellungen → Darstellung)."""
        s = self.s
        if s.night_theme:
            now = datetime.now().strftime("%H:%M")
            a, b = s.night_from or "20:00", s.night_to or "07:00"
            night = (a <= now < b) if a <= b else (now >= a or now < b)
            if night:
                return s.night_theme
        return s.theme

    def _night_tick(self):
        if self.s.night_theme and self._effective_theme() != getattr(self, "_shown_theme", None):
            self.apply_theme()

    def apply_theme(self):
        self._shown_theme = self._effective_theme()
        self.pal = theme.current(self._shown_theme, self.s.accent_color)
        theme.set_scale(self.s.ui_scale)
        if hasattr(self, "tagline"):
            self.tagline.setStyleSheet(f"font-family: '{theme.MONO}'; font-weight: 700; font-size: {theme.pt(6.5)};")
        QApplication.instance().setStyleSheet(theme.stylesheet(self.pal))
        # selbst gezeichnete Listen neu vermessen (Zeilenhöhe hängt von der Schriftgröße ab)
        if hasattr(self, "docs"):
            self.docs.reset()
            self.refresh_docs()
            self.refresh_inbox()
        theme.set_dark_titlebar(self, self.pal.dark)
        if hasattr(self, "_side"):
            self._compact = None          # Leistenbreite hängt von der Schriftgröße des Designs ab
            self._apply_responsive()
        self.add_btn.setIcon(theme.icon("add", self.pal.accent_fg, 16))
        self.side_phone_btn.setIcon(theme.tile_icon("phone", theme.HUES["teal"], 22, glow=False))
        self.side_phone_btn.setIconSize(QSize(22, 22))
        self.phone_btn.setIcon(theme.tile_icon("phone", theme.HUES["teal"], 18, glow=False))
        self._fit_add_btn()
        self.settings_btn.setIcon(theme.tile_icon("settings", theme.HUES["slate"], 26, glow=False))
        self.settings_btn.setIconSize(QSize(26, 26))
        self.backup_btn.setIcon(theme.tile_icon("package", theme.HUES["teal"], 26, glow=False))
        self.backup_btn.setIconSize(QSize(26, 26))
        acc = self.pal.accent
        self.tagline.setText("".join(f'<span style="color:{acc}">{w[0]}</span>{w[1:]} '
                                     for w in ("Rechnungen", "einfach", "organisieren")).strip())
        self._apply_brand()
        self.setWindowIcon(theme.app_icon())          # Taskleiste/Fenster in den Farben des Designs
        if getattr(self, "tray", None) is not None:
            self.tray.setIcon(theme.app_icon())
        # Seitentitel in Versalien wie auf sorasonic.eu
        from PySide6.QtWidgets import QLabel as _QL
        for lab in self.findChildren(_QL):
            if lab.objectName() in ("pageTitle", "monoLabel") or lab is self.tagline:
                f = lab.font()
                up = self.pal.upper_titles or lab.objectName() == "monoLabel" or lab is self.tagline
                f.setCapitalization(QFont.Capitalization.AllUppercase if up else QFont.Capitalization.MixedCase)
                f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 97 if lab.objectName() == "pageTitle" else 100)
                lab.setFont(f)
        self.search_action.setIcon(theme.icon("search", self.pal.muted, 18))
        self.refresh_sidebar()
        self.docs.viewport().update()
        if self.stack.currentIndex() == 2:
            self.taxview.reload()
        elif self.stack.currentIndex() == 3:
            self.invoices.reload()
        elif self.stack.currentIndex() == 4:
            self.insights.reload()

    def _on_busy(self, n: int):
        self.busy_lbl.setText(f"Liest {n} Dokument{'e' if n != 1 else ''} …  " if n else "")
        if not n and "wird gelesen" in self.statusBar().currentMessage():
            self.statusBar().clearMessage()      # fertig gelesen -> veraltete Meldung weg
        self._status_vis()

    def _status_vis(self):
        self.statusBar().setVisible(bool(self.statusBar().currentMessage() or self.busy_lbl.text()))

    @staticmethod
    def _scrollable(page: QWidget) -> QWidget:
        """Seite scrollt, wenn das Fenster zu niedrig ist – statt Inhalte zusammenzuquetschen."""
        from PySide6.QtWidgets import QScrollArea
        sa = QScrollArea()
        sa.setObjectName("pageScroll")
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(page)
        from PySide6.QtWidgets import QHeaderView
        for t in page.findChildren(QAbstractItemView):
            if not isinstance(t, QHeaderView):      # nur Tabellen/Listen, nicht deren Kopfzeilen
                t.setMinimumHeight(170)
        return sa

    def _own_logo(self):
        """Eigenes Logo aus den Einstellungen (zwischengespeichert), sonst None."""
        path = getattr(self.s, "own_logo", "") or ""
        try:
            key = (path, Path(path).stat().st_mtime) if path else None
        except OSError:
            key = None
        if key != getattr(self, "_own_logo_key", "x"):
            from . import brand
            self._own_logo_key = key
            self._own_logo_img = brand.load_custom(path) if key else None
        return self._own_logo_img

    def _apply_brand(self):
        dpr = self.devicePixelRatioF() or 1.0
        own = self._own_logo()
        if own is not None:
            from . import brand
            compact = getattr(self, "_compact", False)
            side_w = self._side.width() or 236
            if compact:
                pm = brand.custom_pixmap(own, self.pal, side_w - 16, 44, dpr)
            else:
                pm = brand.custom_pixmap(own, self.pal, side_w - 28, 64 * min(theme.k(), 1.15), dpr)
            self.brand_logo.setPixmap(pm)
            self.brand_logo.setContentsMargins(0, int(10 * theme.k()), 0, int(4 * theme.k()))
            return
        self.brand_logo.setContentsMargins(0, 0, 0, 0)
        if getattr(self, "_compact", False):
            self.brand_logo.setPixmap(theme.side_icon_pixmap(44, dpr))
        else:
            self.brand_logo.setPixmap(theme.side_logo_pixmap(int(96 * min(theme.k(), 1.15)), dpr,
                                                             light=not self.pal.dark))

    # ================================================================ Anpassung an die Fenstergröße
    COMPACT_BELOW = 1000     # schmaler: Seitenleiste nur mit Symbolen
    NARROW_BELOW = 1180      # schmaler: große Vorschau ausblenden (Doppelklick öffnet weiter den Viewer)
    LOW_BELOW = 640          # niedriger: ebenso

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_responsive()

    def _apply_responsive(self):
        if not hasattr(self, "nav"):
            return
        w, h = self.width(), self.height()
        compact = w < self.COMPACT_BELOW
        narrow = w < self.NARROW_BELOW or h < self.LOW_BELOW
        if compact != getattr(self, "_compact", None):
            self._compact = compact
            grow = max(1.0, theme.k() / 1.1)       # große Schrift (z.B. Senioren-Design) -> breitere Leiste
            self._side.setFixedWidth(int((72 if compact else 236) * grow))
            self.tagline.setVisible(not compact)
            self.brand_logo.setAlignment(Qt.AlignmentFlag.AlignCenter if compact
                                         else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self._fit_add_btn()
            self.backup_btn.setText("" if compact else "  Backup")
            self.side_phone_btn.setText("" if compact else "  Mit dem Handy scannen")
            self.settings_btn.setText("" if compact else "  Einstellungen")
            self.settings_btn.setToolTip("Einstellungen" if compact else "")
            # schmale Leiste: kein grauer Scrollbalken-Rest (Mausrad scrollt trotzdem)
            self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if compact
                                                else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self._apply_brand()
            self.refresh_sidebar()
        if narrow != getattr(self, "_narrow", None):
            self._narrow = narrow
            self.detail.preview_host.setVisible(not narrow)
            self.filer.set_compact(narrow)
        if hasattr(self, "_inbox_left"):
            # Eingangsliste breit genug für Firmennamen; bei wenig Platz darf sie schmaler werden
            self._inbox_left.setMinimumWidth(int((220 if narrow else 300) * max(1.0, theme.k() / 1.1)))
        if narrow:
            # wenig Breite: Formular rechts bekommt mehr als seine Mindestbreite
            avail = max(400, self.width() - self._side.width())
            self._docs_split.setSizes([int(avail * 0.46), int(avail * 0.54)])
            left = max(220, min(int(avail * 0.36), avail - 380))
            self._inbox_split.setSizes([left, avail - left])

    # ================================================================ Seitenleiste
    def _outgoing_tops(self) -> set[str]:
        """Oberste Ordner mit Kundenrechnungen: der Ordner aus dem Muster („Kundenrechnungen/{jahr}“)
        und alle Ordner, in denen überwiegend ausgehende Rechnungen liegen."""
        tops: set[str] = set()
        first = (self.s.out_folder_pattern or "").replace("\\", "/").split("/")[0].strip()
        if first and "{" not in first:
            tops.add(first)
        for top, (n_in, n_out) in self.lib.db.folder_directions().items():
            if n_out > n_in:
                tops.add(top)
        return tops

    def _folder_toggle_item(self, item: QListWidgetItem, mode: str):
        """Überschrift „Ordner“ mit Umschalter: eingehend · Kundenrechnungen · beides."""
        from PySide6.QtWidgets import QButtonGroup, QToolButton
        c = self.pal
        w = QWidget()
        w.setObjectName("folderToggle")
        w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        w.setStyleSheet("QWidget#folderToggle { background: transparent; }")
        lay = QHBoxLayout(w)
        side = int(20 * theme.k())
        item.setSizeHint(QSize(10, int(40 * theme.k())))
        # Knöpfe unten bündig auf Höhe der Überschrift (die Liste zeichnet den Text mit padding-top)
        lay.setContentsMargins(0, 0, int(14 * theme.k()), 1)
        lay.setAlignment(Qt.AlignmentFlag.AlignBottom)
        # Listeneinträge können breiter sein als der sichtbare Bereich -> Knöpfe am sichtbaren Rand halten
        vw = self.nav.viewport().width() or self._side.width()
        w.setMaximumWidth(max(120, vw - int(16 * theme.k())))
        lay.setSpacing(2)
        # Überschrift zeichnet die Liste selbst (gleiche Schrift wie „Angepinnt“, „Tags“) – hier nur die Knöpfe
        item.setText({"in": "EINGEHEND", "out": "AUSGEHEND", "both": "ORDNER"}[mode])
        lay.addStretch(1)
        grp = QButtonGroup(w)
        grp.setExclusive(True)
        for key, glyph, tip in (("in", "", "Eingehend: nur Rechnungen an mich"),
                                ("out", "", "Ausgehend: nur Kundenrechnungen"),
                                ("both", "", "Beides – eingehend und ausgehend getrennt")):
            b = QToolButton()
            b.setCheckable(True)
            b.setChecked(key == mode)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setFixedSize(side, side)
            col = c.accent if key == mode else c.muted
            b.setIcon(_dir_icon(key, col, side - 4))
            b.setIconSize(QSize(side - 4, side - 4))
            b.setStyleSheet(f"QToolButton {{ border: none; padding: 0; margin: 0; border-radius: {max(3, int(6 * c.radius))}px; "
                            f"background: transparent; }} QToolButton:hover {{ background: {c.hover}; }} "
                            f"QToolButton:checked {{ background: {c.accent_soft}; }}")
            b.clicked.connect(lambda _=False, k=key: self._set_side_folders(k))
            grp.addButton(b)
            lay.addWidget(b)
        self.nav.setItemWidget(item, w)

    def _set_side_folders(self, mode: str):
        if self.s.side_folders == mode:
            return
        self.s.side_folders = mode
        self.s.save()
        QTimer.singleShot(0, self.refresh_sidebar)     # nicht aus dem Klick heraus die Liste neu bauen

    def refresh_sidebar(self):
        if not hasattr(self, "nav"):
            return
        cur = self.nav.currentItem().data(ROLE_NAV) if self.nav.currentItem() else ("all", None)
        self.nav.blockSignals(True)
        self.nav.clear()
        n_inbox = len(self.lib.inbox())
        c = self.pal

        def add(text, key, ico=None, header=False, color=None):
            it = QListWidgetItem(text)
            if header:
                it.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                it.setData(ROLE_NAV, key)
                if ico:
                    it.setIcon(theme.tile_icon(ico, color or theme.HUES["slate"], 30))
            self.nav.addItem(it)
            return it

        H = theme.HUES
        add(f"Eingang   {n_inbox}" if n_inbox else "Eingang", ("inbox", None), "inbox", color=H["orange"])
        add("Alle Dokumente", ("all", None), "docs", color=H["cyan"])
        if self.s.tax_enabled:
            add("Steuern", ("tax", None), "tax", color=H["ochre"])
        cnt = self.lib.db.counts()
        n_open, n_over = cnt.get("out_open", 0), cnt.get("out_overdue", 0)
        it = add(f"Kundenrechnungen   {n_open}" if n_open else "Kundenrechnungen", ("invoices", None), "invoice",
                 color=c.danger if n_over else H["green"])
        it.setToolTip(f"{n_open} offen" + (f", {n_over} überfällig" if n_over else "")
                      if n_open else "Rechnungen an Kunden: offen / bezahlt, Einnahmen gegen Ausgaben")
        if self.s.feat_review or self.s.feat_recurring or self.s.feat_warranty:
            from .. import analysis
            miss = sum(1 for r in analysis.recurring(self.lib.db.query()) if r.status == "fehlt") \
                if self.s.feat_recurring else 0
            it = add(f"Überblick   {miss}" if miss else "Überblick", ("insights", None), "chart",
                     color=c.danger if miss else H["violet"])
            it.setToolTip(f"{miss} regelmäßige Rechnung(en) fehlen" if miss else
                          "Jahresrückblick, regelmäßige Rechnungen, Garantie")
        add(f"Zuletzt hinzugefügt   {cnt['recent']}" if cnt["recent"] else "Zuletzt hinzugefügt",
            ("recent", None), "calendar", color=H["blue"])
        if cnt["notes"]:
            add(f"Notizen   {cnt['notes']}", ("notes", None), "note", color=H["rose"])
        if cnt["reminders"]:
            it = add(f"Wiedervorlage   {cnt['reminders']}", ("reminders", None), "clock",
                     color=c.accent if cnt["due"] else H["violet"])
            if cnt["due"]:
                it.setToolTip(f"{cnt['due']} fällig")
        if cnt["missing"]:
            it = add(f"Fehlt   {cnt['missing']}", ("missing", None), "warning", color=c.danger)
            it.setToolTip("Dateien, die nicht mehr in der Bibliothek liegen")
        pfolders = [f for f in self.lib.db.pinned_folders() if (self.lib.root / f).is_dir()]
        pdocs = self.lib.db.query(view="pinned")
        if pfolders or pdocs:
            add("ANGEPINNT", None, header=True)
            pcolors = self.lib.db.folder_colors()
            for f in pfolders[:10]:
                add(f.rsplit("/", 1)[-1], ("pfolder", f), "pin",
                    color=pcolors.get(f) or theme.hue_for(f.split("/")[0]))
            for d in pdocs[:10]:
                it = add(d.title or Path(d.relpath).stem, ("pdoc", d.id), "docs", color=theme.type_color(d.doctype))
                it.setToolTip(d.relpath)
        folders = self.lib.folders()
        colors = self.lib.db.folder_colors()
        watched = {str(Path(w)) for w in self.s.watch_folders}
        def add_folder(f, n):
            depth = f.count("/")
            name = f.rsplit("/", 1)[-1]
            col = colors.get(f) or next((colors[p] for p in _parents(f) if p in colors), None) \
                or theme.hue_for(f.split("/")[0])
            label = ("   " * (depth - 1) + "└  " if depth else "") + name + (f"   {n}" if n else "")
            it = add(label, ("folder", f), "folder", color=col)
            if str(self.lib.root / f) in watched:
                it.setIcon(theme.tile_icon("inbox", col, 30))
                it.setToolTip("Import-Ordner: neue Dateien hier landen im Eingang")

        business = self.s.tax_mode in ("business", "both")
        if not business:                      # Privatleute: einfach „Ordner“
            add("ORDNER", None, header=True)
            for f, n in folders:
                add_folder(f, n)
        else:
            # Firma: eingehende Rechnungen und Kundenrechnungen getrennt, Umschalter in der Überschrift
            out_tops = self._outgoing_tops()
            f_in = [(f, n) for f, n in folders if f.split("/")[0] not in out_tops]
            f_out = [(f, n) for f, n in folders if f.split("/")[0] in out_tops]
            mode = self.s.side_folders if self.s.side_folders in ("in", "out", "both") else "both"
            head = add("", None, header=True)
            self._folder_toggle_item(head, mode)
            if mode in ("in", "both"):
                if mode == "both":
                    add("EINGEHEND", None, header=True)
                for f, n in f_in:
                    add_folder(f, n)
            if mode == "both" and f_out:
                gap = add("", None, header=True)
                gap.setSizeHint(QSize(10, int(14 * theme.k())))
            if mode in ("out", "both"):
                if mode == "both" and f_out:
                    add("AUSGEHEND", None, header=True)
                for f, n in f_out:
                    add_folder(f, n)
                if mode == "out" and not f_out:
                    it = add("Noch keine Kundenrechnungen", None, header=True)
                    it.setForeground(QColor(c.faint))
        if not folders:
            it = add("Neuer Ordner …", ("newfolder", None), "add")
            it.setToolTip("Klicken oder Rechtsklick in der Leiste – legt einen Ordner an")
            it.setForeground(QColor(c.faint))
        tags = self.lib.db.all_tags()
        if tags:
            add("TAGS", None, header=True)
            for t, n in tags:
                add(t, ("tag", t), "tag", color=theme.hue_for(t))
        for i in range(self.nav.count()):
            if self.nav.item(i).data(ROLE_NAV) == cur:
                self.nav.setCurrentRow(i)
                break
        if getattr(self, "_compact", False):
            # schmale Seitenleiste: nur Symbole, Name (und Anzahl) im Tooltip, Zwischenüberschriften weg
            for i in range(self.nav.count()):
                it = self.nav.item(i)
                if it.data(ROLE_NAV) is None:
                    it.setHidden(True)
                    continue
                name = " ".join(it.text().replace("└", "").split())
                tip = it.toolTip()
                it.setToolTip(name + (f"\n{tip}" if tip and tip != name else ""))
                it.setText("")
        self.nav.blockSignals(False)

    # ---- Ordner-Menü (Rechtsklick)
    def _nav_menu(self, pos):
        item = self.nav.itemAt(pos)
        key = item.data(ROLE_NAV) if item else None
        m = QMenu(self)
        if key and key[0] == "folder":
            rel = key[1]
            path = self.lib.root / rel
            m.addAction(theme.icon("explorer", self.pal.muted, 16), "Im Explorer öffnen",
                        lambda: __import__("os").startfile(str(path)))
            m.addAction(theme.icon("add", self.pal.muted, 16), "Neuer Unterordner …", lambda: self._new_folder(rel))
            m.addAction(theme.icon("note", self.pal.muted, 16), "Neue Notiz …", lambda: self._new_note(rel))
            m.addAction(theme.icon("text", self.pal.muted, 16), "Umbenennen …", lambda: self._rename_folder(rel))
            cm = m.addMenu(theme.dot_icon(self.lib.db.folder_colors().get(rel) or theme.hue_for(rel.split("/")[0])),
                           "Farbe")
            for name, hexc in theme.FOLDER_COLORS:
                cm.addAction(theme.dot_icon(hexc, 14), name, lambda h=hexc: self._set_folder_color(rel, h))
            cm.addSeparator()
            cm.addAction("Automatisch", lambda: self._set_folder_color(rel, ""))
            watched = str(path) in {str(Path(w)) for w in self.s.watch_folders}
            act = m.addAction(theme.icon("inbox", self.pal.muted, 16), "Als Import-Ordner")
            act.setCheckable(True)
            act.setChecked(watched)
            act.setToolTip("Neue Dateien, die in diesem Ordner landen, kommen in den Eingang")
            act.toggled.connect(lambda on: self._toggle_import_folder(path, on))
            pinned = rel in self.lib.db.pinned_folders()
            m.addAction(theme.icon("pin", self.pal.muted, 16), "Lösen" if pinned else "Anpinnen",
                        lambda: (self.lib.db.set_folder_pinned(rel, not pinned), self.refresh_sidebar()))
            tm = m.addMenu(theme.icon("package", self.pal.muted, 16), "Vorlage anwenden")
            for name in self.lib.templates():
                tm.addAction(name, lambda n=name: self._apply_template(n, rel))
            m.addAction("Als Vorlage sichern …", lambda: self._save_template(rel))
            m.addSeparator()
            m.addAction(theme.icon("delete", self.pal.muted, 16), "Löschen (nur wenn leer)",
                        lambda: self._delete_folder(rel))
        else:
            if key and key[0] == "pfolder":
                m.addAction("Lösen", lambda: (self.lib.db.set_folder_pinned(key[1], False), self.refresh_sidebar()))
                m.addSeparator()
            if key and key[0] == "pdoc":
                m.addAction("Lösen", lambda: self._pin_docs([key[1]], False))
                m.addSeparator()
            m.addAction(theme.icon("add", self.pal.muted, 16), "Neuer Ordner …", lambda: self._new_folder(""))
            m.addAction(theme.icon("note", self.pal.muted, 16), "Neue Notiz …", lambda: self._new_note(""))
            tm = m.addMenu(theme.icon("package", self.pal.muted, 16), "Neuer Ordner aus Vorlage")
            for name in self.lib.templates():
                tm.addAction(name, lambda n=name: self._apply_template(n, None))
            m.addAction(theme.icon("explorer", self.pal.muted, 16), "Bibliothek im Explorer öffnen",
                        lambda: __import__("os").startfile(str(self.lib.root)))
        m.exec(self.nav.viewport().mapToGlobal(pos))

    def _ask_text(self, title: str, label: str, text: str = "") -> str | None:
        from PySide6.QtWidgets import QInputDialog
        val, ok = QInputDialog.getText(self, title, label, text=text)
        return val.strip() if ok and val.strip() else None

    def _new_folder(self, parent: str):
        name = self._ask_text("Neuer Ordner", f"Name des Ordners{' in „' + parent + '“' if parent else ''}:")
        if name:
            try:
                rel = self.lib.create_folder(parent, name)
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"Ordner konnte nicht angelegt werden:\n{e}")
                return
            self.refresh_sidebar()
            self._select_nav(("folder", rel))

    def _rename_folder(self, rel: str):
        name = self._ask_text("Ordner umbenennen", "Neuer Name:", rel.rsplit("/", 1)[-1])
        if not name:
            return
        try:
            new = self.lib.rename_folder(rel, name)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Umbenennen nicht möglich:\n{e}\n\n"
                                "Ist eine Datei daraus gerade geöffnet?")
            return
        self.watcher.set_folders(self.s.watch_folders)
        self.refresh_sidebar()
        self._select_nav(("folder", new))

    def _set_folder_color(self, rel: str, color: str):
        self.lib.db.set_folder_color(rel, color)
        self.refresh_sidebar()

    def _toggle_import_folder(self, path: Path, on: bool):
        cur = [w for w in self.s.watch_folders if str(Path(w)) != str(path)]
        if on:
            cur.append(str(path))
        self.s.watch_folders = cur
        self.s.save()
        self.watcher.set_folders(cur)
        self.statusBar().showMessage(f"Import-Ordner {'aktiv' if on else 'aus'}: {path.name}", 5000)
        self.refresh_sidebar()

    def _delete_folder(self, rel: str):
        if not self.lib.delete_folder_if_empty(rel):
            QMessageBox.information(self, APP_NAME, "Der Ordner ist nicht leer. Verschiebe zuerst die Dokumente.")
            return
        self.lib.db.set_folder_color(rel, "")
        self._toggle_import_folder(self.lib.root / rel, False)

    def _nav_changed(self, item, _prev=None):
        if item is None or item.data(ROLE_NAV) is None:
            return
        kind, val = item.data(ROLE_NAV)
        if kind == "newfolder":
            self._new_folder("")
            return
        if kind == "pdoc":
            self.show_doc(val)
            return
        if kind == "pfolder":
            kind = "folder"
        if kind == "inbox":
            self.stack.setCurrentIndex(0)
        elif kind == "tax":
            self.stack.setCurrentIndex(2)
            self.taxview.refresh()
        elif kind == "invoices":
            self.stack.setCurrentIndex(3)
            self.invoices.refresh()
        elif kind == "insights":
            self.stack.setCurrentIndex(4)
            self.insights.refresh()
        else:
            self._filter = (kind, val)
            self.docs_title.setText({"all": "Alle Dokumente", "folder": (val or "").rsplit("/", 1)[-1],
                                     "tag": f"# {val}", "recent": "Zuletzt hinzugefügt",
                                     "reminders": "Wiedervorlage", "missing": "Fehlt", "notes": "Notizen"}[kind])
            self.stack.setCurrentIndex(1)
            self.refresh_docs()

    def _select_nav(self, key):
        for i in range(self.nav.count()):
            if self.nav.item(i).data(ROLE_NAV) == key:
                if self.nav.currentRow() == i:
                    self._nav_changed(self.nav.item(i))  # schon markiert -> Seite trotzdem zeigen
                else:
                    self.nav.setCurrentRow(i)
                return

    # ================================================================ Eingang
    def refresh_inbox(self):
        items = self.lib.inbox()
        cur_src = self.filer.src
        self.inbox_list.blockSignals(True)
        self.inbox_list.clear()
        ready = 0
        for it in items:
            name = Path(it["src"]).name
            if it["ready"]:
                d = it["doc"]
                ready += 1
                sub = " · ".join(x for x in (d.company, d.doctype, fmt_money(d.amount, d.currency)) if x)
                n_warn = len(it["info"].get("warnings", []))
                if n_warn:
                    sub += f"   ⚠ {n_warn}"
                if it["info"].get("auto_ok"):
                    sub = "wird automatisch abgelegt …"
            else:
                sub = "wird gelesen …"
            li = QListWidgetItem(f"{name}\n{sub}")
            li.setData(ROLE_DOC, it["src"])
            li.setData(ROLE_INBOX, {"name": name, "doc": it["doc"] if it["ready"] else None,
                                    "warn": len(it["info"].get("warnings", [])) if it["ready"] else 0,
                                    "auto": bool(it["ready"] and it["info"].get("auto_ok"))})
            li.setSizeHint(QSize(200, int(54 * theme.k())))
            li.setToolTip(it["src"])
            if not it["ready"]:
                li.setForeground(QColor(self.pal.faint))
            self.inbox_list.addItem(li)
        self.inbox_list.blockSignals(False)
        self.inbox_hint.setText(f"{len(items)} Dokument{'e' if len(items) != 1 else ''} · "
                                f"{ready} bereit zum Ablegen" if items else "")
        self.inbox_stack.setCurrentIndex(1 if items else 0)
        # Auswahl erhalten bzw. erstes fertiges Dokument zeigen
        target = None
        for i in range(self.inbox_list.count()):
            if self.inbox_list.item(i).data(ROLE_DOC) == cur_src:
                target = i
        if target is None:
            for i, it in enumerate(items):
                if it["ready"]:
                    target = i
                    break
        if target is not None:
            if self.inbox_list.item(target).data(ROLE_DOC) != cur_src or self.filer.doc is None:
                self.inbox_list.setCurrentRow(target)
            else:
                self.inbox_list.blockSignals(True)
                self.inbox_list.setCurrentRow(target)
                self.inbox_list.blockSignals(False)
        elif not items or cur_src not in [i["src"] for i in items]:
            self.filer.clear()
        self.refresh_sidebar()

    def _inbox_selected(self, item, _prev=None):
        if item is None:
            return
        src = item.data(ROLE_DOC)
        data = self.lib.inbox_item(src)
        if data is None:
            self.filer.clear()
            self.filer.preview.set_image(None, "Wird gelesen …")
            return
        d, info, origin = data
        self.filer.set_inbox_item(src, d, info, origin)

    def _after_file(self, rel: str):
        self.statusBar().showMessage(f"Abgelegt: {rel}", 6000)
        self.filer.clear()

    # ================================================================ Dokumente
    def refresh_docs(self):
        kind, val = self._filter
        q = self.search.text()
        docs = self.lib.db.query(search=q, folder=val if kind == "folder" else None,
                                 tag=val if kind == "tag" else None,
                                 view=kind if kind in ("recent", "reminders", "missing", "notes") else None)
        self._current_docs = docs
        cur_id = self.detail.doc.id if self.detail.doc else None
        sel_ids = {it.data(ROLE_DOC).id for it in self.docs.selectedItems()}
        self.docs.blockSignals(True)
        self.docs.clear()
        restore = None
        for d in docs:
            it = QListWidgetItem()
            it.setData(ROLE_DOC, d)
            if q.strip():
                it.setData(ROLE_SNIP, self.lib.db.snippet(d.id, q))
            self.docs.addItem(it)
            if d.id in sel_ids:
                it.setSelected(True)
            if d.id == cur_id:
                restore = it
        if restore is not None:
            self.docs.setCurrentItem(restore, QItemSelectionModelFlag())
        self.docs.blockSignals(False)
        self.docs_count.setText(f"{len(docs)} Dokument{'e' if len(docs) != 1 else ''}")
        # Summe unter der Liste – für Ordner, Tags und Suchen (eine Sammlung mit Absicht), nicht für „Alle“
        with_amount = [d for d in docs if d.eur()[0] is not None]
        if kind != "all" or q.strip():
            total = sum(d.eur()[0] for d in with_amount)
            extra = f"  ·  {len(docs) - len(with_amount)} ohne Betrag" if len(with_amount) < len(docs) else ""
            self.sum_lbl.setText(f"Summe {fmt_money(round(total, 2))}  ·  {len(with_amount)} mit Betrag{extra}"
                                 if with_amount else "")
        else:
            self.sum_lbl.setText("")
        self.pdf_btn.setVisible(bool(docs))
        if restore is None and cur_id is not None:
            self.detail.clear()
        self._selection_changed()

    def _doc_selected(self, item, _prev=None):
        if item is None:
            return
        d = self.lib.db.get(item.data(ROLE_DOC).id)
        if d:
            self.detail.set_doc(d)

    def _selected_docs(self):
        return [it.data(ROLE_DOC) for it in self.docs.selectedItems()]

    def _selection_changed(self):
        docs = self._selected_docs()
        if len(docs) < 2:
            self.selbar.hide()
            return
        total = sum(d.eur()[0] or 0 for d in docs)
        missing = sum(1 for d in docs if d.amount is None)
        foreign = sum(1 for d in docs if d.amount is not None and d.eur()[0] is None)
        txt = f"<b>{len(docs)} ausgewählt</b> · Summe <b>{fmt_money(round(total, 2))}</b>"
        notes = []
        if missing:
            notes.append(f"{missing} ohne Betrag")
        if foreign:
            notes.append(f"{foreign} in Fremdwährung ohne Euro-Betrag nicht mitgezählt")
        if notes:
            txt += f"  <span style='color:{self.pal.muted}'>({', '.join(notes)})</span>"
        self.sel_lbl.setText(txt)
        self.selbar.show()

    def _bulk_tax_menu(self):
        m = QMenu(self)
        last_group = None
        for key in tax.categories_for(self.s.tax_mode):
            name, group, _, _ = tax.CATEGORIES[key]
            if group != last_group:
                m.addSection(group)
                last_group = group
            m.addAction(theme.dot_icon(theme.category_color(key)), name, lambda k=key: self._bulk_tax(k))
        m.addSeparator()
        m.addAction("Als nicht steuerrelevant markieren", lambda: self._bulk_tax(None))
        m.exec(self.sel_tax.mapToGlobal(self.sel_tax.rect().bottomLeft()))

    def _bulk_tax(self, key: str | None):
        for d0 in self._selected_docs():
            d = self.lib.db.get(d0.id)
            if d is None:
                continue
            if key is None:
                d.tax_relevant, d.tax_category, d.tax_year = 0, "", None
            else:
                d.tax_relevant = 1
                d.tax_category = key
                d.tax_year = d.tax_year or (int(d.doc_date[:4]) if d.doc_date else None)
            self.lib.db.save(d)
        self.statusBar().showMessage("Steuer-Kategorie gesetzt", 4000)
        self._t_docs.start()

    def _docs_menu(self, pos):
        if not self.docs.selectedItems():
            return
        m = QMenu(self)
        m.addAction("Öffnen", self.detail.open_current)
        m.addAction("Im Explorer zeigen", lambda: self.detail.doc and
                    show_in_explorer(self.lib.path_of(self.detail.doc)))
        docs = self._selected_docs()
        ids = [d.id for d in docs]
        n = f" ({len(docs)})" if len(docs) > 1 else ""
        m.addSeparator()
        all_pinned = all(d.pinned for d in docs)
        m.addAction(theme.icon("pin", self.pal.muted, 16), ("Lösen" if all_pinned else "Anpinnen") + n,
                    lambda: self._pin_docs(ids, not all_pinned))
        m.addAction(theme.icon("clock", self.pal.muted, 16), "Wiedervorlage …" + n, lambda: self._remind_docs(ids))
        if any(d.remind_at for d in docs):
            m.addAction("Wiedervorlage erledigt" + n, lambda: [self.lib.reminder_done(i) for i in ids])
        mv = m.addMenu(theme.icon("folder", self.pal.muted, 16), "Bewegen nach" + n)
        mv.addAction("Hauptordner", lambda: self._docs_dropped_on_folder(ids, ""))
        for f, _c in self.lib.folders():
            mv.addAction(("   " * f.count("/")) + f.rsplit("/", 1)[-1], lambda f=f: self._docs_dropped_on_folder(ids, f))
        m.addAction(theme.icon("datefix", self.pal.muted, 16), "+ Datum vor den Namen" + n,
                    lambda: self.statusBar().showMessage(f"{self.lib.prefix_date(ids)} umbenannt", 5000))
        if len(docs) == 1 and docs[0].doctype == "Notiz":
            m.addAction(theme.icon("note", self.pal.muted, 16), "Notiz bearbeiten …", lambda: self._edit_note(docs[0].id))
        m.addAction(theme.icon("upload", self.pal.muted, 16), "Exportieren …" + n, lambda: self._export_docs(ids))
        if self.s.tax_enabled:
            m.addAction("Steuer-Kategorie …" + n, self._bulk_tax_menu)
        if any(d.missing for d in docs):
            m.addSeparator()
            m.addAction("Eintrag entfernen (Datei fehlt)", lambda: self._forget_missing(docs))
        m.exec(self.docs.viewport().mapToGlobal(pos))

    # ---- neue Aktionen (Ideen aus dem Oda-Guide)
    def _doc_double_clicked(self, it):
        d = it.data(ROLE_DOC)
        if d is not None and d.doctype == "Notiz" and d.relpath.endswith(".md"):
            self._edit_note(d.id)
        elif d is not None:
            self.open_viewer(self.lib.path_of(d), d.title)

    def open_viewer(self, path, title: str = ""):
        path = Path(path)
        if not path.exists():
            self.statusBar().showMessage(f"Datei fehlt: {path}", 6000)
            return
        self.viewer.open(path, title)

    def _new_note(self, folder: str):
        dlg = NoteDialog(self, "", folder)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        if dlg.exec() and dlg.text().strip():
            d = self.lib.create_note(folder, dlg.text())
            self.statusBar().showMessage(f"Notiz angelegt: {d.relpath}", 5000)
            QTimer.singleShot(250, lambda: self.show_doc(d.id))

    def _edit_note(self, doc_id: int):
        d = self.lib.db.get(doc_id)
        if d is None:
            return
        try:
            text = self.lib.path_of(d).read_text(encoding="utf-8")
        except OSError:
            text = d.text
        folder = Path(d.relpath).parent.as_posix()
        dlg = NoteDialog(self, text, "" if folder == "." else folder)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        if dlg.exec():
            self.lib.update_note(d, dlg.text())

    def _docs_dropped_on_folder(self, ids: list, folder: str):
        n = self.lib.move_docs(ids, folder)
        self.statusBar().showMessage(f"{n} Dokument{'e' if n != 1 else ''} → {folder or 'Hauptordner'}", 6000)
        self._t_docs.start()

    def _files_dropped_on_folder(self, paths: list, folder: str):
        n = self.lib.add_paths(paths, origin="drop", folder=folder)
        if n:
            self.statusBar().showMessage(f"{n} Datei(en) im Eingang – Ziel: {folder}", 6000)
            self._select_nav(("inbox", None))

    def _pin_docs(self, ids: list, on: bool):
        for i in ids:
            self.lib.db.set_flag(i, "pinned", 1 if on else 0)
        self._t_docs.start()

    def _remind_docs(self, ids: list):
        first = self.lib.db.get(ids[0])
        title = first.title if len(ids) == 1 else f"{len(ids)} Dokumente"
        dlg = ReminderDialog(self, title, first.remind_at, first.remind_repeat, first.remind_note)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        if not dlg.exec():
            return
        at, rep, note = ("", "", "") if dlg.removed else dlg.values()
        for i in ids:
            self.lib.set_reminder(i, at, rep, note)
        if at:
            self.statusBar().showMessage(f"Wiedervorlage {fmt_when(at)}" + (f", {repeat_label(rep)}" if rep else ""), 6000)

    def _export_docs(self, ids: list):
        d = QFileDialog.getExistingDirectory(self, "Kopien speichern in", str(Path.home() / "Desktop"))
        if d:
            n = self.lib.export_docs(ids, Path(d))
            self.statusBar().showMessage(f"{n} Kopie(n) gespeichert in {d}", 6000)

    def _forget_missing(self, docs):
        gone = [d for d in docs if d.missing]
        r = QMessageBox.question(self, APP_NAME, f"{len(gone)} Eintrag/Einträge ohne Datei aus {APP_NAME} entfernen?\n"
                                 "Tags, Notizen und Beträge dazu gehen verloren.")
        if r == QMessageBox.StandardButton.Yes:
            for d in gone:
                self.lib.forget_missing(d.id)

    def _apply_template(self, name: str, parent: str | None):
        base = self.lib.apply_template(name, parent)
        self.statusBar().showMessage(f"Vorlage „{name}“ angewendet: {base}", 6000)
        self.refresh_sidebar()

    def _save_template(self, rel: str):
        name = self._ask_text("Als Vorlage sichern", "Name der Vorlage:", rel.rsplit("/", 1)[-1])
        if name:
            n = self.lib.save_template(rel, name)
            self.statusBar().showMessage(f"Vorlage „{name}“ gesichert ({n} Unterordner, keine Dokumente)", 6000)

    def _list_pdf(self):
        docs = getattr(self, "_current_docs", [])
        if not docs:
            return
        title = self.docs_title.text() + (f" – „{self.search.text()}“" if self.search.text().strip() else "")
        from ..suggest import clean_part
        default = Path.home() / "Desktop" / f"{clean_part(title)}.pdf"
        fn, _ = QFileDialog.getSaveFileName(self, "Liste als PDF", str(default), "PDF (*.pdf)")
        if fn:
            list_pdf(docs, title, Path(fn))
            show_in_explorer(Path(fn))

    # ---- Auto-Orga: alle Eingangs-Dokumente einsortieren, mit Flug-Animation
    def _auto_orga(self):
        from datetime import datetime

        from .flight import SheetFlight, sheet_pixmap
        items = [it for it in self.lib.inbox() if it["ready"]]
        if not items:
            self.statusBar().showMessage("Nichts zu sortieren – der Eingang ist leer oder wird noch gelesen.", 5000)
            return
        if getattr(self, "_orga_running", False):
            return
        self._orga_running = True
        self.all_btn.setEnabled(False)
        # Zielordner vorher anlegen, damit die Blätter in der Seitenleiste ein Ziel haben
        for it in items:
            folder = (it["info"].get("folder") or "").strip().strip("/\\").replace("\\", "/")
            it["folder"] = folder
            if folder:
                (self.lib.root / folder).mkdir(parents=True, exist_ok=True)
        self.refresh_sidebar()
        central = self.centralWidget()
        n = len(items)
        gap = 150 if n <= 25 else (90 if n <= 80 else 50)
        dur = 950 if n <= 25 else 750
        stats = {"ok": 0, "check": 0, "err": 0, "done": 0}
        animate = getattr(self.s, "anim_sheets", True)
        ratio = self.devicePixelRatioF() or 1.0

        def nav_target(folder: str):
            top = folder.split("/")[0] if folder else ""
            for i in range(self.nav.count()):
                it = self.nav.item(i)
                if it.data(ROLE_NAV) == ("folder", folder) or (top and it.data(ROLE_NAV) == ("folder", top)):
                    self.nav.scrollToItem(it)
                    r = self.nav.visualItemRect(it)
                    return it, self.nav.viewport().mapTo(central, r.topLeft() + QPointF(34, r.height() / 2).toPoint())
            r = self.nav.viewport().rect()
            return None, self.nav.viewport().mapTo(central, r.center())

        def pulse(nav_item):
            if nav_item is None:
                return
            def reset():
                try:
                    nav_item.setBackground(QColor(0, 0, 0, 0))
                except RuntimeError:
                    pass  # Seitenleiste wurde inzwischen neu aufgebaut
            try:
                nav_item.setBackground(QColor(self.pal.accent_soft))
                QTimer.singleShot(420, reset)
            except RuntimeError:
                pass

        def launch(idx: int):
            it = items[idx]
            if not animate:                      # Einstellung „Blätter-Animation“ aus: direkt ablegen
                land_quiet(it)
                return
            # Start: die Zeile im Eingang (oder oben in der Liste)
            start = None
            for r in range(self.inbox_list.count()):
                if self.inbox_list.item(r).data(ROLE_DOC) == it["src"]:
                    rect = self.inbox_list.visualItemRect(self.inbox_list.item(r))
                    if self.inbox_list.viewport().rect().intersects(rect):
                        start = self.inbox_list.viewport().mapTo(central, rect.center())
                    break
            if start is None:
                start = self.inbox_list.mapTo(central, self.inbox_list.rect().center())
            nav_item, end = nav_target(it["folder"])
            try:
                from ..extract import render_preview
                img, _ = render_preview(Path(it["src"]), max_side=220)
            except Exception:
                img = None
            pix = sheet_pixmap(img, self.pal.accent, 74, ratio)

            def land():
                try:
                    d = it["doc"]
                    if it["info"].get("warnings"):
                        d.tags = sorted(set(d.tags) | {"prüfen"})
                        stats["check"] += 1
                    self.lib.file_item(it["src"], d, it["folder"], it["origin"], self.s.name_mode)
                    stats["ok"] += 1
                except OSError as e:
                    stats["err"] += 1
                    self.statusBar().showMessage(f"Fehler bei {Path(it['src']).name}: {e}", 8000)
                pulse(nav_item)
                stats["done"] += 1
                self.statusBar().showMessage(f"Auto-Orga: {stats['done']} von {n} …", 2000)
                if stats["done"] == n:
                    finish()
            f = SheetFlight(central, pix, QPointF(start), QPointF(end), dur, land)
            f.start()

        def land_quiet(it):
            try:
                d = it["doc"]
                if it["info"].get("warnings"):
                    d.tags = sorted(set(d.tags) | {"prüfen"})
                    stats["check"] += 1
                self.lib.file_item(it["src"], d, it["folder"], it["origin"], self.s.name_mode)
                stats["ok"] += 1
            except OSError as e:
                stats["err"] += 1
                self.statusBar().showMessage(f"Fehler bei {Path(it['src']).name}: {e}", 8000)
            stats["done"] += 1
            if stats["done"] == n:
                finish()

        def finish():
            self._orga_running = False
            self.all_btn.setEnabled(True)
            self.filer.clear()
            msg = f"Auto-Orga fertig: {stats['ok']} einsortiert"
            if stats["check"]:
                msg += f", {stats['check']} mit Tag „prüfen“"
            if stats["err"]:
                msg += f", {stats['err']} Fehler"
            self.statusBar().showMessage(msg, 10000)
            self._t_docs.start()

        if not animate:
            gap = 0                              # ohne Animation: zügig nacheinander, Oberfläche bleibt bedienbar
        for i in range(n):
            QTimer.singleShot(i * gap, lambda i=i: launch(i))

    def _file_all(self):
        items = [it for it in self.lib.inbox() if it["ready"]]
        if not items:
            return
        warn = [it for it in items if it["info"].get("warnings")]
        box = QMessageBox(self)
        box.setWindowTitle("Alle ablegen")
        box.setText(f"{len(items)} Dokumente mit ihren Vorschlägen ablegen?")
        box.setInformativeText(f"{len(warn)} davon haben Hinweise (z.B. fehlender Betrag oder unsichere Firma)."
                               if warn else "Alle wurden ohne Hinweise erkannt.")
        all_b = box.addButton(f"Alle {len(items)} ablegen", QMessageBox.ButtonRole.AcceptRole)
        safe_b = box.addButton(f"Nur {len(items) - len(warn)} ohne Hinweise", QMessageBox.ButtonRole.AcceptRole) \
            if warn and len(warn) < len(items) else None
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        theme.set_dark_titlebar(box, self.pal.dark)
        box.exec()
        chosen = box.clickedButton()
        if chosen not in (all_b, safe_b) or chosen is None:
            return
        todo = items if chosen is all_b else [it for it in items if not it["info"].get("warnings")]
        ok = 0
        for it in todo:
            try:
                self.lib.file_item(it["src"], it["doc"], it["info"].get("folder", ""), it["origin"], self.s.name_mode)
                ok += 1
            except OSError as e:
                self.statusBar().showMessage(f"Fehler bei {Path(it['src']).name}: {e}", 8000)
        self.filer.clear()
        self.statusBar().showMessage(f"{ok} Dokument(e) abgelegt", 6000)

    # ---- Wiedervorlage: Benachrichtigung (solange REO läuft)
    def _setup_tray(self):
        from PySide6.QtWidgets import QSystemTrayIcon
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(lambda *_: (self.showNormal(), self.raise_(), self.activateWindow()))
        self.tray.messageClicked.connect(self._open_due)
        self.tray.show()

    def _check_reminders(self):
        due = [d for d in self.lib.db.due_reminders() if (d.id, d.remind_at) not in self._notified]
        if not due:
            return
        for d in due:
            self._notified.add((d.id, d.remind_at))
        self.refresh_sidebar()
        if self.tray:
            if len(due) == 1:
                d = due[0]
                self.tray.showMessage(f"Wiedervorlage: {d.title}", d.remind_note or d.relpath,
                                      theme.app_icon(), 15000)
            else:
                self.tray.showMessage(f"{len(due)} Wiedervorlagen fällig",
                                      ", ".join(d.title for d in due[:3]) + (" …" if len(due) > 3 else ""),
                                      theme.app_icon(), 15000)
        self._last_due = due[0].id

    def _open_due(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._select_nav(("reminders", None))

    def _on_docs_changed(self):
        self.refresh_sidebar()
        self.refresh_docs()
        self.detail.refresh_choices()
        if self.stack.currentIndex() == 2:
            self.taxview.reload()
        elif self.stack.currentIndex() == 3:
            self.invoices.reload()
        elif self.stack.currentIndex() == 4:
            self.insights.reload()

    def show_doc(self, doc_id: int):
        self.search.clear()
        self._select_nav(("all", None))
        for i in range(self.docs.count()):
            if self.docs.item(i).data(ROLE_DOC).id == doc_id:
                self.docs.setCurrentRow(i)
                self.docs.scrollToItem(self.docs.item(i))
                break

    def _focus_search(self):
        if self.stack.currentIndex() != 1:
            self._select_nav(("all", None))
        self.search.setFocus()
        self.search.selectAll()

    # ================================================================ Aktionen
    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Dokumente hinzufügen", str(Path.home() / "Downloads"),
            "Dokumente (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.docx *.txt *.md);;Alle Dateien (*)")
        if files:
            self._import(files)

    def _import(self, paths):
        n = self.lib.add_paths(paths, origin="drop")
        if n:
            self._select_nav(("inbox", None))
        elif paths:
            self.statusBar().showMessage("Nichts Neues – Dateien sind schon im Eingang, in der Bibliothek "
                                         "oder werden nicht unterstützt.", 6000)

    def _import_outgoing(self, paths):
        """Eigene Rechnungen an Kunden: landen im Eingang, schon als Einnahme markiert."""
        n = self.lib.add_paths(paths, origin="drop", outgoing=True)
        if n:
            self._select_nav(("inbox", None))
            self.statusBar().showMessage(f"{n} Kundenrechnung(en) im Eingang – prüfen und ablegen.", 6000)
        elif paths:
            self.statusBar().showMessage("Nichts Neues – Dateien sind schon im Eingang oder in der Bibliothek.", 6000)

    def _view_doc_id(self, doc_id: int):
        d = self.lib.db.get(doc_id)
        if d is not None:
            self.open_viewer(self.lib.path_of(d), d.title)

    def _reset_all(self, dlg):
        """Alles löschen – mit Eingabe von LÖSCHEN als Bestätigung."""
        from PySide6.QtWidgets import QInputDialog
        n_docs = len(self.lib.db.all_relpaths())
        n_folders = sum(1 for p in self.lib.root.iterdir() if p.is_dir() and p.name != ".ablage")
        text, ok = QInputDialog.getText(
            dlg, "Alles löschen",
            f"Das löscht {n_docs} Dokument(e) und {n_folders} Ordner aus der Ablage\n"
            f"({self.lib.root})\n"
            "plus alle Tags, Notizen, Beträge, Wiedervorlagen, Gelerntes und den Eingang.\n\n"
            "Die Dateien kommen in den Windows-Papierkorb. Der Ordner der Ablage bleibt.\n\n"
            "Zum Bestätigen LÖSCHEN eintippen:")
        if not ok or text.strip().upper() != "LÖSCHEN":
            if ok:
                QMessageBox.information(dlg, APP_NAME, "Nicht gelöscht – die Eingabe war nicht LÖSCHEN.")
            return
        self.viewer.close_viewer() if self.viewer.isVisible() else None
        self.detail.clear()
        self.filer.clear()
        trashed, failed = self.lib.reset_all()
        self.refresh_sidebar()
        self.refresh_docs()
        self.refresh_inbox()
        msg = f"Alles gelöscht: {trashed} Ordner/Dateien im Papierkorb."
        if failed:
            msg += f"\n{failed} konnten nicht verschoben werden (vielleicht gerade geöffnet)."
        QMessageBox.information(dlg, APP_NAME, msg)
        dlg.reject()

    def apply_tax_enabled(self):
        """Steuer-Funktionen ein-/ausblenden (Einstellungen → Steuern)."""
        on = self.s.tax_enabled
        self.sel_tax.setVisible(on)
        self.detail.apply_tax_enabled()
        self.filer.apply_tax_enabled()
        self.refresh_sidebar()
        if not on and self.stack.currentIndex() == 2:
            self._select_nav(("all", None))
        self.docs.viewport().update()

    def _preview_theme(self, values: dict, dlg=None):
        """Design sofort im ganzen Fenster zeigen (Einstellungen → Darstellung)."""
        for k, v in values.items():
            setattr(self.s, k, v)
        self.apply_theme()
        if dlg is not None:
            theme.set_dark_titlebar(dlg, self.pal.dark)

    # ================================================================ Zusatzfunktionen
    def _apply_features(self):
        self.phone_btn.setVisible(self.s.feat_phone)
        self.side_phone_btn.setVisible(self.s.feat_phone)

    def _phone_scan(self):
        from .phone_scan import PhoneScanDialog
        dlg = PhoneScanDialog(self.lib, self)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        dlg.exec()

    def _palette(self):
        if not self.s.feat_palette:
            self._focus_search()
            return
        from .palette import CommandPalette
        s = self.s
        go = self._select_nav
        cmds = [("Eingang", "inbox", "inbox", lambda: go(("inbox", None))),
                ("Alle Dokumente", "docs", "docs", lambda: go(("all", None))),
                ("Dokumente hinzufügen …", "datei import öffnen", "upload", self.add_files),
                ("Kundenrechnungen", "einnahmen offen bezahlt", "invoice", lambda: go(("invoices", None)))]
        if s.tax_enabled:
            cmds += [("Steuern", "steuer elster", "tax", lambda: go(("tax", None))),
                     ("Steuerpaket erstellen …", "steuer zip export", "package",
                      lambda: (go(("tax", None)), self.taxview.make_package(selection_only=False)))]
        if s.feat_writer:
            cmds.append(("Neue Rechnung schreiben …", "kundenrechnung erstellen", "invoice",
                         lambda: (go(("invoices", None)), self.invoices._write())))
        if s.feat_bank:
            cmds.append(("Kontoauszug abgleichen …", "bank csv", "sum",
                         lambda: (go(("invoices", None)), self.invoices._bank())))
        if s.feat_review or s.feat_recurring or s.feat_warranty:
            cmds.append(("Überblick", "jahresrückblick garantie regelmäßig", "chart", lambda: go(("insights", None))))
        if s.feat_phone:
            cmds.append(("Handy-Scan", "foto kamera qr", "upload", self._phone_scan))
        cmds += [("Backup erstellen", "sicherung", "package", self.make_backup),
                 ("Einstellungen", "optionen", "settings", self.open_settings)]
        for key, label in theme.DESIGN_CHOICES:
            cmds.append((f"Design: {label}", "design theme farbe",  "settings",
                         lambda k=key: (setattr(s, "theme", k), s.save(), self.apply_theme())))
        dlg = CommandPalette(self, cmds)
        dlg.exec()

    def run_first_setup(self):
        """Einrichtung beim ersten Start (Steuermodus, Umsatzsteuer, eigener Firmenname)."""
        from .first_run import FirstRunDialog
        dlg = FirstRunDialog(self.s, self)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        dlg.exec()
        self.apply_tax_enabled()
        self._apply_features()
        if self.stack.currentIndex() == 2:
            self.taxview.refresh()
        elif self.stack.currentIndex() == 3:
            self.invoices.refresh()

    def open_settings(self):
        old = (self.s.theme, self.s.accent_color)
        dlg = SettingsDialog(self.s, self, on_reset=self._reset_all, on_preview=self._preview_theme)
        theme.set_dark_titlebar(dlg, self.pal.dark)
        if not dlg.exec():
            if (self.s.theme, self.s.accent_color) != old:
                self.s.theme, self.s.accent_color = old
                self.apply_theme()
            return
        lib_changed = dlg.apply()
        self.apply_tax_enabled()
        self.watcher.set_folders(self.s.watch_folders)
        self.apply_theme()
        self.detail.refresh_choices()
        self.filer.refresh_choices()
        self._apply_features()
        if self.stack.currentIndex() == 2:
            self.taxview.refresh()
        elif self.stack.currentIndex() == 3:
            self.invoices.refresh()
        elif self.stack.currentIndex() == 4:
            if self.s.feat_review or self.s.feat_recurring or self.s.feat_warranty:
                self.insights.refresh()
            else:
                self._select_nav(("all", None))
        if lib_changed:
            r = QMessageBox.question(self, APP_NAME, f"Die Bibliothek wurde geändert. {APP_NAME} jetzt neu starten?")
            if r == QMessageBox.StandardButton.Yes:
                QProcess.startDetached(sys.executable, sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
                self.close()

    # ================================================================ Drag & Drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            from PySide6.QtCore import QRect as _QR
            tl = self.stack.mapTo(self.centralWidget(), self.stack.rect().topLeft())
            self.overlay.setGeometry(_QR(tl, self.stack.size()).adjusted(24, 24, -24, -24))
            self.overlay.show()
            self.overlay.raise_()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.overlay.hide()

    def dropEvent(self, e):
        self.overlay.hide()
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            if self.stack.currentIndex() == 3:
                self._import_outgoing(paths)
            else:
                self._import(paths)

    def closeEvent(self, e):
        self.s.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.s.save()
        self.watcher.stop()
        self.lib.close()
        super().closeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        theme.set_dark_titlebar(self, self.pal.dark)


def QItemSelectionModelFlag():
    from PySide6.QtCore import QItemSelectionModel
    return QItemSelectionModel.SelectionFlag.NoUpdate
