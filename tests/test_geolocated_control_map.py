import csv
import tempfile
import unittest
from pathlib import Path

from src.build_geolocated_control_map import build_map


class GeolocatedControlMapTest(unittest.TestCase):
    def test_builds_map_for_all_geolocated_tickets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            csv_path = root / "geolocalizados.csv"
            html_path = root / "control.html"
            fields = [
                "id",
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
            ]
            with csv_path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "fecha": "2026-06-01",
                        "estado": "Pendiente",
                        "direccion": "Honduras 515",
                        "problema": "Zanja",
                        "descripcion": "Zanja tapada",
                        "lat": "-27.47673",
                        "lng": "-59.00589",
                        "fuente": "Nominatim/OSM copia",
                        "direccion_corregida": "",
                    }
                )

            result = build_map(csv_path, html_path)
            html = html_path.read_text(encoding="utf-8")

            self.assertEqual(result["tickets"], 1)
            self.assertIn("Control de tickets geolocalizados", html)
            self.assertIn('"ticket": "1001"', html)
            self.assertIn("Direccion de referencia:", html)
            self.assertIn("Buscar/probar ubicacion", html)
            self.assertIn("addressSearch", html)
            self.assertIn("Buscar ubicacion", html)
            self.assertIn("Mover punto", html)
            self.assertIn("Guardar cambios", html)
            self.assertIn("/api/apply-corrections", html)
            self.assertIn("/api/test-geocode", html)
            self.assertIn("/api/reverse-geocode", html)


if __name__ == "__main__":
    unittest.main()
