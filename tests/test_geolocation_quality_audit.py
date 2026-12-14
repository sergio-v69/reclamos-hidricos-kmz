import csv
import tempfile
import unittest
from pathlib import Path

from src.audit_geolocation_quality import audit_quality


class GeolocationQualityAuditTest(unittest.TestCase):
    def test_flags_similar_text_far_apart(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_csv = root / "geolocalizados.csv"
            output_csv = root / "chequear.csv"
            fields = [
                "ticket",
                "fecha",
                "estado",
                "direccion",
                "problema",
                "descripcion",
                "lat",
                "lng",
                "fuente",
                "direccion_corregida",
                "nota_correccion",
            ]
            with input_csv.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                writer.writerow(
                    {
                        "ticket": "1001",
                        "fecha": "2026-06-01",
                        "estado": "Pendiente",
                        "direccion": "Honduras 515",
                        "problema": "Zanja",
                        "descripcion": "Zanja tapada en Honduras 515",
                        "lat": "-27.47673",
                        "lng": "-59.00589",
                        "fuente": "Nominatim/OSM copia",
                    }
                )
                writer.writerow(
                    {
                        "ticket": "1002",
                        "fecha": "2026-06-01",
                        "estado": "Pendiente",
                        "direccion": "Honduras 515",
                        "problema": "Zanja",
                        "descripcion": "Zanja tapada en Honduras 515",
                        "lat": "-27.41000",
                        "lng": "-58.95000",
                        "fuente": "Nominatim/OSM copia",
                    }
                )

            summary = audit_quality(input_csv, output_csv, min_score=35)
            with output_csv.open("r", encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))

            self.assertEqual(summary["geolocalizados_analizados"], 2)
            self.assertGreaterEqual(summary["para_chequear"], 1)
            self.assertTrue(any("Texto muy parecido" in row["motivo_chequeo"] for row in rows))


if __name__ == "__main__":
    unittest.main()
