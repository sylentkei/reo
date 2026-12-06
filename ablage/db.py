"""SQLite-Index der Bibliothek (liegt in <Bibliothek>\\.ablage\\index.db).

Die Dokumente selbst bleiben normale Dateien in normalen Ordnern; die
Datenbank merkt sich nur Metadaten, OCR-Text, Tags, Notizen und Gelerntes.
Pfade werden relativ zur Bibliothek gespeichert, damit die Bibliothek
verschoben oder auf einen anderen Rechner kopiert werden kann.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    relpath TEXT UNIQUE NOT NULL,
    title TEXT DEFAULT '',
    doctype TEXT DEFAULT '',
    company TEXT DEFAULT '',
    doc_date TEXT DEFAULT '',
    amount REAL,
    net REAL,
    vat REAL,
    vat_rate REAL,
    invoice_no TEXT DEFAULT '',
    order_no TEXT DEFAULT '',
    direction TEXT DEFAULT 'in',
    text TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    added TEXT,
    size INTEGER DEFAULT 0,
    tax_relevant INTEGER DEFAULT 0,
    tax_year INTEGER,
    tax_category TEXT DEFAULT '',
    tax_work_cost REAL,
    currency TEXT DEFAULT 'EUR',
    amount_eur REAL,
    fx_rate REAL,
    fx_source TEXT DEFAULT '',
    pinned INTEGER DEFAULT 0,
    missing INTEGER DEFAULT 0,
    remind_at TEXT DEFAULT '',
    remind_repeat TEXT DEFAULT '',
    remind_note TEXT DEFAULT '',
    due_date TEXT DEFAULT '',
    paid_date TEXT DEFAULT '',
    warranty_until TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tags (
    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (doc_id, tag)
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    title, company, doctype, body, notes, tags,
    tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS learned (
    key TEXT PRIMARY KEY,
    company TEXT,
    doctype TEXT DEFAULT '',
    folder TEXT DEFAULT '',
    tax_category TEXT DEFAULT '',
    tax_relevant INTEGER DEFAULT 0,
    tags TEXT DEFAULT '',
    count INTEGER DEFAULT 0,
    last_used TEXT
);
CREATE TABLE IF NOT EXISTS inbox (
    src TEXT PRIMARY KEY,
    added TEXT,
    origin TEXT DEFAULT 'drop',
    meta TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS folder_meta (
    path TEXT PRIMARY KEY,
    color TEXT DEFAULT '',
    pinned INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS amazon_orders (
    order_no TEXT PRIMARY KEY,
    order_date TEXT,
    amount REAL,
    items TEXT DEFAULT '',
    account TEXT DEFAULT ''
);
"""


