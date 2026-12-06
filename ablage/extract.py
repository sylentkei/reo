"""Text aus Dokumenten holen – komplett offline.

* PDF mit Textebene: Text direkt aus dem PDF (QtPdf / pdfium)
* Gescannte PDFs und Bilder: Windows-eigene Texterkennung (Windows.Media.Ocr)
* Word (.docx), Text, Markdown, CSV: direkt gelesen
"""
from __future__ import annotations

import asyncio
import re
import threading
import zipfile
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
TEXT_EXT = {".txt", ".md", ".csv"}
OFFICE_EXT = {".docx"}
SUPPORTED_EXT = PDF_EXT | IMAGE_EXT | TEXT_EXT | OFFICE_EXT | {".doc", ".xlsx", ".xls", ".odt", ".eml", ".msg", ".xml"}
IGNORED_EXT = {".crdownload", ".part", ".tmp", ".download", ".partial"}

MAX_OCR_PAGES = 12
PDF_LOCK = threading.Lock()  # pdfium ist nicht threadsicher


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXT and not path.name.startswith(("~$", "."))


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    try:
        if ext in PDF_EXT:
            return _pdf_text(path)
        if ext in IMAGE_EXT:
            return _image_text(path)
        if ext in TEXT_EXT:
            return path.read_text(encoding="utf-8", errors="replace")
        if ext in OFFICE_EXT:
            return _docx_text(path)
        if ext == ".xml":       # XRechnung: lesbarer Text statt XML-Tags
            from .einvoice import from_path, to_text
            d = from_path(path)
            return to_text(d) if d else ""
    except Exception as e:  # ein kaputtes Dokument darf die App nicht stoppen
        print(f"[extract] {path}: {e}")
    return ""


# ------------------------------------------------------------------ Bilder
def _image_text(path: Path) -> str:
    """Handyfotos: Drehung, Schräglage, Zuschnitt und Vergrößerung (photo.py);
    klappt das nicht, die einfache Texterkennung wie bisher."""
    try:
        from .photo import read_photo, remember_rotation
        res = read_photo(path)
        remember_rotation(path, res.rotation)
        if res.text.strip():
            return res.text
    except Exception as e:
        print(f"[extract] Foto {path}: {e}")
    img = load_image(path)
    return ocr_image(img) if not img.isNull() else ""


def load_image(path: Path) -> QImage:
    """Bild so laden, wie man es lesen kann: EXIF-Drehung vom Handy plus die
    bei der Texterkennung gefundene Drehung (z. B. Kassenbon kopfüber fotografiert)."""
    from PySide6.QtGui import QImageReader, QTransform
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    img = r.read()
    if img.isNull():
        return img
    try:
        from .photo import rotation_for
        deg = rotation_for(path)
    except Exception:
        deg = 0
    if deg:
        img = img.transformed(QTransform().rotate(-deg))   # PIL dreht gegen den Uhrzeigersinn
    return img


# ------------------------------------------------------------------ PDF
def _pdf_text(path: Path) -> str:
    from PySide6.QtPdf import QPdfDocument
    parts: list[str] = []
    with PDF_LOCK:
        doc = QPdfDocument()
        if doc.load(str(path)) != QPdfDocument.Error.None_:
            return ""
        pages = doc.pageCount()
        need_ocr: list[int] = []
        for i in range(pages):
            t = doc.getAllText(i).text().strip()
            if len(t) < 25:
                need_ocr.append(i)
            parts.append(t)
        images: dict[int, QImage] = {}
        for i in need_ocr[:MAX_OCR_PAGES]:
            images[i] = _render_page(doc, i, dpi=250)
        head = None
        if pages and 0 not in need_ocr:        # Briefkopf mit Textebene: Logo ist meist nur ein Bild
            head = _render_page(doc, 0, dpi=200)
        doc.close()
    for i, img in images.items():
        parts[i] = ocr_image(img)
    if head is not None and parts:
        try:
            logo = logo_text(head, parts[0])
            if logo:
                parts[0] = logo + "\n" + parts[0]
        except Exception as e:
            print(f"[extract] Logo {path}: {e}")
    return "\n\n".join(p for p in parts if p)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]", "", s.lower())


