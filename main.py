"""KuraTax – Dokumente lesen, benennen, einsortieren und Steuerbelege sammeln. Offline, für Windows."""
from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from ablage import APP_NAME, __version__
from ablage.config import APPDATA, Settings

SERVER = "kuratax-single-instance"


def _log_excepthook(exc_type, exc, tb):
    APPDATA.mkdir(parents=True, exist_ok=True)
    with open(APPDATA / "error.log", "a", encoding="utf-8") as f:
        traceback.print_exception(exc_type, exc, tb, file=f)
    traceback.print_exception(exc_type, exc, tb)


def main() -> int:
    sys.excepthook = _log_excepthook
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KuraTax.App")
    except Exception:
        pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")

    files = [a for a in sys.argv[1:] if Path(a).exists()]
    # Nur eine Instanz: Dateien (z.B. aus "Senden an") an die laufende App weiterreichen
    sock = QLocalSocket()
    sock.connectToServer(SERVER)
    if sock.waitForConnected(300):
        sock.write("\n".join(files).encode("utf-8") or b"\n")
        sock.flush()
        sock.waitForBytesWritten(1000)
        return 0

    from ablage.library import Library
    from ablage.ui.main_window import MainWindow
    from ablage.ui.theme import app_icon

    app.setWindowIcon(app_icon())
    settings = Settings.load()
    try:
        lib = Library(settings)
    except Exception as e:
        QMessageBox.critical(None, APP_NAME, f"Bibliothek konnte nicht geöffnet werden:\n{settings.library}\n\n{e}")
        return 1
    win = MainWindow(lib)

    server = QLocalServer()
    QLocalServer.removeServer(SERVER)
    server.listen(SERVER)

    def on_conn():
        c = server.nextPendingConnection()

        def read():
            data = bytes(c.readAll()).decode("utf-8", errors="replace")
            paths = [p for p in data.splitlines() if p.strip()]
            if paths:
                win._import(paths)
            win.showNormal()
            win.raise_()
            win.activateWindow()
        c.readyRead.connect(read)
    server.newConnection.connect(on_conn)

    win.show()
    if not settings.tax_setup_done:
        # einmalig: Steuermodus und Umsatzsteuer abfragen (davon hängen Vorsteuer & Steuerpaket ab)
        win.run_first_setup()
    if files:
        win._import(files)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