@dataclass
class Doc:
    id: int | None = None
    relpath: str = ""
    title: str = ""
    doctype: str = ""
    company: str = ""
    doc_date: str = ""          # YYYY-MM-DD
    amount: float | None = None  # brutto
    net: float | None = None
    vat: float | None = None
    vat_rate: float | None = None
    invoice_no: str = ""
    order_no: str = ""
    direction: str = "in"       # in = Ausgabe, out = Einnahme (Ausgangsrechnung)
    text: str = ""
    notes: str = ""
    added: str = ""
    size: int = 0
    tax_relevant: int = 0
    tax_year: int | None = None
    tax_category: str = ""
    tax_work_cost: float | None = None
    currency: str = "EUR"
    amount_eur: float | None = None   # Brutto in Euro bei Fremdwährung
    fx_rate: float | None = None      # 1 EUR = x Fremdwährung
    fx_source: str = ""               # z.B. "EZB 19.11.2026" oder "manuell"
    pinned: int = 0
    missing: int = 0                  # Datei fehlt auf der Platte
    remind_at: str = ""               # Wiedervorlage "YYYY-MM-DDTHH:MM"
    remind_repeat: str = ""           # "" | daily | weekly | monthly | quarterly | yearly
    remind_note: str = ""
    due_date: str = ""                # Kundenrechnung: fällig am (YYYY-MM-DD)
    paid_date: str = ""               # Kundenrechnung: bezahlt am (leer = offen)
    warranty_until: str = ""          # Garantie bis (YYYY-MM-DD), Zusatzfunktion
    tags: list[str] = field(default_factory=list)

    def eur(self) -> tuple[float | None, float | None, float | None]:
        """(brutto, netto, mwst) in Euro; bei Fremdwährung anteilig umgerechnet, sonst None."""
        if (self.currency or "EUR") == "EUR":
            return self.amount, self.net, self.vat
        if self.amount_eur is None or not self.amount:
            return None, None, None
        f = self.amount_eur / self.amount
        return (self.amount_eur,
                round(self.net * f, 2) if self.net is not None else None,
                round(self.vat * f, 2) if self.vat is not None else None)

    def to_json(self) -> str:
        d = {f.name: getattr(self, f.name) for f in fields(self)}
        return json.dumps(d, ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "Doc":
        try:
            data = json.loads(s)
        except ValueError:
            return cls()
        d = cls()
        for k, v in data.items():
            if hasattr(d, k):
                setattr(d, k, v)
        return d


DOC_COLUMNS = [f.name for f in fields(Doc) if f.name not in ("id", "tags")]


class Database:
    def __init__(self, library: Path):
        self.library = Path(library)
        meta = self.library / ".ablage"
        meta.mkdir(parents=True, exist_ok=True)
        _hide(meta)
        self.path = meta / "index.db"
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        # Migrationen für ältere Datenbanken
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(documents)")}
        for col, decl in (("currency", "TEXT DEFAULT 'EUR'"), ("amount_eur", "REAL"), ("fx_rate", "REAL"),
                          ("fx_source", "TEXT DEFAULT ''"), ("pinned", "INTEGER DEFAULT 0"),
                          ("missing", "INTEGER DEFAULT 0"), ("remind_at", "TEXT DEFAULT ''"),
                          ("remind_repeat", "TEXT DEFAULT ''"), ("remind_note", "TEXT DEFAULT ''"),
                          ("due_date", "TEXT DEFAULT ''"), ("paid_date", "TEXT DEFAULT ''"),
                          ("warranty_until", "TEXT DEFAULT ''")):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE documents ADD COLUMN {col} {decl}")
        if "pinned" not in {r[1] for r in self.conn.execute("PRAGMA table_info(folder_meta)")}:
            self.conn.execute("ALTER TABLE folder_meta ADD COLUMN pinned INTEGER DEFAULT 0")
        self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.conn.close()

    # ------------------------------------------------------------ documents
    def _row_to_doc(self, row: sqlite3.Row) -> Doc:
        d = Doc(**{k: row[k] for k in row.keys() if k in DOC_COLUMNS or k == "id"})
        d.tags = self.tags_for(d.id)
        return d

    def get(self, doc_id: int) -> Doc | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
            return self._row_to_doc(row) if row else None

    def by_relpath(self, relpath: str) -> Doc | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM documents WHERE relpath=?", (relpath,)).fetchone()
            return self._row_to_doc(row) if row else None

    def save(self, d: Doc) -> int:
        vals = [getattr(d, c) for c in DOC_COLUMNS]
        with self.lock:
            if d.id is None:
                if not d.added:
                    d.added = datetime.now().isoformat(timespec="seconds")
                    vals = [getattr(d, c) for c in DOC_COLUMNS]
                cur = self.conn.execute(
                    f"INSERT INTO documents ({','.join(DOC_COLUMNS)}) VALUES ({','.join('?' * len(DOC_COLUMNS))})",
                    vals)
                d.id = cur.lastrowid
            else:
                self.conn.execute(
                    f"UPDATE documents SET {','.join(c + '=?' for c in DOC_COLUMNS)} WHERE id=?",
                    vals + [d.id])
            self.conn.execute("DELETE FROM tags WHERE doc_id=?", (d.id,))
            clean = sorted({t.strip() for t in d.tags if t.strip()}, key=str.lower)
            self.conn.executemany("INSERT INTO tags (doc_id, tag) VALUES (?,?)", [(d.id, t) for t in clean])
            self.conn.execute("DELETE FROM docs_fts WHERE rowid=?", (d.id,))
            self.conn.execute(
                "INSERT INTO docs_fts (rowid, title, company, doctype, body, notes, tags) VALUES (?,?,?,?,?,?,?)",
                (d.id, d.title, d.company, d.doctype, d.text, d.notes, " ".join(clean)))
            self.conn.commit()
        return d.id

    def delete(self, doc_id: int) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM docs_fts WHERE rowid=?", (doc_id,))
            self.conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
            self.conn.commit()

    def all_relpaths(self) -> dict[str, int]:
        with self.lock:
            return {r["relpath"]: r["id"] for r in self.conn.execute("SELECT id, relpath FROM documents")}

    def tags_for(self, doc_id: int | None) -> list[str]:
        if doc_id is None:
            return []
        with self.lock:
            return [r[0] for r in self.conn.execute(
                "SELECT tag FROM tags WHERE doc_id=? ORDER BY tag COLLATE NOCASE", (doc_id,))]

    def all_tags(self) -> list[tuple[str, int]]:
        with self.lock:
            return [(r[0], r[1]) for r in self.conn.execute(
                "SELECT tag, COUNT(*) FROM tags GROUP BY tag ORDER BY tag COLLATE NOCASE")]

    def distinct(self, column: str) -> list[str]:
        assert column in ("company", "doctype")
        with self.lock:
            return [r[0] for r in self.conn.execute(
                f"SELECT {column}, COUNT(*) c FROM documents WHERE {column}<>'' GROUP BY {column} "
                f"ORDER BY c DESC, {column} COLLATE NOCASE")]

    def query(self, search: str = "", folder: str | None = None, tag: str | None = None,
              tax_year: int | None = None, tax_category: str | None = None,
              tax_only: bool = False, view: str | None = None) -> list[Doc]:
        sql = "SELECT d.* FROM documents d"
        where, args = [], []
        if search.strip():
            sql += " JOIN docs_fts f ON f.rowid = d.id"
            where.append("docs_fts MATCH ?")
            args.append(fts_query(search))
        if folder is not None:
            if folder == "":
                where.append("d.relpath NOT LIKE '%/%'")
            else:
                where.append("(d.relpath LIKE ? ESCAPE '\\')")
                args.append(_like_escape(folder) + "/%")
        if tag:
            where.append("d.id IN (SELECT doc_id FROM tags WHERE tag=?)")
            args.append(tag)
        if tax_only:
            where.append("d.tax_relevant=1")
        if view == "recent":
            where.append("d.added >= datetime('now', '-30 days', 'localtime')")
        elif view == "missing":
            where.append("d.missing=1")
        elif view == "reminders":
            where.append("d.remind_at<>''")
        elif view == "pinned":
            where.append("d.pinned=1")
        elif view == "out":
            where.append("d.direction='out'")
        elif view == "out_open":
            where.append("d.direction='out' AND d.paid_date=''")
        elif view == "out_paid":
            where.append("d.direction='out' AND d.paid_date<>''")
        elif view == "notes":
            where.append("d.doctype='Notiz'")
        if tax_year is not None:
            where.append("d.tax_year=?")
            args.append(tax_year)
        if tax_category is not None:
            where.append("d.tax_category=?")
            args.append(tax_category)
        if where:
            sql += " WHERE " + " AND ".join(where)
        if search.strip():
            sql += " ORDER BY bm25(docs_fts)"
        elif view == "recent":
            sql += " ORDER BY d.added DESC, d.id DESC"
        elif view == "reminders":
            sql += " ORDER BY d.remind_at ASC"
        else:
            sql += " ORDER BY d.doc_date DESC, d.id DESC"
        with self.lock:
            try:
                rows = self.conn.execute(sql, args).fetchall()
            except sqlite3.OperationalError:
                return []
            return [self._row_to_doc(r) for r in rows]

    def snippet(self, doc_id: int, search: str) -> str:
        if not search.strip():
            return ""
        with self.lock:
            try:
                row = self.conn.execute(
                    "SELECT snippet(docs_fts, 3, '[', ']', '…', 12) FROM docs_fts WHERE docs_fts MATCH ? AND rowid=?",
                    (fts_query(search), doc_id)).fetchone()
            except sqlite3.OperationalError:
                return ""
        return row[0] if row and row[0] else ""

    def tax_years(self) -> list[int]:
        with self.lock:
            return [r[0] for r in self.conn.execute(
                "SELECT DISTINCT tax_year FROM documents WHERE tax_year IS NOT NULL ORDER BY tax_year DESC")]

    # ------------------------------------------------------------ learning
    def learn(self, d: Doc, folder: str) -> None:
        if not d.company:
            return
        key = d.company.lower()
        with self.lock:
            self.conn.execute(
                """INSERT INTO learned (key, company, doctype, folder, tax_category, tax_relevant, tags, count, last_used)
                   VALUES (?,?,?,?,?,?,?,1,?)
                   ON CONFLICT(key) DO UPDATE SET company=excluded.company, doctype=excluded.doctype,
                     folder=excluded.folder, tax_category=excluded.tax_category,
                     tax_relevant=excluded.tax_relevant, tags=excluded.tags,
                     count=learned.count+1, last_used=excluded.last_used""",
                (key, d.company, d.doctype, folder, d.tax_category, d.tax_relevant,
                 ",".join(d.tags), datetime.now().isoformat(timespec="seconds")))
            self.conn.commit()

    def learned(self) -> list[sqlite3.Row]:
        if getattr(self, "closed", False):  # beim Beenden können Felder noch Signale senden
            return []
        with self.lock:
            return self.conn.execute("SELECT * FROM learned ORDER BY count DESC").fetchall()

    # ------------------------------------------------------------ inbox
    def inbox_add(self, src: str, origin: str) -> bool:
        with self.lock:
            cur = self.conn.execute("INSERT OR IGNORE INTO inbox (src, added, origin) VALUES (?,?,?)",
                                    (src, datetime.now().isoformat(timespec="seconds"), origin))
            self.conn.commit()
            return cur.rowcount > 0

    def inbox_set_meta(self, src: str, meta: str) -> None:
        with self.lock:
            self.conn.execute("UPDATE inbox SET meta=? WHERE src=?", (meta, src))
            self.conn.commit()

    def inbox_remove(self, src: str) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM inbox WHERE src=?", (src,))
            self.conn.commit()

    def inbox_items(self) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute("SELECT * FROM inbox ORDER BY added").fetchall()

    def set_flag(self, doc_id: int, column: str, value) -> None:
        assert column in ("pinned", "missing", "remind_at", "remind_repeat", "remind_note")
        with self.lock:
            self.conn.execute(f"UPDATE documents SET {column}=? WHERE id=?", (value, doc_id))
            self.conn.commit()

    def folder_directions(self) -> dict[str, tuple[int, int]]:
        """Je oberstem Ordner: (eingehende, ausgehende) Dokumente."""
        out: dict[str, list[int]] = {}
        with self.lock:
            rows = self.conn.execute("SELECT relpath, direction FROM documents").fetchall()
        for rel, d in rows:
            if "/" not in rel:
                continue
            c = out.setdefault(rel.split("/", 1)[0], [0, 0])
            c[1 if d == "out" else 0] += 1
        return {k: (v[0], v[1]) for k, v in out.items()}

    def counts(self) -> dict[str, int]:
        with self.lock:
            q = lambda s: self.conn.execute(s).fetchone()[0]  # noqa: E731
            now = datetime.now().strftime("%Y-%m-%dT%H:%M")
            return {
                "recent": q("SELECT COUNT(*) FROM documents WHERE added >= datetime('now','-30 days','localtime')"),
                "missing": q("SELECT COUNT(*) FROM documents WHERE missing=1"),
                "notes": q("SELECT COUNT(*) FROM documents WHERE doctype='Notiz'"),
                "out_open": q("SELECT COUNT(*) FROM documents WHERE direction='out' AND paid_date=''"),
                "out_overdue": self.conn.execute(
                    "SELECT COUNT(*) FROM documents WHERE direction='out' AND paid_date='' AND due_date<>'' "
                    "AND due_date<?", (now[:10],)).fetchone()[0],
                "reminders": q("SELECT COUNT(*) FROM documents WHERE remind_at<>''"),
                "due": self.conn.execute("SELECT COUNT(*) FROM documents WHERE remind_at<>'' AND remind_at<=?",
                                         (now,)).fetchone()[0],
            }

    def due_reminders(self) -> list[Doc]:
        now = datetime.now().strftime("%Y-%m-%dT%H:%M")
        with self.lock:
            rows = self.conn.execute("SELECT * FROM documents WHERE remind_at<>'' AND remind_at<=? "
                                     "ORDER BY remind_at", (now,)).fetchall()
            return [self._row_to_doc(r) for r in rows]

    # ------------------------------------------------------------ Ordner
    def pinned_folders(self) -> list[str]:
        with self.lock:
            return [r[0] for r in self.conn.execute("SELECT path FROM folder_meta WHERE pinned=1 ORDER BY rowid")]

    def set_folder_pinned(self, path: str, on: bool) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO folder_meta (path, pinned) VALUES (?,?) "
                              "ON CONFLICT(path) DO UPDATE SET pinned=excluded.pinned", (path, 1 if on else 0))
            self.conn.commit()

    def folder_colors(self) -> dict[str, str]:
        with self.lock:
            return {r[0]: r[1] for r in self.conn.execute("SELECT path, color FROM folder_meta WHERE color<>''")}

    def set_folder_color(self, path: str, color: str) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO folder_meta (path, color) VALUES (?,?) "
                              "ON CONFLICT(path) DO UPDATE SET color=excluded.color", (path, color))
            self.conn.commit()

    def rename_folder_prefix(self, old: str, new: str) -> None:
        """Pfade in Index, Gelerntem und Ordnerfarben nach Umbenennen/Verschieben eines Ordners anpassen."""
        def swap(p: str) -> str:
            return new + p[len(old):] if p == old or p.startswith(old + "/") else p
        with self.lock:
            for doc_id, rel in self.conn.execute("SELECT id, relpath FROM documents").fetchall():
                if rel.startswith(old + "/"):
                    self.conn.execute("UPDATE documents SET relpath=? WHERE id=?", (swap(rel), doc_id))
            for key, folder in self.conn.execute("SELECT key, folder FROM learned").fetchall():
                if folder and (folder == old or folder.startswith(old + "/")):
                    self.conn.execute("UPDATE learned SET folder=? WHERE key=?", (swap(folder), key))
            for path, color, pinned in self.conn.execute("SELECT path, color, pinned FROM folder_meta").fetchall():
                if path == old or path.startswith(old + "/"):
                    self.conn.execute("DELETE FROM folder_meta WHERE path=?", (path,))
                    self.conn.execute("INSERT OR REPLACE INTO folder_meta (path, color, pinned) VALUES (?,?,?)",
                                      (swap(path), color, pinned))
            self.conn.commit()

    def backup_to(self, dest: Path) -> None:
        """Konsistente Kopie der Datenbank (auch während die App läuft)."""
        with self.lock:
            out = sqlite3.connect(dest)
            self.conn.backup(out)
            out.close()

    # ------------------------------------------------------------ amazon
    def amazon_upsert(self, orders: list[dict]) -> None:
        with self.lock:
            self.conn.executemany(
                """INSERT INTO amazon_orders (order_no, order_date, amount, items, account) VALUES
                   (:order_no, :order_date, :amount, :items, :account)
                   ON CONFLICT(order_no) DO UPDATE SET order_date=excluded.order_date,
                     amount=excluded.amount, items=excluded.items, account=excluded.account""", orders)
            self.conn.commit()

    def amazon_orders(self, year: int | None = None) -> list[dict]:
        sql = """SELECT o.*, (SELECT GROUP_CONCAT(d.id) FROM documents d WHERE d.order_no = o.order_no) AS doc_ids
                 FROM amazon_orders o"""
        args: list = []
        if year:
            sql += " WHERE substr(o.order_date,1,4)=?"
            args.append(str(year))
        sql += " ORDER BY o.order_date DESC"
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args)]


def fts_query(text: str) -> str:
    """Nutzereingabe -> sichere FTS5-Abfrage (jedes Wort als Präfix, UND-verknüpft)."""
    words = [w for w in "".join(c if c.isalnum() else " " for c in text).split() if w]
    return " ".join(f'"{w}"*' for w in words) or '""'


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _hide(p: Path) -> None:
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x02)
    except Exception:
        pass
