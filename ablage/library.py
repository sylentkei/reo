"""Bibliothek: Eingang, Ablegen (umbenennen + einsortieren), Index, Hintergrundjobs."""
from __future__ import annotations

import json
import os
import shutil
import traceback
from pathlib import Path

from PySide6.QtCore import QFile, QObject, QRunnable, QThreadPool, Signal

from .config import Settings
from .db import Database, Doc
from .extract import extract_text, is_supported
from . import einvoice
from .suggest import INVOICE_TYPES, SUGGEST_VERSION, apply_pattern, folder_from_pattern, guess_amounts, guess_company, \
    guess_currency, guess_date, guess_doctype, guess_invoice_no, suggest


class _Job(QRunnable):
    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.setAutoDelete(True)

    def run(self):
        try:
            self.fn(*self.args)
        except Exception:
            traceback.print_exc()


class Library(QObject):
    inbox_changed = Signal()
    docs_changed = Signal()
    status = Signal(str)
    busy = Signal(int)              # laufende Hintergrundjobs
    _auto_file = Signal(str)        # intern: Worker -> GUI-Thread

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.root = Path(settings.library)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.root)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(max(1, min(3, (os.cpu_count() or 2) // 2)))
        self._running = 0
        self._auto_file.connect(self._do_auto_file)
        self._preset_folder: dict[str, str] = {}
        self._preset_out: set[str] = set()
        # Unfertige Eingangs-Einträge (z.B. nach Absturz) neu einlesen; nach einem Update der
        # Erkennung vorhandene Vorschläge mit dem schon gelesenen Text neu berechnen (ohne OCR)
        for row in self.db.inbox_items():
            if not Path(row["src"]).exists():
                continue
            if not row["meta"]:
                self._start(self._analyze, row["src"])
            else:
                data = json.loads(row["meta"])
                if data.get("info", {}).get("v") != SUGGEST_VERSION:
                    self._start(self._analyze, row["src"], data.get("doc", {}).get("text"))

    # ------------------------------------------------------------ jobs
    def _start(self, fn, *args):
        self._running += 1
        self.busy.emit(self._running)

        def wrapped(*a):
            try:
                fn(*a)
            finally:
                self._running -= 1
                self.busy.emit(self._running)
        self.pool.start(_Job(wrapped, *args))

    # ------------------------------------------------------------ Eingang
    def add_paths(self, paths: list[str], origin: str = "drop", folder: str | None = None,
                  outgoing: bool = False) -> int:
        """folder: Zielordner vorgeben (z.B. Datei auf einen Ordner in der Seitenleiste gezogen).
        outgoing: als Kundenrechnung (Einnahme) behandeln, z.B. im Bereich Kundenrechnungen hinzugefügt."""
        n = 0
        for p in paths:
            path = Path(p)
            files = [f for f in path.rglob("*") if f.is_file()] if path.is_dir() else [path]
            for f in files:
                # Dateien in der Bibliothek nur über einen überwachten Import-Ordner in den Eingang
                if not is_supported(f) or (self._inside_library(f) and origin != "watch"):
                    continue
                if f.suffix.lower() == ".xml" and not (self.settings.feat_einvoice
                                                       and einvoice.looks_like_einvoice_file(f)):
                    continue        # nur echte E-Rechnungen, keine beliebigen XML-Dateien
                if self._inside_library(f) and f.relative_to(self.root).as_posix() in self.db.all_relpaths():
                    continue
                if self.db.inbox_add(str(f), origin):
                    n += 1
                    if folder is not None:
                        self._preset_folder[str(f)] = folder
                    if outgoing:
                        self._preset_out.add(str(f))
                    self._start(self._analyze, str(f))
        if n:
            self.inbox_changed.emit()
            self.status.emit(f"{n} Dokument{'e' if n != 1 else ''} im Eingang – wird gelesen …")
        return n

    def _inside_library(self, f: Path) -> bool:
        try:
            f.resolve().relative_to(self.root.resolve())
            return True
        except ValueError:
            return False

    def _analyze(self, src: str, text: str | None = None):
        path = Path(src)
        if not path.exists():
            self.db.inbox_remove(src)
            self.inbox_changed.emit()
            return
        if text is None:
            text = extract_text(path)
        force_out = src in self._preset_out
        self._preset_out.discard(src)
        doc, info = suggest(text, path, self.db, self.settings, force_out=force_out)
        if self.settings.feat_einvoice:
            einv = einvoice.from_path(path)
            if einv:
                einvoice.apply(doc, info, einv, self.settings, self.db)
                if force_out:
                    doc.direction = "out"
        if self._skip_non_invoice(src, text, doc):
            self._preset_folder.pop(src, None)
            self.db.inbox_remove(src)
            self.inbox_changed.emit()
            self.status.emit(f"Übersprungen (keine Rechnung): {path.name} – bleibt im Ordner liegen")
            return
        preset = self._preset_folder.pop(src, None)
        if preset is not None:
            info["folder"] = preset
        elif doc.direction == "out":
            info["folder"] = folder_from_pattern(self.settings.out_folder_pattern, doc)
        elif not info["folder"]:
            info["folder"] = folder_from_pattern(self.settings.folder_pattern, doc)
        meta = json.dumps({"doc": json.loads(doc.to_json()), "info": info}, ensure_ascii=False)
        self.db.inbox_set_meta(src, meta)
        self.inbox_changed.emit()
        if info.get("auto_ok"):
            self._auto_file.emit(src)

    def _skip_non_invoice(self, src: str, text: str, doc: Doc) -> bool:
        """Aus Import-Ordnern (z.B. Downloads) nur Rechnungen übernehmen – alles andere bleibt unberührt liegen.
        Selbst hineingezogene/hinzugefügte Dateien kommen immer an. Ohne lesbaren Text (z.B. misslungene OCR)
        wird nichts aussortiert, weil REO dann nicht entscheiden kann."""
        if not getattr(self.settings, "watch_invoices_only", False):
            return False
        if not text.strip() or doc.direction == "out" or doc.doctype in INVOICE_TYPES or doc.order_no:
            return False
        origin = next((r["origin"] for r in self.db.inbox_items() if r["src"] == src), "")
        return origin == "watch"

    def _do_auto_file(self, src: str):
        item = self.inbox_item(src)
        if not item:
            return
        doc, info, origin = item
        try:
            rel = self.file_item(src, doc, info.get("folder", ""), origin)
            self.status.emit(f"Automatisch abgelegt: {rel}")
        except OSError as e:
            self.status.emit(f"Konnte nicht ablegen: {e}")

    def inbox_item(self, src: str) -> tuple[Doc, dict, str] | None:
        for row in self.db.inbox_items():
            if row["src"] == src:
                if not row["meta"]:
                    return None
                data = json.loads(row["meta"])
                return Doc.from_json(json.dumps(data["doc"])), data.get("info", {}), row["origin"]
        return None

    def inbox(self) -> list[dict]:
        out = []
        for row in self.db.inbox_items():
            meta = json.loads(row["meta"]) if row["meta"] else None
            out.append({"src": row["src"], "origin": row["origin"], "ready": meta is not None,
                        "doc": Doc.from_json(json.dumps(meta["doc"])) if meta else None,
                        "info": meta.get("info", {}) if meta else {}})
        return out

    def dismiss(self, src: str):
        self.db.inbox_remove(src)
        self.inbox_changed.emit()

    # ------------------------------------------------------------ Ablegen
    def target_name(self, doc: Doc, src: Path, name_mode: str = "smart") -> str:
        """smart = Vorschlag (Firma-Art-Datum) · original = Name bleibt · date = Datum + Originalname"""
        from .suggest import clean_part
        if name_mode == "original":
            return clean_part(src.stem) + src.suffix.lower()
        if name_mode == "date":
            return f"{doc.doc_date}-{clean_part(src.stem)}" + src.suffix.lower()
        pattern = self.settings.out_name_pattern if doc.direction == "out" else self.settings.name_pattern
        return apply_pattern(pattern, doc) + src.suffix.lower()

    def _unique(self, dest: Path, ignore: Path | None = None) -> Path:
        if not dest.exists() or (ignore is not None and dest.resolve() == ignore.resolve()):
            return dest
        i = 2
        while True:
            cand = dest.with_name(f"{dest.stem}-{i}{dest.suffix}")
            if not cand.exists():
                return cand
            i += 1

    def file_item(self, src: str, doc: Doc, folder: str, origin: str = "drop", name_mode: str = "smart") -> str:
        srcp = Path(src)
        folder = folder.strip().strip("/\\").replace("\\", "/")
        dest_dir = self.root / folder if folder else self.root
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = self._unique(dest_dir / self.target_name(doc, srcp, name_mode))
        mode = self.settings.watch_import_mode if origin in ("watch", "phone") else self.settings.import_mode
        if mode == "move":
            shutil.move(str(srcp), dest)
        else:
            shutil.copy2(srcp, dest)
        doc.relpath = dest.relative_to(self.root).as_posix()
        doc.title = dest.stem
        doc.size = dest.stat().st_size
        doc.id = None
        if doc.direction == "out" and not doc.paid_date and doc.due_date:
            # Erinnerung zur Fälligkeit: „Wurde die Rechnung bezahlt?“
            doc.remind_at = f"{doc.due_date}T09:00"
            doc.remind_repeat = ""
            doc.remind_note = self._pay_note(doc)
        self.db.save(doc)
        if doc.direction != "out":
            self.db.learn(doc, folder)
        self.db.inbox_remove(src)
        self.inbox_changed.emit()
        self.docs_changed.emit()
        return doc.relpath

    # ------------------------------------------------------------ Kundenrechnungen: bezahlt / offen
    PAY_NOTE = "Bezahlt? "

    def _pay_note(self, d: Doc) -> str:
        from .suggest import fmt_money
        nr = f" {d.invoice_no}" if d.invoice_no else ""
        return f"{self.PAY_NOTE}Rechnung{nr} an {d.company or 'Kunde'} über {fmt_money(d.amount, d.currency)}"

    @staticmethod
    def _set_eur_from_bank(d, eur: float | None, day: str) -> bool:
        """Fremdwährungs-Beleg ohne Euro-Betrag: tatsächlich gebuchten Euro-Betrag vom Konto übernehmen."""
        if eur is None or (d.currency or "EUR") == "EUR" or d.amount_eur is not None or not d.amount:
            return False
        d.amount_eur = round(abs(eur), 2)
        d.fx_rate = round(d.amount / d.amount_eur, 6)
        d.fx_source = "Kontoauszug " + ".".join(reversed(day[:10].split("-")))
        return True

    def set_eur_from_bank(self, doc_id: int, eur: float, day: str) -> bool:
        d = self.db.get(doc_id)
        if d is not None and self._set_eur_from_bank(d, eur, day):
            self.db.save(d)
            return True
        return False

    def mark_paid(self, doc_id: int, paid: str | None = None, received_eur: float | None = None) -> None:
        """Als bezahlt abhaken (Datum = Zahlungseingang). Die Zahlungs-Erinnerung verschwindet;
        das Steuerjahr folgt dem Zahlungseingang (EÜR: Zuflussprinzip)."""
        from datetime import date
        d = self.db.get(doc_id)
        if d is None:
            return
        d.paid_date = paid or date.today().isoformat()
        self._set_eur_from_bank(d, received_eur, d.paid_date)
        if d.remind_note.startswith(self.PAY_NOTE):
            d.remind_at, d.remind_repeat, d.remind_note = "", "", ""
        if d.tax_relevant:
            d.tax_year = int(d.paid_date[:4])
        self.db.save(d)
        self.docs_changed.emit()

    def mark_open(self, doc_id: int) -> None:
        d = self.db.get(doc_id)
        if d is None:
            return
        d.paid_date = ""
        if d.due_date and not d.remind_at:
            d.remind_at, d.remind_note = f"{d.due_date}T09:00", self._pay_note(d)
        if d.tax_relevant and d.doc_date:
            d.tax_year = int(d.doc_date[:4])
        self.db.save(d)
        self.docs_changed.emit()

    def set_outgoing(self, doc_id: int, out: bool) -> None:
        """Ein abgelegtes Dokument nachträglich als Kundenrechnung (oder wieder als Ausgabe) markieren."""
        from datetime import date, timedelta
        d = self.db.get(doc_id)
        if d is None:
            return
        d.direction = "out" if out else "in"
        if out:
            d.tax_category = "E-Einnahmen" if d.tax_relevant or not d.tax_category else d.tax_category
            d.tax_relevant = 1
            if not d.due_date and d.doc_date:
                d.due_date = (date.fromisoformat(d.doc_date) +
                              timedelta(days=int(self.settings.payment_days or 14))).isoformat()
            if not d.paid_date and d.due_date:
                d.remind_at, d.remind_note = f"{d.due_date}T09:00", self._pay_note(d)
        else:
            if d.tax_category == "E-Einnahmen":
                d.tax_category = ""
            if d.remind_note.startswith(self.PAY_NOTE):
                d.remind_at, d.remind_repeat, d.remind_note = "", "", ""
            d.due_date, d.paid_date = "", ""
        self.db.save(d)
        self.docs_changed.emit()

    def update_doc(self, doc: Doc, folder: str | None = None, rename: bool = True) -> Doc:
        """Speichert Metadaten; benennt die Datei bei Bedarf um / verschiebt sie."""
        cur = self.root / doc.relpath
        if cur.exists() and (rename or folder is not None):
            cur_folder = Path(doc.relpath).parent.as_posix()
            cur_folder = "" if cur_folder == "." else cur_folder
            new_folder = cur_folder if folder is None else folder.strip().strip("/\\").replace("\\", "/")
            new_name = self.target_name(doc, cur) if rename else cur.name
            dest = self.root / new_folder / new_name if new_folder else self.root / new_name
            if dest.resolve() != cur.resolve():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest = self._unique(dest, ignore=cur)
                shutil.move(str(cur), dest)
                doc.relpath = dest.relative_to(self.root).as_posix()
                self._remove_empty_dirs(cur.parent)
            doc.title = Path(doc.relpath).stem
            self.db.learn(doc, new_folder)
        self.db.save(doc)
        self.docs_changed.emit()
        return doc

    def delete_doc(self, doc: Doc) -> bool:
        p = self.root / doc.relpath
        ok = True
        if p.exists():
            res = QFile.moveToTrash(str(p))  # in den Papierkorb, nicht endgültig löschen
            ok = bool(res[0] if isinstance(res, tuple) else res)
        if ok or not p.exists():
            self.db.delete(doc.id)
            self._remove_empty_dirs(p.parent)
            self.docs_changed.emit()
            return True
        return False

    def _remove_empty_dirs(self, d: Path):
        try:
            while d != self.root and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
        except OSError:
            pass

    def path_of(self, doc: Doc) -> Path:
        return self.root / doc.relpath

    def folders(self) -> list[tuple[str, int]]:
        """Alle Ordner (auch verschachtelte und leere) mit Anzahl Dokumente inkl. Unterordnern,
        sortiert als Baum: [('Amazon', 12), ('Steuer', 5), ('Steuer/2026', 3), ...]"""
        counts: dict[str, int] = {}
        for rel in self.db.all_relpaths():
            parts = rel.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                key = "/".join(parts[:i])
                counts[key] = counts.get(key, 0) + 1
        try:
            for dirpath, dirnames, _ in os.walk(self.root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                rel = Path(dirpath).relative_to(self.root).as_posix()
                if rel != ".":
                    counts.setdefault(rel, 0)
        except OSError:
            pass
        return sorted(counts.items(), key=lambda kv: [p.lower() for p in kv[0].split("/")])

    def create_folder(self, parent: str, name: str) -> str:
        from .suggest import clean_part
        name = clean_part(name)
        if not name:
            raise OSError("Ungültiger Ordnername")
        rel = f"{parent}/{name}" if parent else name
        (self.root / rel).mkdir(parents=True, exist_ok=False)
        self.docs_changed.emit()
        return rel

    def rename_folder(self, old: str, new_name: str) -> str:
        from .suggest import clean_part
        new_name = clean_part(new_name)
        if not new_name:
            raise OSError("Ungültiger Ordnername")
        parent = old.rsplit("/", 1)[0] if "/" in old else ""
        new = f"{parent}/{new_name}" if parent else new_name
        if new == old:
            return old
        if (self.root / new).exists():
            raise OSError(f"„{new_name}“ gibt es dort schon")
        os.rename(self.root / old, self.root / new)
        self.db.rename_folder_prefix(old, new)
        # überwachter Ordner mitziehen
        old_abs, new_abs = str(self.root / old), str(self.root / new)
        self.settings.watch_folders = [new_abs if w == old_abs else w for w in self.settings.watch_folders]
        self.settings.save()
        self.docs_changed.emit()
        return new

    def delete_folder_if_empty(self, rel: str) -> bool:
        p = self.root / rel
        try:
            if any(p.iterdir()):
                return False
            p.rmdir()
        except OSError:
            return False
        self.docs_changed.emit()
        return True

    # ------------------------------------------------------------ Alles löschen
    def reset_all(self) -> tuple[int, int]:
        """Leert REO: Inhalt der Ablage in den Windows-Papierkorb, Datenbank leeren.
        Der Bibliotheksordner selbst bleibt (leer). Rückgabe: (in den Papierkorb, fehlgeschlagen)."""
        self.safety_backup()  # vorher Sicherung der Datenbank
        trashed = failed = 0
        for child in sorted(self.root.iterdir()):
            if child.name == ".ablage":
                continue
            res = QFile.moveToTrash(str(child))
            ok = bool(res[0] if isinstance(res, tuple) else res)
            if ok:
                trashed += 1
            else:
                failed += 1
        with self.db.lock:
            for table in ("tags", "documents", "docs_fts", "learned", "inbox", "amazon_orders", "folder_meta"):
                self.db.conn.execute(f"DELETE FROM {table}")
            self.db.conn.commit()
            self.db.conn.execute("VACUUM")
        self._preset_folder.clear()
        self.inbox_changed.emit()
        self.docs_changed.emit()
        return trashed, failed

    # ------------------------------------------------------------ Backup
    def backup(self, dest: Path, progress=None) -> Path:
        """ZIP mit allen Dokumenten, Ordnern, Metadaten (Datenbank) und Einstellungen."""
        import tempfile
        import zipfile
        from .config import SETTINGS_FILE
        dest = Path(dest)
        files = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d != ".ablage"]
            for fn in filenames:
                files.append(Path(dirpath) / fn)
        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "index.db"
            self.db.backup_to(db_copy)
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.write(db_copy, "Bibliothek/.ablage/index.db")
                if SETTINGS_FILE.exists():
                    z.write(SETTINGS_FILE, "Einstellungen/settings.json")
                for i, f in enumerate(files):
                    z.write(f, "Bibliothek/" + f.relative_to(self.root).as_posix())
                    if progress and i % 20 == 0:
                        progress(i, len(files))
                # leere Ordner mitnehmen
                for dirpath, dirnames, filenames in os.walk(self.root):
                    dirnames[:] = [d for d in dirnames if d != ".ablage"]
                    if not dirnames and not filenames and Path(dirpath) != self.root:
                        z.writestr("Bibliothek/" + Path(dirpath).relative_to(self.root).as_posix() + "/", "")
                z.writestr("LIESMICH.txt",
                           "REO-Backup\n\nWiederherstellen: Den Ordner 'Bibliothek' an einen Ort deiner Wahl "
                           "entpacken und in REO unter Einstellungen > Bibliothek auswählen.\n"
                           "Die Datei Einstellungen/settings.json enthält deine Einstellungen.\n")
        return dest

    # ------------------------------------------------------------ Index abgleichen
    def rescan(self):
        self._start(self._rescan)

    def _rescan(self):
        known = self.db.all_relpaths()
        pending = {row["src"] for row in self.db.inbox_items()}  # liegen im Eingang, nicht doppelt aufnehmen
        seen = set()
        added = 0
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fn in filenames:
                f = Path(dirpath) / fn
                if not is_supported(f):
                    continue
                rel = f.relative_to(self.root).as_posix()
                seen.add(rel)
                if rel in known or str(f) in pending:
                    continue
                self.status.emit(f"Neue Datei in der Bibliothek: {rel}")
                text = extract_text(f)
                d = Doc(relpath=rel, title=f.stem, text=text, size=f.stat().st_size)
                d.company, _ = guess_company(text, self.db)
                d.doctype = guess_doctype(text)
                dt = guess_date(text)
                d.doc_date = dt.isoformat() if dt else ""
                d.invoice_no = guess_invoice_no(text)
                d.currency = guess_currency(text)
                if d.doctype in ("Rechnung", "Quittung", "Gutschrift", "Mahnung"):
                    d.amount, d.net, d.vat, d.vat_rate, _ = guess_amounts(text)
                self.db.save(d)
                added += 1
                if added % 5 == 0:
                    self.docs_changed.emit()
        removed = 0
        missing_before = {d.id for d in self.db.query(view="missing")}
        for rel, doc_id in known.items():
            gone = rel not in seen and not (self.root / rel).exists()
            if gone and doc_id not in missing_before:
                self.db.set_flag(doc_id, "missing", 1)  # nicht löschen: Metadaten bleiben
                removed += 1
            elif not gone and doc_id in missing_before:
                self.db.set_flag(doc_id, "missing", 0)
        self.docs_changed.emit()
        if added or removed:
            self.status.emit(f"Bibliothek abgeglichen: {added} neu aufgenommen, {removed} Datei(en) fehlen")

    def reread(self, doc: Doc):
        """Text neu erkennen (z.B. nach OCR-Problemen)."""
        def job():
            doc.text = extract_text(self.path_of(doc))
            self.db.save(doc)
            self.docs_changed.emit()
            self.status.emit(f"Text neu gelesen: {doc.title}")
        self._start(job)

    # ------------------------------------------------------------ Verschieben / Export
    def move_docs(self, ids: list[int], folder: str) -> int:
        n = 0
        for i in ids:
            d = self.db.get(i)
            if d is None:
                continue
            try:
                self.update_doc(d, folder=folder, rename=False)
                n += 1
            except OSError as e:
                self.status.emit(f"Konnte {d.title} nicht verschieben: {e}")
        return n

    def export_docs(self, ids: list[int], dest_dir: Path) -> int:
        """Kopien in einen Ordner außerhalb der Bibliothek; das Original bleibt."""
        n = 0
        for i in ids:
            d = self.db.get(i)
            if d and self.path_of(d).exists():
                shutil.copy2(self.path_of(d), self._unique(Path(dest_dir) / Path(d.relpath).name))
                n += 1
        return n

    def forget_missing(self, doc_id: int):
        self.db.delete(doc_id)
        self.docs_changed.emit()

    # ------------------------------------------------------------ +Datum
    def prefix_date(self, ids: list[int]) -> int:
        """Datum des Dokuments vor den Dateinamen stellen; ein vorhandenes Datum vorn wird ersetzt."""
        import re
        n = 0
        for i in ids:
            d = self.db.get(i)
            if d is None or not d.doc_date or not self.path_of(d).exists():
                continue
            cur = self.path_of(d)
            stem = re.sub(r"^\d{4}-\d{2}(-\d{2})?[-_ ]+", "", cur.stem)
            dest = self._unique(cur.with_name(f"{d.doc_date}-{stem}{cur.suffix}"), ignore=cur)
            if dest != cur:
                shutil.move(str(cur), dest)
                d.relpath = dest.relative_to(self.root).as_posix()
                d.title = dest.stem
                self.db.save(d)
                n += 1
        self.docs_changed.emit()
        return n

    # ------------------------------------------------------------ Notizen
    @staticmethod
    def _note_name(text: str) -> str:
        from .suggest import clean_part
        first = next((ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()), "")
        return clean_part(first)[:60] or "Notiz"

    def create_note(self, folder: str, text: str) -> Doc:
        from datetime import date
        dest_dir = self.root / folder if folder else self.root
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = self._unique(dest_dir / f"{self._note_name(text)}.md")
        dest.write_text(text, encoding="utf-8")
        d = Doc(relpath=dest.relative_to(self.root).as_posix(), title=dest.stem, doctype="Notiz",
                doc_date=date.today().isoformat(), text=text, size=dest.stat().st_size)
        self.db.save(d)
        self.docs_changed.emit()
        return d

    def update_note(self, d: Doc, text: str) -> Doc:
        cur = self.path_of(d)
        cur.write_text(text, encoding="utf-8")
        want = f"{self._note_name(text)}.md"
        if want != cur.name:  # erste Zeile benennt die Datei
            dest = self._unique(cur.with_name(want), ignore=cur)
            shutil.move(str(cur), dest)
            d.relpath = dest.relative_to(self.root).as_posix()
        d.title = Path(d.relpath).stem
        d.text = text
        d.size = self.path_of(d).stat().st_size
        self.db.save(d)
        self.docs_changed.emit()
        return d

    # ------------------------------------------------------------ Vorlagen
    BUILTIN_TEMPLATES = {
        "Finanzen": ["Bank", "Kreditkarten", "Rechnungen", "Verträge", "Versicherungen", "Steuer/2025", "Steuer/2026"],
        "Firma": ["Ausgangsrechnungen", "Eingangsrechnungen", "Bank", "Verträge", "Steuer & Buchhaltung", "Personal"],
        "Persönlich": ["Ausweise & Urkunden", "Gesundheit", "Wohnen", "Auto", "Ausbildung & Zeugnisse", "Reisen",
                       "Abos & Mitgliedschaften"],
        "Projekt": ["Planung", "Ergebnisse", "Kommunikation", "Ressourcen"],
    }

    def templates(self) -> dict[str, list[str]]:
        out = dict(self.BUILTIN_TEMPLATES)
        out.update(self.settings.templates or {})
        return out

    def apply_template(self, name: str, parent: str | None) -> str:
        """parent=None: neuer Ordner mit dem Namen der Vorlage ganz oben. Sonst in parent einfügen."""
        structure = self.templates().get(name, [])
        base = parent if parent is not None else self._unique_folder(name)
        for sub in structure:
            (self.root / base / sub).mkdir(parents=True, exist_ok=True)
        (self.root / base).mkdir(parents=True, exist_ok=True)
        self.docs_changed.emit()
        return base

    def _unique_folder(self, name: str) -> str:
        cand, i = name, 2
        while (self.root / cand).exists():
            cand, i = f"{name} {i}", i + 1
        return cand

    def save_template(self, folder: str, name: str) -> int:
        base = self.root / folder
        subs = sorted(p.relative_to(base).as_posix() for p in base.rglob("*")
                      if p.is_dir() and not any(x.startswith(".") for x in p.relative_to(base).parts))
        self.settings.templates = dict(self.settings.templates or {}, **{name: subs})
        self.settings.save()
        return len(subs)

    # ------------------------------------------------------------ Wiedervorlage
    @staticmethod
    def next_reminder(at: str, repeat: str) -> str:
        from datetime import datetime, timedelta
        import calendar
        dt = datetime.strptime(at, "%Y-%m-%dT%H:%M")

        def add_months(d, m):
            y, mo = divmod(d.month - 1 + m, 12)
            y, mo = d.year + y, mo + 1
            return d.replace(year=y, month=mo, day=min(d.day, calendar.monthrange(y, mo)[1]))
        now = datetime.now()
        start, k, cur = dt, 0, dt
        months = {"monthly": 1, "quarterly": 3, "yearly": 12}.get(repeat)
        while k == 0 or cur <= now:  # mindestens einen Schritt weiter (auch wenn früher erledigt)
            k += 1
            if months:  # immer vom Ursprungstag aus rechnen: der 31. bleibt der 31. (kürzere Monate: Monatsletzter)
                cur = add_months(start, months * k)
            else:
                cur = start + timedelta(days=k if repeat == "daily" else 7 * k)
        return cur.strftime("%Y-%m-%dT%H:%M")

    def set_reminder(self, doc_id: int, at: str, repeat: str, note: str):
        self.db.set_flag(doc_id, "remind_at", at)
        self.db.set_flag(doc_id, "remind_repeat", repeat)
        self.db.set_flag(doc_id, "remind_note", note)
        self.docs_changed.emit()

    def reminder_done(self, doc_id: int):
        d = self.db.get(doc_id)
        if d is None or not d.remind_at:
            return
        if d.remind_repeat:
            self.db.set_flag(doc_id, "remind_at", self.next_reminder(d.remind_at, d.remind_repeat))
        else:
            self.set_reminder(doc_id, "", "", "")
        self.docs_changed.emit()

    # ------------------------------------------------------------ Sicherheitsnetz
    def safety_backup(self):
        """Kopie der Datenbank (Ordner, Farben, Tags, Notizen, Beträge – nicht die Dateien) nach
        %APPDATA%\\REO\\sicherung. Behalten: heute und gestern alle, davor eine pro Tag für eine Woche."""
        from datetime import date, datetime, timedelta
        from .config import APPDATA
        d = APPDATA / "sicherung"
        d.mkdir(parents=True, exist_ok=True)
        try:
            self.db.backup_to(d / f"index-{datetime.now():%Y-%m-%d-%H%M}.db")
        except Exception as e:  # noqa: BLE001
            print("[sicherung]", e)
            return
        files = sorted(d.glob("index-*.db"), reverse=True)
        keep_days: dict[str, Path] = {}
        today = date.today()
        for f in files:
            day = f.stem[6:16]
            try:
                age = (today - date.fromisoformat(day)).days
            except ValueError:
                continue
            if age <= 1:
                continue
            if age > 7 or day in keep_days:
                f.unlink(missing_ok=True)
            else:
                keep_days[day] = f

    def close(self):
        self.pool.waitForDone(3000)
        self.db.close()
