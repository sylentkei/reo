"""Ruhiges Hell/Dunkel-Design mit warmen Grautönen (nie reines Schwarz/Weiß)."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPixmap


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    side: str
    surface: str
    hover: str
    selected: str
    border: str
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_fg: str
    accent_soft: str
    danger: str
    ok: str
    # ---- Design-Eigenschaften (alles optional, Standard = REO)
    label: str = ""
    dark: bool = True
    ui_font: tuple = ("Inter", "Segoe UI")
    display_font: tuple = ("Bricolage Display", "Segoe UI Black")
    mono_font: tuple = ("JetBrains Mono", "Cascadia Mono", "Consolas")
    weight: int = 500               # Fließtext-Stärke
    display_weight: int = 800       # Überschriften
    radius: float = 1.0             # Rundungen: 0 = eckig, 1 = REO, >1 = extra rund
    border_w: int = 1               # Rahmenstärke (Senioren: 2)
    scale: float = 1.0              # Grundgröße der Schrift
    grad_from: str = ""             # Verlauf im Hauptknopf (leer = einfarbig)
    upper_titles: bool = True       # Seitentitel in Versalien
    bg_grad: str = ""               # Verlauf als Fensterhintergrund
    icon_tint: str = ""             # alle Seitenleisten-Symbole in einer Farbe
    nav_indicator: bool = False     # Windows-11-Strich links am gewählten Eintrag
    bevel: bool = False             # 3D-Rahmen wie Windows 98
    multicolor: bool = False        # Kategorien im eigenen Farbton statt hell/dunkel abgestuft
    blurb: str = ""                 # Beschreibung in den Einstellungen


# Farben von sorasonic.eu: dunkles Blaugrau, warmes Weiß, knallige Signalfarben
DARK = Palette("dark", bg="#17181C", side="#121317", surface="#1E2026", hover="#262931", selected="#2D3039",
               border="#30333B", text="#EFECE6", muted="#AEAAA2", faint="#7D7A74", accent="#FF7B3A",
               accent_hover="#FF9259", accent_fg="#17181C", accent_soft="#3A2418", danger="#FF5C9E", ok="#5BD68A",
               label="REO Dunkel", dark=True, grad_from="#FF9A55",
               blurb="Das Original: dunkles Blaugrau, warmes Orange, fette Überschriften.")
LIGHT = Palette("light", bg="#F7F5F1", side="#EFECE6", surface="#FFFFFF", hover="#E9E5DD", selected="#E2DDD3",
                border="#DDD8CE", text="#17181C", muted="#55524C", faint="#8A867E", accent="#F0611F",
                accent_hover="#D95415", accent_fg="#FFFFFF", accent_soft="#FFE5D8", danger="#E2387F", ok="#1F9D55",
                label="REO Hell", dark=False, grad_from="#FF9A55",
                blurb="Das Original in hell: warmes Papierweiß mit Orange.")

_WIN_UI = ("Segoe UI Variable Text", "Segoe UI")
_WIN_DISPLAY = ("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI")
_CODE = ("JetBrains Mono", "Cascadia Mono", "Consolas")

# Designs zum Austoben – Auswahl in Einstellungen → Darstellung
DESIGNS: dict[str, Palette] = {p.name: p for p in (
    # Wie ein DJ-Pult bei Nacht: neutrales Fast-Schwarz ohne Farbstich, darauf leuchtende Farben
    # (Blau, Türkis, Violett, Pink, Orange, Grün) – die Farben kommen von Symbolen, Ordnern und Belegarten
    Palette("modern", bg="#141516", side="#0D0E0F", surface="#1C1D1F", hover="#26282B", selected="#2E3034",
            border="#2A2C30", text="#F3F4F6", muted="#A4A8B0", faint="#6B7079", accent="#2E9BFF",
            accent_hover="#5CB3FF", accent_fg="#FFFFFF", accent_soft="#122B42", danger="#FF3D71", ok="#2BD67B",
            label="Modern", dark=True, display_font=("Inter", "Segoe UI Variable Display", "Segoe UI"),
            display_weight=700, radius=0.75, upper_titles=False, grad_from="#A35CFF", nav_indicator=True, multicolor=True,
            blurb="Leuchtende Farben auf tiefem Schwarz wie ein DJ-Pult bei Nacht: Blau, Türkis, Violett, Pink und Orange."),
    Palette("klassisch", bg="#F4EFE4", side="#EAE3D3", surface="#FBF8F1", hover="#E8E0CE", selected="#DED3BC",
            border="#CFC3AA", text="#1F2A44", muted="#4E5670", faint="#8A8573", accent="#8C1C13",
            accent_hover="#A3271C", accent_fg="#FBF8F1", accent_soft="#F1DCD5", danger="#B3261E", ok="#2E6B3A",
            label="Klassisch – Papier & Tinte", dark=False, ui_font=("Georgia", "Cambria"),
            display_font=("Palatino Linotype", "Georgia"), mono_font=("Georgia",), weight=400, display_weight=700,
            radius=0.3, upper_titles=False,
            blurb="Wie ein ordentlich geführtes Kassenbuch: Büttenpapier, Tinte in Marineblau, Bordeaux-Akzente, Serifenschrift."),
    Palette("aurora", bg="#0E0F1A", side="#0A0B14", surface="#161829", hover="#1F2238", selected="#2A2E4D",
            border="#2A2E4A", text="#ECEBFF", muted="#A7A9C9", faint="#6F7299", accent="#7C5CFF",
            accent_hover="#9479FF", accent_fg="#FFFFFF", accent_soft="#251E4D", danger="#FF5C8A", ok="#3EE6B0",
            label="Aurora – Polarlicht", dark=True, display_font=_WIN_DISPLAY,
            radius=1.35, upper_titles=False, grad_from="#22D3EE",
            bg_grad="qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0E0F1A, stop:1 #17112E)",
            blurb="Nachthimmel mit Polarlicht: Violett-Cyan-Verläufe, sehr runde Formen, viel Luft."),
    Palette("fluent", bg="#F3F3F3", side="#EBEBEB", surface="#FBFBFB", hover="#E9E9E9", selected="#E0E0E0",
            border="#E0E0E0", text="#1B1B1B", muted="#5D5D5D", faint="#8A8A8A", accent="#005FB8",
            accent_hover="#196EBF", accent_fg="#FFFFFF", accent_soft="#DCEBF8", danger="#C42B1C", ok="#0F7B0F",
            label="Windows 11 – Fluent", dark=False, ui_font=_WIN_UI, display_font=_WIN_DISPLAY,
            mono_font=("Cascadia Mono", "Consolas"), weight=400, display_weight=600, radius=0.4,
            upper_titles=False, nav_indicator=True,
            blurb="Fühlt sich an wie Windows 11: Mica-Grau, Segoe UI Variable, blauer Strich am gewählten Eintrag."),
    Palette("terminal", bg="#050805", side="#020402", surface="#0A110A", hover="#0F1F0F", selected="#143314",
            border="#1E4D1E", text="#B8FFB8", muted="#6BD66B", faint="#3F8F3F", accent="#39FF14",
            accent_hover="#7CFF5E", accent_fg="#020402", accent_soft="#0E2A0B", danger="#FF3B5C", ok="#39FF14",
            label="Nerd – Terminal", dark=True, ui_font=_CODE, display_font=_CODE, mono_font=_CODE,
            radius=0.0, icon_tint="#39FF14",
            blurb="Grüner Phosphor auf Schwarz, alles in Monospace, null Rundungen. sudo ablegen."),
    Palette("synthwave", bg="#1A1033", side="#120A26", surface="#241645", hover="#2F1D59", selected="#3B2470",
            border="#4A2D85", text="#FCEBFF", muted="#C9A8F0", faint="#8B6BB8", accent="#FF2BD6",
            accent_hover="#FF5FE0", accent_fg="#12001F", accent_soft="#45174F", danger="#FF4D6D", ok="#2DE2E6",
            label="Retro – Synthwave '84", dark=True, ui_font=("Bahnschrift", "Segoe UI"),
            display_font=("Bahnschrift", "Impact"), display_weight=700, radius=0.5, grad_from="#2DE2E6",
            bg_grad="qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1A1033, stop:1 #2E0E40)",
            blurb="Neon-Pink und Cyan auf Lila – Sonnenuntergang über dem Raster, Kassette läuft."),
    Palette("retro98", bg="#C0C0C0", side="#C0C0C0", surface="#FFFFFF", hover="#D4D0C8", selected="#B9D1EA",
            border="#808080", text="#000000", muted="#202020", faint="#5A5A5A", accent="#000080",
            accent_hover="#1084D0", accent_fg="#FFFFFF", accent_soft="#E3E1DA", danger="#C00000", ok="#007000",
            label="Windows 98 – Retro", dark=False, ui_font=("Microsoft Sans Serif", "Tahoma"),
            display_font=("Tahoma", "Microsoft Sans Serif"), mono_font=("Lucida Console", "Courier New"),
            weight=400, display_weight=700, radius=0.0, upper_titles=False, grad_from="#1084D0", bevel=True,
            blurb="Grau, kantig, 3D-Knöpfe und der blaue Titelleisten-Verlauf. Es ist jetzt sicher, REO zu benutzen."),
    Palette("nordlicht", bg="#2E3440", side="#272C36", surface="#3B4252", hover="#434C5E", selected="#4C566A",
            border="#4A5366", text="#ECEFF4", muted="#D8DEE9", faint="#929CB0", accent="#88C0D0",
            accent_hover="#8FBCBB", accent_fg="#2E3440", accent_soft="#3B4A5A", danger="#BF616A", ok="#A3BE8C",
            label="Nordlicht – Frost", dark=True, display_font=_WIN_DISPLAY,
            display_weight=700, radius=1.0, upper_titles=False, grad_from="#81A1C1",
            blurb="Kühles Skandinavien: Schiefer, Eis und Polarnacht. Ruhig und augenschonend."),
)}

# Reihenfolge im Auswahlmenü
DESIGN_CHOICES = [("system", "REO – wie Windows (hell/dunkel)"), ("light", LIGHT.label), ("dark", DARK.label)] + \
                 [(k, p.label) for k, p in DESIGNS.items()]

_FONTS_LOADED = False


def load_fonts() -> None:
    """Mitgelieferte Schriften (Bricolage Grotesque, Inter, JetBrains Mono – SIL Open Font License) registrieren – auch wenn sie
    auf dem Rechner nicht installiert sind."""
    global _FONTS_LOADED
    if _FONTS_LOADED:
        return
    import sys
    from pathlib import Path

    from PySide6.QtGui import QFontDatabase
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for f in sorted((base / "assets" / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    _FONTS_LOADED = True
    # Weiche Schriftdarstellung wie unter macOS: kein Ausrichten am Pixelraster (Hinting).
    # Wirkt unter Windows deutlich ruhiger als das harte Standard-Hinting.
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        f = QFont(UI_FONT)
        f.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
        f.setWeight(QFont.Weight.Medium)
        app.setFont(f)


def font(family: str | None = None, point_size: float | None = None,
         weight: "QFont.Weight | None" = None) -> QFont:
    """QFont mit weicher Darstellung (für selbst gezeichnete Elemente)."""
    f = QFont(family or UI_FONT)
    f.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    if point_size:
        f.setPointSizeF(point_size)
    f.setWeight(weight if weight is not None else QFont.Weight(active().weight if _ACTIVE else 500))
    return f


UI_FONT = "Inter"     # Fließtext wie auf sorasonic.eu (SIL OFL, liegt in assets/fonts)

# Schriftgröße: Grundmaß (etwas größer als Windows-Standard, angenehm auf 14"-Laptops)
# × Nutzerwahl kompakt/normal/groß
UI_SCALES = {"compact": 0.9, "normal": 1.0, "large": 1.15}
_BASE = 1.1
_scale = 1.0
_design_scale = 1.0


def set_scale(name: str) -> None:
    global _scale
    _scale = UI_SCALES.get(name, 1.0)


def k() -> float:
    """Gesamtfaktor für Schrift- und Zeilengrößen."""
    return _BASE * _scale * _design_scale


def pt(x: float) -> str:
    return f"{x * k():.1f}pt"
DISPLAY = "Bricolage Display"   # Überschriften wie auf sorasonic.eu: Bricolage Grotesque, extrafett
MONO = "JetBrains Mono"          # kleine Beschriftungen in Großbuchstaben
SERIF = DISPLAY  # (früher Georgia)
ICON_FONT = "Segoe Fluent Icons"

# Segoe Fluent Icons
IC = {
    "inbox": "", "docs": "", "tax": "", "folder": "", "tag": "",
    "settings": "", "add": "", "search": "", "open": "", "explorer": "",
    "delete": "", "check": "", "close": "", "refresh": "", "package": "",
    "cart": "", "more": "", "text": "", "link": "", "warning": "",
    "filter": "", "calendar": "", "upload": "", "sum": "",
    "pin": "", "clock": "", "note": "", "datefix": "",
}


# ------------------------------------------------------------------ Farben für Inhalte
# Gedämpfte, warme Töne – funktionieren hell und dunkel (Text wird je Modus aufgehellt/abgedunkelt)
HUES = {
    "blue": "#2F6BFF", "green": "#1FD660", "violet": "#9B4DFF", "rose": "#FF2F8E", "ochre": "#FFC81F",
    "teal": "#14D9C4", "red": "#FF3B3B", "slate": "#8B93A7", "amber": "#FF8A1F", "indigo": "#5B5BFF",
    "olive": "#A6E81E", "sand": "#E0A050", "cyan": "#1FC8FF", "orange": "#FF7B3A",
}
_HASH_ORDER = ["cyan", "orange", "rose", "ochre", "blue", "green", "violet", "teal", "amber", "indigo", "olive", "red"]

GROUP_HUE = {
    "Werbungskosten": "cyan", "Sonderausgaben": "violet", "Außergewöhnliche Belastungen": "rose",
    "§35a EStG": "ochre", "Betriebsausgaben": "blue", "Betriebseinnahmen": "green",
}
TYPE_HUE = {
    "Rechnung": "blue", "Quittung": "teal", "Gutschrift": "green", "Mahnung": "red", "Vertrag": "violet",
    "Kündigung": "red", "Kontoauszug": "slate", "Lohnabrechnung": "amber", "Lohnsteuerbescheinigung": "amber",
    "Steuerbescheid": "ochre", "Spendenquittung": "green", "Versicherungsschein": "indigo", "Arztbrief": "rose",
    "Angebot": "olive", "Auftragsbestätigung": "olive", "Lieferschein": "sand", "Bescheinigung": "indigo",
    "Brief": "slate", "Dokument": "slate",
}


# 14 Ordnerfarben zur Auswahl (Rechtsklick auf einen Ordner)
FOLDER_COLORS = [
    ("Rot", "#FF3B3B"), ("Orange", "#FF7A1A"), ("Gelb", "#FFD21F"), ("Limette", "#A6F01E"),
    ("Grün", "#1FD660"), ("Türkis", "#14D9C4"), ("Cyan", "#1FC8FF"), ("Blau", "#2F6BFF"),
    ("Indigo", "#5B4BFF"), ("Violett", "#9B3BFF"), ("Pink", "#FF2FB0"), ("Rosa", "#FF6F91"),
    ("Braun", "#C9732E"), ("Schiefer", "#8E98A4"),
]


def hue_for(name: str) -> str:
    """Immer gleiche Farbe für denselben Namen (Ordner, Tags, Firmen)."""
    import zlib
    return HUES[_HASH_ORDER[zlib.crc32((name or "").lower().encode("utf-8")) % len(_HASH_ORDER)]]


def type_color(doctype: str) -> str:
    return HUES.get(TYPE_HUE.get(doctype, ""), "") or hue_for(doctype)


def category_color(key: str) -> str:
    """Gruppenfarbe, je Kategorie innerhalb der Gruppe etwas heller/dunkler abgestuft."""
    from .. import tax
    if key not in tax.CATEGORIES:
        return HUES["slate"]
    group = tax.CATEGORIES[key][1]
    base = QColor(HUES[GROUP_HUE.get(group, "slate")])
    siblings = [k for k, v in tax.CATEGORIES.items() if v[1] == group]
    i = siblings.index(key)
    if active().multicolor:            # bunt wie eine Wellenform: Farbton je Kategorie weiterdrehen
        h, sat, v, _ = base.getHsvF()
        return QColor.fromHsvF(((h if h >= 0 else 0) + i * 0.11) % 1.0, max(sat, 0.8), max(v, 0.95)).name()
    shift = (i % 4) * 12 - 18  # -18, -6, +6, +18
    return (base.lighter(100 + shift) if shift > 0 else base.darker(100 - shift)).name()


def pill_colors(hex_color: str, pal: "Palette") -> tuple[QColor, QColor]:
    """(Hintergrund, Text) für farbige Marken."""
    base = QColor(hex_color)
    bg = QColor(base)
    bg.setAlpha(46 if pal.dark else 34)
    fg = base.lighter(118) if pal.dark else base.darker(145)
    return bg, fg


def dot_icon(hex_color: str, size: int = 12) -> QIcon:
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(hex_color))
    p.drawEllipse(QRectF(size * ratio * 0.2, size * ratio * 0.2, size * ratio * 0.6, size * ratio * 0.6))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return QIcon(pm)


def palette_for(theme_setting: str) -> Palette:
    if theme_setting in DESIGNS:
        return DESIGNS[theme_setting]
    if theme_setting == "dark":
        return DARK
    if theme_setting == "light":
        return LIGHT
    try:
        scheme = QGuiApplication.styleHints().colorScheme()
        return DARK if scheme == Qt.ColorScheme.Dark else LIGHT
    except Exception:
        return LIGHT


_ACTIVE: Palette | None = None


_ACCENTED: dict = {}


def with_accent(pal: Palette, accent: str) -> Palette:
    """Design mit eigener Akzentfarbe (Knöpfe, Markierungen, Fokus)."""
    if not accent or not QColor(accent).isValid():
        return pal
    key = (pal.name, accent.lower())
    if key not in _ACCENTED:
        from dataclasses import replace
        a = QColor(accent)
        bg = QColor(pal.bg)
        lum = 0.2126 * a.redF() + 0.7152 * a.greenF() + 0.0722 * a.blueF()
        mix = 0.22 if pal.dark else 0.16

        def blend(c1, c2, t):
            return QColor(round(c1.red() * (1 - t) + c2.red() * t), round(c1.green() * (1 - t) + c2.green() * t),
                          round(c1.blue() * (1 - t) + c2.blue() * t)).name()
        _ACCENTED[key] = replace(
            pal, accent=a.name(), accent_hover=(a.lighter(118) if pal.dark else a.darker(115)).name(),
            accent_fg="#111111" if lum > 0.55 else "#FFFFFF", accent_soft=blend(bg, a, mix),
            grad_from=a.lighter(135).name() if pal.grad_from else "")
    return _ACCENTED[key]


def current(theme_setting: str, accent: str = "") -> Palette:
    """Palette zum Einstellungswert – und Schriften, Größe und Symbolfarbe des Designs aktivieren."""
    global _ACTIVE, UI_FONT, DISPLAY, MONO, SERIF, _design_scale
    pal = with_accent(palette_for(theme_setting), accent)
    if pal is not _ACTIVE:
        _ACTIVE = pal
        UI_FONT, DISPLAY, MONO = _first_font(pal.ui_font), _first_font(pal.display_font), _first_font(pal.mono_font)
        SERIF = DISPLAY
        _design_scale = pal.scale
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.setFont(font())
    return pal


def active() -> Palette:
    return _ACTIVE or DARK


def _first_font(families: tuple) -> str:
    """Erste Schrift der Liste, die es auf diesem Rechner gibt (mitgelieferte Schriften zählen mit)."""
    try:
        from PySide6.QtGui import QFontDatabase
        have = set(QFontDatabase.families())
        for f in families:
            if f in have:
                return f
    except Exception:
        pass
    return families[-1]


def rad(x: float, cap: float | None = None) -> float:
    """Rundung im aktuellen Design (für selbst gezeichnete Flächen)."""
    v = x * active().radius
    return min(v, cap) if cap is not None else v


_TILE_CACHE: dict = {}


def _blurred(img, radius: float):
    """Weichzeichnen über eine Grafik-Szene (für das Leuchten hinter den Kacheln)."""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(img))
    eff = QGraphicsBlurEffect()
    eff.setBlurRadius(radius)
    eff.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(out.rect()), QRectF(0, 0, img.width(), img.height()))
    p.end()
    return out


def tile_icon(name: str, color: str, size: int = 28, glow: bool = True) -> QIcon:
    """Kräftiges Symbol wie die App-Kacheln auf sorasonic.eu: farbige Kachel mit Verlauf,
    Glanz oben, leichtes Leuchten dahinter und ein fettes weißes Symbol."""
    from . import solid_icons
    if _ACTIVE is not None and _ACTIVE.icon_tint:
        color = _ACTIVE.icon_tint
    if solid_icons.has(name):          # neu: volle Farbsymbole ohne Kachel und ohne Kontur
        return solid_icons.solid_icon(name, color, size)
    key = (name, color, size, glow)
    if key in _TILE_CACHE:
        return _TILE_CACHE[key]
    from PySide6.QtGui import QImage, QLinearGradient, QPainterPath, QPen
    ratio = 2
    S = size * ratio
    pad = S * 0.14 if glow else S * 0.04          # Platz fürs Leuchten
    tile = QRectF(pad, pad, S - 2 * pad, S - 2 * pad)
    rad = tile.width() * 0.28
    base = QColor(color)
    img = QImage(S, S, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    if glow:
        g = QImage(S, S, QImage.Format.Format_ARGB32_Premultiplied)
        g.fill(Qt.GlobalColor.transparent)
        gp = QPainter(g)
        gp.setRenderHint(QPainter.RenderHint.Antialiasing)
        gp.setPen(Qt.PenStyle.NoPen)
        gc = QColor(base)
        gc.setAlpha(200)
        gp.setBrush(gc)
        gp.drawRoundedRect(tile.adjusted(1, 3, -1, 1), rad, rad)
        gp.end()
        g = _blurred(g, S * 0.16)
        p = QPainter(img)
        p.setOpacity(0.85)
        p.drawImage(0, 0, g)
        p.end()
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    grad = QLinearGradient(tile.topLeft(), tile.bottomRight())
    grad.setColorAt(0.0, base.lighter(140))
    grad.setColorAt(0.55, base)
    grad.setColorAt(1.0, base.darker(125))
    path = QPainterPath()
    path.addRoundedRect(tile, rad, rad)
    p.fillPath(path, grad)
    # Glanz in der oberen Hälfte
    gloss = QLinearGradient(tile.topLeft(), tile.bottomLeft())
    gloss.setColorAt(0.0, QColor(255, 255, 255, 90))
    gloss.setColorAt(0.5, QColor(255, 255, 255, 0))
    p.fillPath(path, gloss)
    p.setPen(QPen(QColor(255, 255, 255, 45), ratio * 0.6))
    p.drawPath(path)
    # fettes weißes Symbol (Kontur verstärkt die dünnen Linien der Icon-Schrift)
    glyph = IC.get(name, name)
    f = QFont(ICON_FONT)
    f.setPixelSize(int(tile.height() * 0.58))
    gpath = QPainterPath()
    from PySide6.QtGui import QFontMetricsF
    fm = QFontMetricsF(f)
    br = fm.tightBoundingRect(glyph)
    gpath.addText(tile.center().x() - br.center().x(), tile.center().y() - br.center().y(), f, glyph)
    shadow = QColor(0, 0, 0, 60)
    p.translate(0, ratio * 0.6)
    p.fillPath(gpath, shadow)
    p.translate(0, -ratio * 0.6)
    p.setPen(QPen(QColor("#FFFFFF"), ratio * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(gpath)
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    ic = QIcon(pm)
    _TILE_CACHE[key] = ic
    return ic


def icon(name: str, color: str, size: int = 20) -> QIcon:
    from . import solid_icons
    if name != "add" and solid_icons.has(name):
        return solid_icons.solid_icon(name, color, size)
    glyph = IC.get(name, name)
    scr = QGuiApplication.primaryScreen()
    ratio = scr.devicePixelRatio() if scr else 2.0      # genau die Bildschirm-Skalierung -> scharf
    px = max(1, round(size * ratio))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    f = QFont(ICON_FONT)
    f.setPixelSize(int(px * 0.72))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, px, px), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return QIcon(pm)


# Logo: Soroban (japanischer Abakus) – 計 kei = berechnen; die Stäbe erinnern an Belegzeilen
LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect x="16" y="16" width="480" height="480" rx="112" fill="{tile}"/>
  <rect x="112" y="150" width="288" height="10" rx="5" fill="{rod}"/>
  <rect x="112" y="251" width="288" height="10" rx="5" fill="{rod}"/>
  <rect x="112" y="352" width="288" height="10" rx="5" fill="{rod}"/>
  <ellipse cx="170" cy="155" rx="34" ry="26" fill="{bead}"/>
  <ellipse cx="240" cy="155" rx="34" ry="26" fill="{bead}"/>
  <ellipse cx="340" cy="155" rx="34" ry="26" fill="#D97757"/>
  <ellipse cx="170" cy="256" rx="34" ry="26" fill="{bead}"/>
  <ellipse cx="300" cy="256" rx="34" ry="26" fill="#D97757"/>
  <ellipse cx="370" cy="256" rx="34" ry="26" fill="#D97757"/>
  <ellipse cx="200" cy="357" rx="34" ry="26" fill="#D97757"/>
  <ellipse cx="270" cy="357" rx="34" ry="26" fill="{bead}"/>
  <ellipse cx="340" cy="357" rx="34" ry="26" fill="{bead}"/>
</svg>"""


