"""Handy-Scan (Zusatzfunktion): QR-Code scannen, Beleg fotografieren – landet im Eingang.

Ein kleiner Webserver läuft nur, solange das Fenster offen ist, nur im eigenen Netz und nur unter einer
zufälligen Geheim-Adresse. Keine Cloud, kein Konto, keine App auf dem Handy nötig.
"""
from __future__ import annotations

import email
import html
import secrets
import socket
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout

from .. import qr
from ..config import APPDATA
from .responsive import wrap_label

MAX_UPLOAD = 40 * 1024 * 1024
ALLOWED = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}

PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>REO – Beleg senden</title>
<style>
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#17181C;color:#EFECE6;margin:0;
padding:28px 20px;text-align:center}
h1{font-size:28px;margin:8px 0 4px}p{color:#AEAAA2;margin:0 0 22px}
label{display:block;background:#FF7B3A;color:#17181C;font-weight:800;font-size:20px;border-radius:18px;
padding:22px;margin:14px 0;cursor:pointer}
label.alt{background:#262931;color:#EFECE6}
input{display:none}#log{margin-top:18px;text-align:left;font-size:15px;line-height:1.7}
.ok{color:#5BD68A}.err{color:#FF5C9E}
</style></head><body>
<h1>REO</h1><p>Beleg fotografieren oder Datei wählen – er landet sofort im Eingang auf deinem PC.</p>
<label>📷 Foto aufnehmen<input id="cam" type="file" accept="image/*" capture="environment"></label>
<label class="alt">📄 Datei / Fotos wählen<input id="pick" type="file" accept="image/*,application/pdf" multiple></label>
<div id="log"></div>
<script>
const log=document.getElementById('log');
async function send(files){for(const f of files){const row=document.createElement('div');
row.textContent='⏳ '+f.name;log.prepend(row);const fd=new FormData();fd.append('file',f,f.name);
try{const r=await fetch('upload',{method:'POST',body:fd});row.className=r.ok?'ok':'err';
row.textContent=(r.ok?'✓ ':'✗ ')+f.name+(r.ok?' – im Eingang':' – '+await r.text());}
catch(e){row.className='err';row.textContent='✗ '+f.name+' – keine Verbindung';}}}
for(const id of ['cam','pick'])document.getElementById(id).addEventListener('change',e=>{send(e.target.files);e.target.value='';});
</script></body></html>"""


def lan_ip() -> str:
    """IP-Adresse im Heimnetz (UDP-„connect“ verschickt nichts, es wählt nur die Netzwerkkarte)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.254.254.254", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class _Bridge(QObject):
    received = Signal(str)


class PhoneServer:
    def __init__(self, dest: Path):
        self.dest = dest
        self.token = secrets.token_urlsafe(9)
        self.bridge = _Bridge()
        dest.mkdir(parents=True, exist_ok=True)
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok_path(self, suffix=""):
                path = self.path.split("?")[0].rstrip("/")
                return secrets.compare_digest(path, f"/{server.token}/{suffix}".rstrip("/"))

            def do_GET(self):
                if not self._ok_path():
                    self.send_error(404)
                    return
                body = PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if not self._ok_path("upload"):
                    self.send_error(404)
                    return
                n = int(self.headers.get("Content-Length") or 0)
                ctype = self.headers.get("Content-Type", "")
                if n <= 0 or n > MAX_UPLOAD or "multipart/form-data" not in ctype:
                    self._reply(413, "Datei zu groß oder ungültig")
                    return
                raw = self.rfile.read(n)
                msg = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw)
                saved = 0
                for part in msg.walk() if msg.is_multipart() else []:
                    name = part.get_filename()
                    if not name:
                        continue
                    ext = Path(name).suffix.lower() or ".jpg"
                    if ext not in ALLOWED:
                        continue
                    data = part.get_payload(decode=True) or b""
                    if not data:
                        continue
                    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                    out = server.dest / f"Handy-{stamp}-{secrets.token_hex(2)}{ext}"
                    out.write_bytes(data)
                    server.bridge.received.emit(str(out))
                    saved += 1
                self._reply(200 if saved else 400, "ok" if saved else "Keine Datei erkannt")

            def _reply(self, code, text):
                body = text.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.ip = lan_ip()
        self.httpd = ThreadingHTTPServer((self.ip, 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://{self.ip}:{self.port}/{self.token}/"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def qr_pixmap(text: str, px: int = 260) -> QPixmap:
    m = qr.encode(text)
    n = len(m)
    quiet = 4
    cell = max(2, px // (n + 2 * quiet))
    size = cell * (n + 2 * quiet)
    img = QImage(size, size, QImage.Format.Format_RGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#000000"))
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                p.drawRect(QRectF((x + quiet) * cell, (y + quiet) * cell, cell, cell))
    p.end()
    return QPixmap.fromImage(img)


class PhoneScanDialog(QDialog):
    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib = lib
        self.setWindowTitle("Handy-Scan")
        self.resize(560, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)
        t = QLabel("Handy-Scan")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        try:
            self.server = PhoneServer(APPDATA / "handy-eingang")
        except OSError as e:
            self.server = None
            lay.addWidget(wrap_label(f"Konnte den Handy-Scan nicht starten: {e}", "warnBox"))
            return
        lay.addWidget(wrap_label("1. Handy ins gleiche WLAN wie diesen PC.  2. QR-Code mit der Kamera scannen.  "
                                 "3. Beleg fotografieren – fertig, er erscheint im Eingang.", "hint"))
        img = QLabel()
        img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img.setPixmap(qr_pixmap(self.server.url, 280))
        lay.addWidget(img)
        url = QLabel(html.escape(self.server.url))
        url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        url.setAlignment(Qt.AlignmentFlag.AlignCenter)
        url.setObjectName("muted")
        lay.addWidget(url)
        self.log = QListWidget()
        self.log.setMaximumHeight(130)
        lay.addWidget(self.log)
        lay.addWidget(wrap_label("Nur solange dieses Fenster offen ist und nur im eigenen Netz – nichts geht über das "
                                 "Internet. Die Verbindung ist durch die Geheim-Adresse geschützt, aber nicht "
                                 "verschlüsselt: nur im eigenen WLAN nutzen, nicht im öffentlichen. Fragt Windows beim "
                                 "ersten Mal nach der Firewall: „Private Netzwerke“ erlauben.", "faint"))
        row = QHBoxLayout()
        cp = QPushButton("Adresse kopieren")
        cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.server.url))
        close = QPushButton("Fertig")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row.addWidget(cp)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.server.bridge.received.connect(self._got, Qt.ConnectionType.QueuedConnection)

    def _got(self, path: str):
        self.log.insertItem(0, f"✓  {Path(path).name} – im Eingang")
        self.lib.add_paths([path], origin="phone")

    def done(self, r):
        if getattr(self, "server", None):
            self.server.stop()
            self.server = None
        super().done(r)
