"""Escrituras seguras de los archivos de datos.

- Escritura atomica: se escribe un archivo temporal en la misma carpeta y se reemplaza
  el original de una sola vez (os.replace). Si algo falla a mitad de camino, el archivo
  original queda intacto.
- Copia de respaldo antes de cada escritura de CSV, JSON o KMZ, cuando el servidor
  configura una carpeta de respaldos (outputs/respaldos/AAAA-MM-DD/HHMMSS_archivo).
  Para no llenar el disco se guarda como maximo una copia por archivo cada 5 minutos y
  se borran las carpetas de mas de 30 dias.
"""

import csv
import io
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

BACKUP_SUFFIXES = {".csv", ".json", ".kmz"}
BACKUP_MIN_INTERVAL_SECONDS = 300
BACKUP_KEEP_DAYS = 30
REPLACE_RETRIES = 5

_backup_root = None
_last_backup = {}
_backup_lock = threading.Lock()
_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def configure_backups(root, keep_days=BACKUP_KEEP_DAYS):
    """Activa las copias de respaldo en `root` (None las desactiva) y limpia las viejas."""
    global _backup_root
    with _backup_lock:
        _last_backup.clear()
        _backup_root = Path(root) if root is not None else None
    if _backup_root is not None:
        _backup_root.mkdir(parents=True, exist_ok=True)
        cleanup_old_backups(keep_days=keep_days)
    return _backup_root


def backup_root():
    return _backup_root


def cleanup_old_backups(keep_days=BACKUP_KEEP_DAYS, today=None):
    root = _backup_root
    if root is None or not root.exists():
        return []
    today = today or date.today()
    limit = today - timedelta(days=keep_days)
    removed = []
    for child in root.iterdir():
        if not child.is_dir() or not _DATE_DIR_RE.match(child.name):
            continue
        try:
            folder_date = datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if folder_date < limit:
            shutil.rmtree(child, ignore_errors=True)
            removed.append(child.name)
    return removed


def backup_file(path):
    """Copia `path` a la carpeta de respaldos si corresponde. Devuelve la ruta de la copia o None."""
    path = Path(path)
    root = _backup_root
    if root is None or path.suffix.lower() not in BACKUP_SUFFIXES or not path.is_file():
        return None
    key = str(path.resolve())
    now = time.monotonic()
    with _backup_lock:
        last = _last_backup.get(key)
        if last is not None and now - last < BACKUP_MIN_INTERVAL_SECONDS:
            return None
        _last_backup[key] = now
    stamp = datetime.now()
    folder = root / stamp.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{stamp.strftime('%H%M%S')}_{path.name}"
    shutil.copy2(path, target)
    logging.getLogger("cambios").info("Respaldo %s -> %s", path.name, target)
    return target


def atomic_write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup_file(path)
    handle, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        for attempt in range(REPLACE_RETRIES):
            try:
                os.replace(temp_name, path)
                break
            except PermissionError:
                # En Windows falla si otro programa (por ejemplo Excel) tiene el archivo abierto.
                if attempt == REPLACE_RETRIES - 1:
                    raise
                time.sleep(0.2 * (attempt + 1))
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)
    return path


def atomic_write_text(path, text, encoding="utf-8"):
    return atomic_write_bytes(path, text.encode(encoding))


def csv_text(fieldnames, rows, **writer_options):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, **writer_options)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def atomic_write_csv(path, fieldnames, rows, encoding="utf-8", **writer_options):
    return atomic_write_text(path, csv_text(fieldnames, rows, **writer_options), encoding=encoding)


def kmz_bytes(kml_text):
    """Arma el KMZ en memoria: no deja un doc.kml compartido en la carpeta de salida."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("doc.kml", kml_text.encode("utf-8"))
    return buffer.getvalue()