def logo_pixmap(size: int, variant: str = "dark", ratio: float = 1.0) -> QPixmap:
    """Logo gerendert. variant 'dark' = dunkle Kachel (App-Symbol), 'light' = helle Kachel."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    colors = {"dark": dict(tile="#2D2B27", rod="#6F6A60", bead="#F2EEE4"),
              "light": dict(tile="#EFEBE2", rod="#B4AE9F", bead="#2D2B27")}[variant]
    svg = LOGO_SVG.format(**colors)
    px = int(size * ratio)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def brand_logo_pixmap(height: int, ratio: float = 1.0, light: bool = False) -> QPixmap:
    """REO-Logo im Sorasonic-Glitch-Stil (RE weiß bzw. im hellen Modus fast schwarz, O orange)."""
    import sys
    from pathlib import Path
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    f = base / "assets" / "logo" / ("reo_logo_glitch_light.png" if light else "reo_logo_glitch.png")
    pm = QPixmap(str(f))
    if pm.isNull():
        return QPixmap()
    pm = pm.scaledToHeight(int(height * ratio), Qt.TransformationMode.SmoothTransformation)
    pm.setDevicePixelRatio(ratio)
    return pm


def side_logo_pixmap(height: int, ratio: float = 1.0, light: bool = False) -> QPixmap:
    """Pillen-Logo „reo“ in den Farben des aktiven Designs, mit Luft oben für die Seitenleiste."""
    from PySide6.QtCore import QRectF as _R

    from . import brand
    pal = active()
    pill_h = height * 0.46                       # Pille überall gleich groß – mit oder ohne Leuchten
    src = brand.pill_rect()
    pill_w = pill_h * src.width() / src.height()
    glow = pal.dark
    m = pill_h * 0.22 if glow else 0.0           # Platz fürs Leuchten (darf über den Rand hinaus schimmern)
    left, top = 8.0, height * 0.14
    w, h = left + pill_w + m, top + pill_h + m + height * 0.02
    out = QPixmap(max(1, round(w * ratio)), max(1, round(h * ratio)))
    out.setDevicePixelRatio(ratio)                                  # vor dem Zeichnen: logische Koordinaten
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    brand.paint(p, _R(left - m, top - m, pill_w + 2 * m, pill_h + 2 * m), pal, glow=glow)
    p.end()
    return out


def side_icon_pixmap(size: int, ratio: float = 1.0) -> QPixmap:
    from . import brand
    return brand.pixmap(active(), size, ratio, tile=True)


def app_icon() -> QIcon:
    """REO-Kachel („reo“ auf Akzent-Verlauf) im aktiven Design, in allen gängigen Symbolgrößen."""
    from . import brand
    ic = QIcon()
    for s_ in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        ic.addPixmap(brand.pixmap(active(), s_, 1.0, tile=True))
    return ic


def _fams(fams: tuple) -> str:
    return ", ".join(f'"{f}"' for f in fams)


def stylesheet(c: Palette) -> str:
    def R(x: float, cap: float = 99) -> str:
        """Rundung im Design – gedeckelt, weil Qt zu große Radien (> halbe Höhe) einfach ignoriert."""
        return f"{round(min(x * c.radius, cap))}px"

    bw = c.border_w
    UI, DSP, MON = _fams(c.ui_font), _fams(c.display_font), _fams(c.mono_font)
    win_bg = c.bg_grad or c.bg
    g_from = c.grad_from or c.accent
    primary = (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {g_from}, stop:1 {c.accent})"
               if c.grad_from else c.accent)
    primary_hover = (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {QColor(g_from).lighter(115).name()}, "
                     f"stop:1 {c.accent_hover})" if c.grad_from else c.accent_hover)
    if c.bevel:
        # Windows-98-3D: hell oben/links, dunkel unten/rechts (gedrückt umgekehrt)
        out = "border-style: solid; border-width: 2px; border-color: #FFFFFF #404040 #404040 #FFFFFF;"
        inset = "border-style: solid; border-width: 2px; border-color: #808080 #FFFFFF #FFFFFF #808080;"
        button = f"QPushButton {{ background: #C0C0C0; {out} border-radius: 0; padding: 5px 14px; font-weight: 400; color: #000; }}\n" \
                 f"QPushButton:hover {{ background: #CFCFCF; }}\n" \
                 f"QPushButton:pressed {{ {inset} }}\n"
        inputs_border = inset
        card_border = out
    else:
        button = f"QPushButton {{ background: transparent; border: {bw}px solid {c.border}; border-radius: {R(12, 14)}; padding: 7px 16px; font-weight: 700; }}\n" \
                 f"QPushButton:hover {{ background: {c.hover}; }}\n" \
                 f"QPushButton:pressed {{ background: {c.selected}; }}\n"
        inputs_border = f"border: {bw}px solid {c.border};"
        card_border = f"border: {bw}px solid {c.border};"
    nav_sel = f"border-left: 3px solid {c.accent}; border-top-left-radius: 2px; border-bottom-left-radius: 2px;" \
        if c.nav_indicator else ""
    retro_side = "QWidget#sidebar { border-right: 2px solid #808080; }\n" if c.bevel else ""
    title_bar = (f"QLabel#pageTitle {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c.accent}, "
                 f"stop:1 {c.grad_from}); color: #FFFFFF; padding: 3px 10px; }}\n") if c.bevel else ""
    return f"""
