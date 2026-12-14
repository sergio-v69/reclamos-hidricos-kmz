import csv
import tempfile
import unittest
from pathlib import Path

from src.build_ml_review_map import build_map


class MlReviewMapTest(unittest.TestCase):
    def test_builds_review_map(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            csv_path = root / "predicciones.csv"
            html_path = root / "mapa.html"
            fields = [
                "ticket",
                "direccion",
                "descripcion",
                "grupo_origen",
                "lat_sugerida",
                "lng_sugerida",
                "confianza",
                "ticket_vecino_principal",
                "direccion_vecino_principal",
                "accion_recomendada",
            ]
            with csv_path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                writer.writerow(
                    {
                        "ticket": "1001",
                        "direccion": "Urquiza 655",
                        "descripcion": "Limpieza",
                        "grupo_origen": "pendiente",
                        "lat_sugerida": "-27.47",
                        "lng_sugerida": "-58.97",
                        "confianza": "ALTA",
                        "ticket_vecino_principal": "1002",
                        "direccion_vecino_principal": "Urquiza 655",
                        "accion_recomendada": "Revisar",
                    }
                )

            result = build_map(csv_path, html_path)
            html = html_path.read_text(encoding="utf-8")

            self.assertEqual(result["tickets"], 1)
            self.assertIn("Control de geolocalizaciones reconocidas por ML", html)
            self.assertIn('"ticket": "1001"', html)
            self.assertIn("confidenceFilter", html)
            self.assertIn("leaflet@1.9.4", html)
            self.assertIn("Aprobar ubicacion", html)
            self.assertIn("Mover punto", html)
            self.assertIn("Llamar al vecino", html)
            self.assertIn("Guardar nueva ubicacion y aprobar", html)
            self.assertIn("Relocalizar con datos manuales", html)
            self.assertIn("Buscar direccion", html)
            self.assertIn("addressSearch", html)
            self.assertIn("Verificacion geocoder", html)
            self.assertIn("Direccion de referencia:", html)
            self.assertIn("reference-input", html)
            self.assertIn("/api/reverse-geocode", html)
            self.assertIn("/api/retrain-ml", html)
            self.assertIn("/api/test-geocode", html)
            self.assertIn("/api/approve-ml-location", html)
            self.assertIn("/api/mark-ml-neighbor-call", html)


if __name__ == "__main__":
    unittest.main()