def logo_text(page: QImage, layer_text: str) -> str:
    """Schriftzug aus dem Logo-Bild im Briefkopf (steht nicht in der Textebene des PDFs).
    Liest das obere Viertel der ersten Seite und nimmt die größte Schrift, die im Text fehlt."""
    from PIL import Image
    from .photo import ocr_pil
    h = max(1, int(page.height() * 0.26))
    top = page.copy(0, 0, page.width(), h).convertToFormat(QImage.Format.Format_RGB888)
    im = Image.frombuffer("RGB", (top.width(), top.height()), bytes(top.constBits()), "raw", "RGB",
                          top.bytesPerLine(), 1)
    run = ocr_pil(im)
    from .suggest import _fuzzy_in
    # Verwechslungen der Texterkennung ausgleichen (I/l/1/i, O/0), sonst landet ein großer Titel doppelt im Text
    conf = str.maketrans("i1|0", "llio")
    known = _norm(layer_text).translate(conf)
    words = [w for w in run.words
             if len(_norm(w[0])) >= 2 and not _fuzzy_in(_norm(w[0]).translate(conf), known)]
    if not words:
        return ""
    # Zeilen bilden, dann die Zeile mit der größten Schrift
    words.sort(key=lambda w: w[2] + w[4] / 2)
    rows: list[list] = []
    for w in words:
        last = rows[-1][-1] if rows else None
        if last and abs((last[2] + last[4] / 2) - (w[2] + w[4] / 2)) < 0.6 * max(w[4], last[4]):
            rows[-1].append(w)
        else:
            rows.append([w])
    best = max(rows, key=lambda r: sorted(x[4] for x in r)[len(r) // 2])
    best.sort(key=lambda w: w[1])
    text = " ".join(w[0] for w in best).strip(" .,:;|-")
    letters = sum(c.isalpha() for c in text)
    if letters < 3 or letters < len(text.replace(" ", "")) * 0.6 or len(text) > 40:
        return ""
    return text


def _render_page(doc, page: int, dpi: int = 150, max_side: int = 0) -> QImage:
    pts = doc.pagePointSize(page)
    w, h = pts.width() * dpi / 72, pts.height() * dpi / 72
    if max_side and max(w, h) > max_side:
        f = max_side / max(w, h)
        w, h = w * f, h * f
    img = doc.render(page, QSize(max(1, int(w)), max(1, int(h))))
    # Transparenter Hintergrund -> weiß (OCR und Vorschau mögen das lieber)
    out = QImage(img.size(), QImage.Format.Format_RGB32)
    out.fill(0xFFFFFFFF)
    from PySide6.QtGui import QPainter
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.end()
    return out


def render_preview(path: Path, max_side: int = 1400, page: int = 0) -> tuple[QImage | None, int]:
    """Erste Seite (bzw. das Bild) als QImage für die Vorschau + Seitenzahl."""
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        img = load_image(path)
        if img.isNull():
            return None, 0
        if max(img.width(), img.height()) > max_side:
            from PySide6.QtCore import Qt
            img = img.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        return img, 1
    if ext in PDF_EXT:
        from PySide6.QtPdf import QPdfDocument
        with PDF_LOCK:
            doc = QPdfDocument()
            if doc.load(str(path)) != QPdfDocument.Error.None_ or doc.pageCount() == 0:
                return None, 0
            n = doc.pageCount()
            img = _render_page(doc, min(page, n - 1), dpi=150, max_side=max_side)
            doc.close()
        return img, n
    return None, 0


# ------------------------------------------------------------------ OCR
_engine_local = threading.local()


def _engine():
    eng = getattr(_engine_local, "engine", None)
    if eng is None:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        eng = None
        for tag in ("de-DE", "de"):
            try:
                lang = Language(tag)
                if OcrEngine.is_language_supported(lang):
                    eng = OcrEngine.try_create_from_language(lang)
                    break
            except Exception:
                pass
        if eng is None:
            eng = OcrEngine.try_create_from_user_profile_languages()
        _engine_local.engine = eng
    return eng


def ocr_available() -> bool:
    try:
        return _engine() is not None
    except Exception:
        return False


def ocr_image(img: QImage) -> str:
    from PySide6.QtCore import Qt
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    eng = _engine()
    if eng is None:
        return ""
    limit = int(OcrEngine.max_image_dimension) or 10000
    if max(img.width(), img.height()) > limit:
        img = img.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = img.width(), img.height()
    raw = bytes(img.constBits())
    stride = img.bytesPerLine()
    if stride != w * 4:  # Zeilen ohne Padding
        raw = b"".join(raw[y * stride:y * stride + w * 4] for y in range(h))
    dw = DataWriter()
    dw.write_bytes(raw)
    bmp = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.RGBA8, w, h)

    async def run():
        return await eng.recognize_async(bmp)

    result = asyncio.run(run())
    return "\n".join(line.text for line in result.lines)


# ------------------------------------------------------------------ Office
def _docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)