* {{ font-family: {UI}; font-size: {pt(9.5)}; font-weight: {c.weight}; color: {c.text}; }}
QMainWindow, QDialog {{ background: {win_bg}; }}
#page {{ background: {c.bg if not c.bg_grad else "transparent"}; }}
QStackedWidget {{ background: transparent; }}
QWidget#sidebar {{ background: {c.side}; border-right: {bw}px solid {c.border}; }}
{retro_side}QLabel#appTitle {{ font-family: {DSP}; font-weight: {c.display_weight}; font-size: {pt(19)}; color: {c.text}; padding: 2px 0; }}
QLabel#pageTitle {{ font-family: {DSP}; font-weight: {c.display_weight}; font-size: {pt(24)}; color: {c.text}; }}
{title_bar}QLabel#sectionTitle {{ font-family: {DSP}; font-weight: {min(c.display_weight, 800)}; font-size: {pt(13)}; color: {c.text}; }}
QLabel#monoLabel {{ font-family: {MON}; font-weight: 700; font-size: {pt(7.6)}; color: {c.faint}; }}
QLabel#muted, QLabel[muted="true"] {{ color: {c.muted}; }}
QLabel#faint {{ color: {c.faint}; font-size: {pt(9)}; }}
QLabel#hint {{ color: {c.muted}; font-size: {pt(9)}; }}
QLabel#fileTarget {{ color: {c.muted}; background: {c.side}; {inputs_border}
    border-radius: {R(8)}; padding: 8px 10px; font-family: {MON}; font-size: {pt(9)}; }}
