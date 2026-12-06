"""Erzeugt Testdokumente:  python tests/make_samples.py <zielordner>

* telekom.pdf        – PDF mit Textebene
* scan_amazon.pdf    – reines Bild-PDF (wie ein Scan) -> muss per OCR gelesen werden
* bon_apotheke.png   – Foto/Scan eines Kassenbons
"""
import sys
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter


def text_pdf(path: Path, lines: list[str]):
    w = QPdfWriter(str(path))
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                QMarginsF(20, 20, 20, 20), QPageLayout.Unit.Millimeter))
    w.setResolution(150)
    p = QPainter(w)
    p.setFont(QFont("Arial", 11))
    y = 40
    for line in lines:
        p.drawText(0, y, line)
        y += 32
    p.end()


def image_with(lines: list[str], w=1240, h=1754, size=22) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor("#FBFBF8"))
    p = QPainter(img)
    p.setPen(QColor("#111111"))
    p.setFont(QFont("Arial", size))
    y = 120
    for line in lines:
        p.drawText(100, y, line)
        y += int(size * 2.2)
    p.end()
    return img


def image_pdf(path: Path, img: QImage):
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setPageMargins(QMarginsF(0, 0, 0, 0))
    w.setResolution(150)
    p = QPainter(w)
    p.drawImage(QRectF(0, 0, w.width(), w.height()), img)
    p.end()


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    text_pdf(out / "telekom.pdf", [
        "Telekom Deutschland GmbH", "Landgrabenweg 151, 53227 Bonn", "",
        "Ihre Rechnung", "Rechnungsdatum 12.03.2026", "Rechnungsnummer 4521 8890 1123",
        "Kundennummer 123456789", "", "Mobilfunk Tarif MagentaMobil M        41,97 €",
        "Summe netto 41,97 €", "Umsatzsteuer 19 % 7,98 €", "Rechnungsbetrag 49,95 €", "", "www.telekom.de"])
    image_pdf(out / "scan_amazon.pdf", image_with([
        "Rechnung", "Amazon EU S.a r.l., Niederlassung Deutschland", "Marcel-Breuer-Str. 12, 80807 Muenchen", "",
        "Bestellnummer 302-1234567-7654321", "Rechnungsdatum 05.02.2026", "Rechnungsnummer DE6ABCD123", "",
        "Logitech MX Master 3S Maus            84,03 EUR", "Verkauft von Amazon EU S.a r.l.", "",
        "Zwischensumme (ohne USt.) 84,03 EUR", "USt. 19% 15,97 EUR", "Gesamtpreis 100,00 EUR"]))
    image_with(["Loewen-Apotheke", "Hauptstrasse 5, 10115 Berlin", "Kassenbon", "Datum: 03.01.2026 14:22", "",
                "Ibuprofen 400 20 St.     5,99", "Nasenspray              3,50", "", "SUMME EUR 9,49",
                "enth. MwSt 19% 1,52"], 900, 1100, 24).save(str(out / "bon_apotheke.png"))
    print("ok", out)


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    main(Path(sys.argv[1]))
