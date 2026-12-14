"""Escrituras atomicas, KMZ en memoria y copias de respaldo (C5 y C7)."""

import os
import sys
import tempfile
import threading
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import safe_io  # noqa: E402
from apply_location_corrections import generate_kmz  # noqa: E402


class AtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        safe_io.configure_backups(None)
        self.temp.cleanup()

    def test_failed_replace_keeps_original_and_leaves_no_temp_files(self):
        target = self.root / "datos.csv"
        target.write_text("original", encoding="utf-8")
        with mock.patch.object(safe_io.os, "replace", side_effect=OSError("disco lleno")):
            with self.assertRaises(OSError):
                safe_io.atomic_write_text(target, "nuevo")
        self.assertEqual(target.read_text(encoding="utf-8"), "original")
        self.assertEqual([p.name for p in self.root.iterdir()], ["datos.csv"])

    def test_file_locked_by_excel_is_retried(self):
        target = self.root / "datos.csv"
        target.write_text("original", encoding="utf-8")
        real_replace = os.replace
        calls = []

        def flaky(src, dst):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("en uso")
            return real_replace(src, dst)

        with mock.patch.object(safe_io.os, "replace", side_effect=flaky), mock.patch.object(safe_io.time, "sleep"):
            safe_io.atomic_write_text(target, "nuevo")
        self.assertEqual(target.read_text(encoding="utf-8"), "nuevo")
        self.assertEqual(len(calls), 3)

    def test_kmz_is_built_in_memory_without_doc_kml(self):
        rows = [{"ticket": "1", "lat": "-27.45", "lng": "-58.98"}]
        kmz = self.root / "salida.kmz"
        self.assertEqual(generate_kmz(rows, kmz), 1)
        self.assertFalse((self.root / "doc.kml").exists())
        with zipfile.ZipFile(kmz) as archive:
            self.assertEqual(archive.namelist(), ["doc.kml"])

    def test_concurrent_kmz_generation_produces_valid_files(self):
        errors = []

        def build(index):
            try:
                rows = [{"ticket": str(n), "lat": "-27.45", "lng": "-58.98"} for n in range(index + 1)]
                generate_kmz(rows, self.root / f"k{index}.kmz")
            except Exception as exc:  # pragma: no cover - solo para informar
                errors.append(exc)

        threads = [threading.Thread(target=build, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        for index in range(8):
            with zipfile.ZipFile(self.root / f"k{index}.kmz") as archive:
                self.assertEqual(archive.read("doc.kml").decode("utf-8").count("<Placemark>"), index + 1)


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.backups = self.root / "respaldos"
        safe_io.configure_backups(self.backups)

    def tearDown(self):
        safe_io.configure_backups(None)
        self.temp.cleanup()

    def backup_files(self):
        return sorted(p.name for p in self.backups.rglob("*") if p.is_file())

    def test_backup_before_overwrite(self):
        target = self.root / "correcciones.json"
        target.write_text('{"a": 1}', encoding="utf-8")
        safe_io.atomic_write_text(target, '{"a": 2}')
        files = list(self.backups.rglob("*_correcciones.json"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), '{"a": 1}')
        self.assertEqual(files[0].parent.name, date.today().strftime("%Y-%m-%d"))

    def test_at_most_one_backup_per_file_every_five_minutes(self):
        target = self.root / "datos.csv"
        target.write_text("v1", encoding="utf-8")
        for version in ("v2", "v3", "v4"):
            safe_io.atomic_write_text(target, version)
        self.assertEqual(len(self.backup_files()), 1)

    def test_html_and_new_files_are_not_backed_up(self):
        safe_io.atomic_write_text(self.root / "nuevo.csv", "x")
        page = self.root / "mapa.html"
        page.write_text("a", encoding="utf-8")
        safe_io.atomic_write_text(page, "b")
        self.assertEqual(self.backup_files(), [])

    def test_folders_older_than_30_days_are_removed(self):
        old = self.backups / "2026-01-01"
        recent = self.backups / "2026-12-01"
        other = self.backups / "no_borrar"
        for folder in (old, recent, other):
            folder.mkdir(parents=True)
        removed = safe_io.cleanup_old_backups(today=date(2026, 12, 14))
        self.assertEqual(removed, ["2026-01-01"])
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(other.exists())

    def test_no_backups_when_not_configured(self):
        safe_io.configure_backups(None)
        target = self.root / "datos.csv"
        target.write_text("v1", encoding="utf-8")
        safe_io.atomic_write_text(target, "v2")
        self.assertFalse(self.backups.exists() and any(self.backups.rglob("*.csv")))


if __name__ == "__main__":
    unittest.main()