QLabel#bigNumber {{ font-family: {DSP}; font-weight: {c.display_weight}; font-size: {pt(25)}; }}
QLabel#badge {{ background: {c.accent}; color: {c.accent_fg}; border-radius: {R(9, 9)}; padding: 0 7px;
    font-size: {pt(8)}; font-weight: 600; min-height: 18px; }}
QLabel#preview {{ background: {c.side}; {card_border} border-radius: {R(18)}; }}
QLabel#warnBox {{ background: {c.accent_soft}; color: {c.text}; border-radius: {R(8)}; padding: 8px 12px; }}
QLabel#okBox {{ color: {c.ok}; padding: 2px 0; }}
QLineEdit[missing="true"], QComboBox[missing="true"] {{ border: {max(bw, 1)}px solid {c.accent}; background: {c.accent_soft}; }}
QLabel#confirmKey {{ color: {c.muted}; }}
QLabel#confirmVal {{ color: {c.text}; font-weight: 700; }}
QLabel#emptyIcon {{ font-family: "{ICON_FONT}"; font-size: {pt(40)}; color: {c.faint}; }}

QLabel#brandLogo {{ background: transparent; padding: 0px 0px 2px 0px; }}
QFrame#viewer {{ background: {c.bg}; }}
QFrame#viewerBar {{ background: {c.side}; border-bottom: {bw}px solid {c.border}; }}
QPlainTextEdit#viewerText {{ background: {c.side}; border: none; padding: 40px 80px; font-size: {pt(11)}; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; padding: 0; }}
QListWidget#nav::item {{ padding: 3px 8px; margin: 1px 4px; border-radius: {R(12)}; color: {c.text}; }}
QListWidget#nav::item:hover {{ background: {c.hover}; }}
QListWidget#nav::item:selected {{ background: {c.selected}; color: {c.text}; font-weight: 700; {nav_sel} }}
QListWidget#nav::item:disabled {{ color: {c.faint}; font-family: {MON}; font-weight: 700; font-size: {pt(7.4)}; padding-top: 16px; background: transparent; }}

