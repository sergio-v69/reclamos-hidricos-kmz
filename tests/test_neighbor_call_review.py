import csv
import tempfile
import unittest
from pathlib import Path

from src.build_neighbor_call_review import build_review


class NeighborCallReviewTest(unittest.TestCase):
    def test_builds_neighbor_call_review_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            call_csv = root / "llamar.csv"
            predictions_csv = root / "predicciones.csv"
            output_html = root / "revision.html"

            with call_csv.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "id",
                        "ticket",
                        "fecha",
                        "estado",
                        "direccion",
                        "problema",
                        "descripcion",
                        "direccion_corregida",
                        "nota_correccion",
                        "requiere_llamada_vecino",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1.0",
                        "ticket": "1001.0",
                        "fecha": "2026-06-01",
                        "estado": "Pendiente",
                        "direccion": "Mza 80 casa 7",
                        "problema": "Inundacion",
                        "descripcion": "No corre el agua",
                        "direccion_corregida": "",
                        "nota_correccion": "Requiere llamada",
                        "requiere_llamada_vecino": "SI",
                    }
                )

            with predictions_csv.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "ticket",
                        "lat_sugerida",
                        "lng_sugerida",
                        "confianza",
                        "ticket_vecino_principal",
                        "direccion_vecino_principal",
                        "metodo_geolocalizacion",
                        "accion_recomendada",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "ticket": "1001",
                        "lat_sugerida": "-27.47",
                        "lng_sugerida": "-58.97",
                        "confianza": "MEDIA",
                        "ticket_vecino_principal": "900",
                        "direccion_vecino_principal": "Calle Falsa 123",
                        "metodo_geolocalizacion": "street_height",
                        "accion_recomendada": "Revisar antes de aprobar.",
                    }
                )

            result = build_review(call_csv, predictions_csv, output_html)
            html = output_html.read_text(encoding="utf-8")

            self.assertEqual(result["tickets"], 1)
            self.assertEqual(result["with_point"], 1)
            self.assertIn("Revision de tickets para llamar al vecino", html)
            self.assertIn('"ticket": "1001"', html)
            self.assertIn("Aprobar geolocalizacion", html)
            self.assertIn("Primero probar direccion", html)
            self.assertIn("Mover punto", html)
            self.assertIn("Probar direccion", html)
            self.assertIn("/api/approve-ml-location", html)
            self.assertIn("/api/reverse-geocode", html)
            self.assertIn("/api/test-geocode", html)
            self.assertIn("pointFilter", html)


if __name__ == "__main__":
    unittest.main()
