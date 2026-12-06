"""End-to-End ohne Fenster:  python tests/e2e.py <arbeitsordner>
Testdokumente -> Eingang -> OCR/Vorschläge -> Ablegen -> Suche -> Steuerpaket -> Screenshots."""
import os
import sys
import time
import zipfile
from pathlib import Path

work = Path(sys.argv[1]).resolve()
os.environ["ABLAGE_HOME"] = str(work / "appdata")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
app.setStyle("Fusion")

from ablage.config import Settings  # noqa: E402
from ablage.library import Library  # noqa: E402
from ablage import tax  # noqa: E402
import make_samples  # noqa: E402

inbox_dir = work / "eingang"
make_samples.main(inbox_dir)
s = Settings(library=str(work / "bibliothek"), tax_mode="both", auto_file_amazon=False)
lib = Library(s)


def wait():
    t0 = time.time()
    while lib._running and time.time() - t0 < 120:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()


lib.add_paths([str(inbox_dir)])
wait()
items = lib.inbox()
for it in items:
    d = it["doc"]
    print(f"{Path(it['src']).name:18} -> {d.company!r} | {d.doctype} | {d.doc_date} | brutto={d.amount} "
          f"netto={d.net} mwst={d.vat} | nr={d.invoice_no} order={d.order_no} | steuer={d.tax_category or '-'} "
          f"| ordner={it['info'].get('folder')!r} | text={len(d.text)} Zeichen")
assert len(items) == 3, items

if "--gui" in sys.argv:
    from ablage.ui.main_window import MainWindow
    win = MainWindow(lib)
    win.resize(1360, 860)
    win.show()
    wait()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.05)
    win.grab().save(str(work / "shot_inbox.png"))

for it in lib.inbox():
    d = it["doc"]
    if d.company == "Amazon":
        d.tax_category = "B-Buero"
    lib.file_item(it["src"], d, it["info"].get("folder", ""), it["origin"])
wait()

docs = lib.db.query()
for d in docs:
    print("abgelegt:", d.relpath, "| steuer:", d.tax_relevant, d.tax_year, d.tax_category)
assert len(docs) == 3
print("Suche 'ibuprofen':", [d.relpath for d in lib.db.query("ibuprofen")])
print("Suche 'mx master':", [d.relpath for d in lib.db.query("mx master")])
assert lib.db.query("ibuprofen") and lib.db.query("mx master")

year_docs = lib.db.query(tax_only=True, tax_year=2026)
for k, cs in tax.summarize(year_docs).items():
    print(f"  {tax.label(k):60} {cs.count} Belege  brutto {cs.gross:8.2f}  netto {cs.net:8.2f}  mwst {cs.vat:6.2f}")
pkg = tax.build_package(lib.db, year_docs, 2026, work / "Steuer-2026.zip", "both")
with zipfile.ZipFile(pkg) as z:
    print("Paket:", *z.namelist(), sep="\n  ")
    print(z.read("Übersicht.csv").decode("utf-8-sig"))

if "--gui" in sys.argv:
    win._on_docs_changed()
    win._select_nav(("all", None))
    win.docs.setCurrentRow(0)
    for _ in range(10):
        app.processEvents()
        time.sleep(0.05)
    win.grab().save(str(work / "shot_docs.png"))
    win._select_nav(("tax", None))
    win.taxview.year.setCurrentIndex(win.taxview.year.findData(2026))
    for _ in range(10):
        app.processEvents()
        time.sleep(0.05)
    win.grab().save(str(work / "shot_tax.png"))
    s.theme = "light"
    win.apply_theme()
    win._select_nav(("all", None))
    for _ in range(10):
        app.processEvents()
        time.sleep(0.05)
    win.grab().save(str(work / "shot_docs_light.png"))
    win.close()
lib.close() if "--gui" not in sys.argv else None
print("E2E OK")