QListWidget {{ background: {c.surface}; {inputs_border} border-radius: {R(8)}; outline: none;
    color: {c.text}; padding: 2px; }}
QListWidget::item {{ padding: 4px 8px; border-radius: {R(6)}; }}
QListWidget::item:selected {{ background: {c.selected}; color: {c.text}; }}
QListView#docList, QListWidget#inboxList {{ background: transparent; border: none; outline: none; }}
QListWidget#inboxList::item {{ padding: 6px 8px; border-radius: {R(8)}; color: {c.text}; }}
QListWidget#inboxList::item:hover {{ background: {c.hover}; }}
QListWidget#inboxList::item:selected {{ background: {c.selected}; color: {c.text}; }}

QLineEdit, QComboBox, QDateEdit, QTimeEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {c.surface}; {inputs_border} border-radius: {R(8, 12)}; padding: 6px 9px;
    selection-background-color: {c.accent}; selection-color: {c.accent_fg}; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {c.accent}; }}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QTimeEdit:disabled, QSpinBox:disabled {{ color: {c.faint}; }}
QLineEdit#search {{ border-radius: {R(20, 19)}; padding: 9px 16px 9px 6px; font-size: {pt(10.5)}; background: {c.surface}; }}
QLabel#emptyHint {{ color: {c.faint}; font-size: {pt(10)}; background: transparent; }}
QLineEdit[readOnly="true"] {{ color: {c.muted}; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: none; border: none; width: 0; }}
QComboBox QAbstractItemView {{ background: {c.surface}; border: {bw}px solid {c.border}; border-radius: {R(8)};
    selection-background-color: {c.selected}; selection-color: {c.text}; outline: none; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QTimeEdit::up-button, QTimeEdit::down-button {{ width: 0; border: none; }}

{button}QPushButton:disabled {{ color: {c.faint}; }}
QPushButton#primary {{ background: {primary}; color: {c.accent_fg}; border: none; border-radius: {R(12, 14)}; font-weight: 800; }}
QPushButton#primary:hover {{ background: {primary_hover}; }}
QPushButton#primary:disabled {{ background: {c.accent_soft}; border-color: {c.accent_soft}; color: {c.muted}; }}
QPushButton#cream {{ background: {c.text}; color: {c.bg}; border: none; font-weight: 800; }}
QPushButton#cream:hover {{ background: {c.muted}; }}
QPushButton#sidePhone {{ background: transparent; border: {max(bw, 1)}px solid {c.accent}; color: {c.text}; border-radius: {R(12, 14)}; padding: 6px 10px; font-weight: 700; }}
QPushButton#sidePhone:hover {{ background: {c.accent_soft}; }}
QPushButton#ghost, QToolButton {{ background: transparent; border: none; border-radius: {R(8)}; padding: 6px 10px; }}
QPushButton#ghost:hover, QToolButton:hover {{ background: {c.hover}; }}
QPushButton#danger {{ color: {c.danger}; }}
QPushButton#linkBtn {{ background: transparent; border: none; color: {c.accent}; padding: 2px 4px; font-size: {pt(9)}; font-weight: 600; }}
QPushButton#linkBtn:hover {{ text-decoration: underline; }}
QToolButton::menu-indicator {{ image: none; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: {R(5, 8)}; border: {bw}px solid {c.faint}; background: {c.surface}; }}
QCheckBox::indicator:checked {{ background: {c.accent}; border-color: {c.accent}; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 9px; border: {bw}px solid {c.faint}; background: {c.surface}; }}
QRadioButton::indicator:checked {{ border: {bw}px solid {c.accent};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {c.accent}, stop:0.52 {c.accent},
                                stop:0.6 {c.surface}, stop:1 {c.surface}); }}
QRadioButton::indicator:hover, QCheckBox::indicator:hover {{ border-color: {c.accent}; }}

QFrame#card {{ background: {c.surface}; {card_border} border-radius: {R(18)}; }}
QFrame#selectionBar {{ background: {c.surface}; {card_border} border-radius: {R(12)}; }}
QFrame#dropOverlay {{ background: {c.accent_soft}; border: 2px dashed {c.accent}; border-radius: {R(18)}; }}
QFrame#sep {{ background: {c.border}; max-height: 1px; min-height: 1px; border: none; }}

QTableWidget {{ background: {c.surface}; {inputs_border} border-radius: {R(12)}; gridline-color: transparent;
    selection-background-color: {c.selected}; selection-color: {c.text}; outline: none; alternate-background-color: {c.bg}; }}
QTableWidget::item {{ padding: 4px 8px; border-bottom: 1px solid {c.border}; }}
QHeaderView::section {{ background: {c.surface if not c.bevel else "#C0C0C0"}; color: {c.faint if not c.bevel else "#000"}; font-family: {MON}; border: none; border-bottom: {bw}px solid {c.border};
    padding: 8px; font-size: {pt(9)}; font-weight: 700; }}
QTableCornerButton::section {{ background: {c.surface}; border: none; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ background: {c.surface}; color: {c.muted}; padding: 7px 18px; margin-right: 6px; border-radius: {R(15, 15)}; {card_border} font-weight: 700; min-width: 0; }}
QTabBar::tab:hover:!selected {{ background: {c.hover}; color: {c.text}; }}
QTabBar::tab:selected {{ background: {c.accent}; color: {c.accent_fg}; border-color: {c.accent}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c.border}; border-radius: {R(4, 4)}; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {c.faint}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c.border}; border-radius: {R(4, 4)}; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; width: 0; height: 0; }}

