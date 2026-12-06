"""Überwachte Ordner (z.B. Downloads, Scanner-Ordner) -> Eingang."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .extract import IGNORED_EXT, is_supported


class FolderWatcher(QObject):
    found = Signal(str)

    def __init__(self):
        super().__init__()
        self._observer: Observer | None = None
        self._pending: set[str] = set()
        self._lock = threading.Lock()

    def set_folders(self, folders: list[str]):
        self.stop()
        folders = [f for f in folders if Path(f).is_dir()]
        if not folders:
            return
        self._observer = Observer()
        handler = _Handler(self._candidate)
        for f in folders:
            self._observer.schedule(handler, f, recursive=False)
        self._observer.daemon = True
        self._observer.start()

    def stop(self):
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

    def _candidate(self, path: str):
        p = Path(path)
        if p.suffix.lower() in IGNORED_EXT or not is_supported(p):
            return
        with self._lock:
            if path in self._pending:
                return
            self._pending.add(path)
        threading.Thread(target=self._wait_stable, args=(path,), daemon=True).start()

    def _wait_stable(self, path: str):
        """Warten, bis der Download/Scan fertig geschrieben ist."""
        p = Path(path)
        last = -1
        stable = 0
        for _ in range(240):  # max. 2 Minuten
            time.sleep(0.5)
            try:
                size = p.stat().st_size
            except OSError:
                break
            if size == last and size > 0:
                stable += 1
                if stable >= 3:
                    try:
                        with open(p, "rb"):
                            pass
                    except OSError:
                        continue
                    self.found.emit(path)
                    break
            else:
                stable = 0
            last = size
        with self._lock:
            self._pending.discard(path)


class _Handler(FileSystemEventHandler):
    def __init__(self, cb):
        self.cb = cb

    def on_created(self, event):
        if not event.is_directory:
            self.cb(event.src_path)

    def on_moved(self, event):  # Browser benennen .crdownload -> .pdf um
        if not event.is_directory:
            self.cb(event.dest_path)
