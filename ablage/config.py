"""Einstellungen (JSON in %APPDATA%\\REO\\settings.json)."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

_ROAMING = Path(os.environ.get("APPDATA", Path.home()))
# für Tests umlenkbar (ältere Variablennamen bleiben gültig)
_OVERRIDE = (os.environ.get("REO_HOME") or os.environ.get("KURATAX_HOME") or os.environ.get("KEIZEI_HOME")
             or os.environ.get("ABLAGE_HOME"))
APPDATA = Path(_OVERRIDE) if _OVERRIDE else _ROAMING / "REO"
SETTINGS_FILE = APPDATA / "settings.json"

# Umzug aus früheren Namen der App: KuraTax (zuletzt), davor KeiZei, davor Ablage
if not _OVERRIDE and not APPDATA.exists():
    for _old in (_ROAMING / "KuraTax", _ROAMING / "KeiZei", _ROAMING / "Ablage"):
        if (_old / "settings.json").exists():
            try:
                shutil.copytree(_old, APPDATA)
            except OSError:
                pass
            break


def _default_library() -> str:
    return str(Path.home() / "Documents" / "REO")


@dataclass
class Settings:
    library: str = field(default_factory=_default_library)
    watch_folders: list[str] = field(default_factory=list)
    import_mode: str = "move"          # move | copy  (Hinzufügen / Hineinziehen) – Standard: verschieben
    watch_import_mode: str = "move"    # copy | move  (überwachte Ordner)
    watch_invoices_only: bool = True   # aus Import-Ordnern nur Rechnungen/Quittungen/Gutschriften/Mahnungen
    theme: str = "system"              # system | light | dark | Design-Name (theme.DESIGNS)
    ui_scale: str = "normal"           # compact | normal | large
    tax_enabled: bool = True           # Steuer-Funktionen an/aus (nur Ablage, wenn aus)
    tax_mode: str = "both"             # employee | business | both
    side_folders: str = "both"         # Seitenleiste: in (eingehend) | out (Kundenrechnungen) | both
    name_pattern: str = "{firma}-{art}-{datum}"
    folder_pattern: str = "{firma}"
    auto_file_amazon: bool = True
    auto_file_known: bool = False
    invoices_tax_relevant: bool = True
    confirm_before_filing: bool = True
    # Kundenrechnungen (Einnahmen)
    own_names: str = ""                # eure Firma/Namen, Komma-getrennt – erkennt eigene Rechnungen automatisch
    vat_mode: str = "small"            # small = Kleinunternehmer (§19 UStG) | regular = Regelbesteuerung
    payment_days: int = 14             # Zahlungsziel, falls auf der Rechnung keins steht
    out_folder_pattern: str = "Kundenrechnungen/{jahr}"
    out_name_pattern: str = "{datum}-{nummer}-{firma}"
    name_mode: str = "smart"           # smart | original | date (beim Ablegen)
    # ---- Zusatzfunktionen (Einstellungen → Zusatzfunktionen). Was es oft schon in eigener Software
    # gibt (Rechnungen schreiben, Mahnen, Bank), ist bewusst aus, bis man es einschaltet.
    feat_einvoice: bool = True         # E-Rechnungen (ZUGFeRD / XRechnung) exakt auslesen
    feat_palette: bool = True          # Schnellsuche Strg+K
    feat_writer: bool = False          # Kundenrechnungen in REO schreiben
    feat_dunning: bool = False         # Zahlungserinnerungen für überfällige Rechnungen
    feat_bank: bool = False            # Kontoauszug (CSV) abgleichen
    feat_recurring: bool = False       # fehlende wiederkehrende Rechnungen erkennen
    feat_warranty: bool = False        # Garantie-Ablauf merken
    feat_review: bool = False          # Jahresrückblick
    feat_phone: bool = False           # Handy-Scan über WLAN
    # Rechnungen schreiben: Absender & Nummernkreis
    inv_sender: str = ""               # Name + Anschrift (mehrzeilig)
    inv_contact: str = ""              # E-Mail / Telefon
    inv_bank: str = ""                 # Bank, IBAN, BIC
    inv_taxid: str = ""                # Steuernummer oder USt-IdNr.
    inv_no_pattern: str = "RE-{jahr}-{nr}"
    inv_next_no: int = 1
    inv_footer: str = "Vielen Dank für Ihren Auftrag!"
    inv_logo: str = ""                 # Logo oben rechts auf der Rechnung (Kopie in %APPDATA%\REO\logo)
    inv_terms_mode: str = "none"       # AGB: none | note (Hinweissatz) | attach (als eigene Seite anhängen)
    inv_terms: str = ""                # AGB-Text (für „attach“)
    inv_terms_url: str = ""            # wo die AGB online stehen (für den Hinweissatz, optional)
    customers: dict = field(default_factory=dict)   # Kunde -> Anschrift (gelernt beim Schreiben)
    # Design-Extras
    accent_color: str = ""             # eigene Akzentfarbe über jedem Design ("" = Farbe des Designs)
    night_theme: str = ""              # abends automatisch dieses Design ("" = aus)
    night_from: str = "20:00"
    night_to: str = "07:00"
    tax_setup_done: bool = False       # Einrichtung beim ersten Start (Steuermodus/Umsatzsteuer) erledigt
    own_logo: str = ""                 # eigenes Logo oben links (Kopie in %APPDATA%\REO\logo), leer = REO-Logo
    anim_sheets: bool = True           # Auto-Orga: Blätter fliegen sichtbar in ihre Ordner
    templates: dict = field(default_factory=dict)  # eigene Ordner-Vorlagen
    window_geometry: str = ""

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        APPDATA.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
