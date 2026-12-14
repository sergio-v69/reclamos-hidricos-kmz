import csv
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.apply_location_corrections import apply_corrections, sync_manual_corrections


class ApplyLocationCorrectionsTest(unittest.TestCase):
    def test_updates_csv_and_regenerates_kmz(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            csv_path = tmp_path / "reclamos.csv"
            kmz_path = tmp_path / "reclamos.kmz"
            with csv_path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "id",
                        "ticket",
                        "estado",
                        "direccion",
                        "problema",
                        "descripcion",
                        "lat",
                        "lng",
                        "fuente",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "estado": "Pendiente",
                        "direccion": "Roldan 1370",
                        "problema": "Otros",
                        "descripcion": "Descripcion",
                        "lat": "-27.44",
                        "lng": "-59.00",
                        "fuente": "Nominatim/OSM",
                    }
                )

            result = apply_corrections(
                csv_path,
                kmz_path,
                [{"ticket": "1001", "lat": -27.4495123, "lng": -59.0091703}],
            )

            with csv_path.open("r", encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(result["updated"], 1)
            self.assertEqual(rows[0]["lat"], "-27.4495123")
            self.assertEqual(rows[0]["lng"], "-59.0091703")
            self.assertEqual(rows[0]["fuente"], "Correccion manual")
            with zipfile.ZipFile(kmz_path) as kmz:
                kml = kmz.read("doc.kml").decode("utf-8")
            self.assertIn("<name>1001</name>", kml)
            self.assertIn("-59.0091703,-27.4495123,0", kml)

    def test_syncs_manual_corrections_into_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            source_csv = tmp_path / "original.csv"
            target_csv = tmp_path / "copia.csv"
            target_kmz = tmp_path / "copia.kmz"
            fieldnames = [
                "id",
                "ticket",
                "estado",
                "direccion",
                "problema",
                "descripcion",
                "lat",
                "lng",
                "fuente",
            ]
            with source_csv.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "estado": "Pendiente",
                        "direccion": "Roldan 1370",
                        "problema": "Otros",
                        "descripcion": "Descripcion",
                        "lat": "-27.45",
                        "lng": "-59.01",
                        "fuente": "Correccion manual",
                    }
                )
            with target_csv.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "estado": "Pendiente",
                        "direccion": "Roldan 1370",
                        "problema": "Otros",
                        "descripcion": "Descripcion",
                        "lat": "-27.44",
                        "lng": "-59.00",
                        "fuente": "Nominatim/OSM",
                    }
                )

            result = sync_manual_corrections(source_csv, target_csv, target_kmz)

            with target_csv.open("r", encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(result["updated"], 1)
            self.assertEqual(rows[0]["lat"], "-27.45")
            self.assertEqual(rows[0]["lng"], "-59.01")
            self.assertEqual(rows[0]["fuente"], "Correccion manual")

    def test_matches_ticket_with_decimal_suffix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            csv_path = tmp_path / "reclamos.csv"
            kmz_path = tmp_path / "reclamos.kmz"
            fieldnames = [
                "id",
                "ticket",
                "estado",
                "direccion",
                "problema",
                "descripcion",
                "lat",
                "lng",
                "fuente",
            ]
            with csv_path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001.0",
                        "estado": "Pendiente",
                        "direccion": "Roldan 1370",
                        "problema": "Otros",
                        "descripcion": "Descripcion",
                        "lat": "-27.44",
                        "lng": "-59.00",
                        "fuente": "Nominatim/OSM",
                    }
                )

            result = apply_corrections(
                csv_path,
                kmz_path,
                [{"ticket": "1001", "lat": -27.4495123, "lng": -59.0091703}],
            )

            with csv_path.open("r", encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(result["updated"], 1)
            self.assertEqual(rows[0]["lat"], "-27.4495123")
            self.assertEqual(rows[0]["lng"], "-59.0091703")

    def test_saves_reference_address_with_manual_location(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            csv_path = root / "reclamos.csv"
            kmz_path = root / "reclamos.kmz"
            with csv_path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=["ticket", "lat", "lng", "fuente", "direccion_corregida"],
                )
                writer.writeheader()
                writer.writerow({"ticket": "1001.0", "lat": "", "lng": "", "fuente": ""})

            apply_corrections(
                csv_path,
                kmz_path,
                [
                    {
                        "ticket": "1001",
                        "lat": -27.45,
                        "lng": -59.0,
                        "direccion_corregida": "Urquiza 655",
                    }
                ],
            )

            with csv_path.open("r", encoding="utf-8", newline="") as file:
                row = next(csv.DictReader(file))
            self.assertEqual(row["direccion_corregida"], "Urquiza 655")


if __name__ == "__main__":
    unittest.main()