QSplitter::handle {{ background: {c.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QMenu {{ background: {c.surface}; border: {bw}px solid {c.border}; border-radius: {R(10)}; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: {R(6)}; }}
QMenu::item:selected {{ background: {c.hover}; }}
QMenu::separator {{ height: 1px; background: {c.border}; margin: 4px 8px; }}
QToolTip {{ background: {c.surface}; color: {c.text}; border: 1px solid {c.border}; border-radius: {R(6)}; padding: 5px 8px; }}
QStatusBar {{ background: {c.side}; color: {c.muted}; border-top: {bw}px solid {c.border}; padding-left: 8px; }}
QStatusBar::item {{ border: none; }}
QCalendarWidget QWidget {{ alternate-background-color: {c.surface}; }}
QCalendarWidget QToolButton {{ color: {c.text}; }}
QCalendarWidget QAbstractItemView {{ selection-background-color: {c.accent}; selection-color: {c.accent_fg}; }}
QGroupBox {{ border: none; margin-top: 18px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 0; color: {c.muted}; }}
"""


def set_dark_titlebar(widget, dark: bool) -> None:
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        # Windows 11: Titelleistenfarbe an Hintergrund anpassen
        a = active()
        col = a.bg if a.dark == dark else (DARK.bg if dark else LIGHT.bg)
        r, g, b = int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)
        cref = ctypes.c_int(r | (g << 8) | (b << 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cref), ctypes.sizeof(cref))
    except Exception:
        pass
