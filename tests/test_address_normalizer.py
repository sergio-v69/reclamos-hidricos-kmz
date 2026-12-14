import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AddressNormalizerTest(unittest.TestCase):
    def test_builds_manual_address_normalizer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            csv_path = tmp_path / "pendientes.csv"
            corrections_path = tmp_path / "correcciones.json"
            html_path = tmp_path / "normalizador.html"

            with csv_path.open("w", encoding="utf-8", newline="") as file:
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
                        "lat",
                        "lng",
                        "fuente",
                        "consulta_sugerida",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "fecha": "2026-04-15 15:15",
                        "estado": "Pendiente",
                        "direccion": "Mz 12 Pc 3 Leandro N Alem y C21",
                        "problema": "Reclamo hidrico",
                        "descripcion": "Referencia frente a plaza",
                        "lat": "",
                        "lng": "",
                        "fuente": "",
                        "consulta_sugerida": "Leandro N Alem 2900, Resistencia, Chaco, Argentina",
                    }
                )

            corrections_path.write_text(
                json.dumps(
                    {
                        "1001": {
                            "ticket": "1001",
                            "correctedAddress": "Leandro N Alem 2900",
                            "note": "Normalizada manualmente",
                        }
                    }
                ),
                encoding="utf-8",
            )

            script_path = Path(__file__).resolve().parents[1] / "src" / "build_address_normalizer.py"
            result = subprocess.run(
                [sys.executable, str(script_path), str(csv_path), str(corrections_path), str(html_path)],
                check=True,
                capture_output=True,
                text=True,
            )

            html = html_path.read_text(encoding="utf-8")
            self.assertIn('"tickets": 1', result.stdout)
            self.assertIn("Normalizar direcciones pendientes", html)
            self.assertIn("Editar ticket", html)
            self.assertIn("Probar geolocalizacion", html)
            self.assertIn("comparisonMap", html)
            self.assertIn("leaflet@1.9.4", html)
            self.assertIn("Nueva ubicacion probada", html)
            self.assertIn("Mover nueva ubicacion", html)
            self.assertIn("/api/reverse-geocode", html)
            self.assertIn("Llamar al vecino", html)
            self.assertIn("Guardar correcciones", html)
            self.assertIn("Geolocalizar corregidas", html)
            self.assertIn("reviewedCount", html)
            self.assertIn("mlReviewCount", html)
            self.assertIn("Verificar IA/ML", html)
            self.assertIn("Solo verificar ubicacion", html)
            self.assertIn("/api/address-corrections", html)
            self.assertIn("/api/geocode-corrected-addresses", html)
            self.assertIn("APPLY_CORRECTIONS_ENDPOINT", html)
            self.assertIn("/api/test-geocode", html)
            self.assertIn("Leandro N Alem 2900", html)
            self.assertIn("Referencia frente a plaza", html)

    def test_builds_geolocated_review_normalizer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            csv_path = tmp_path / "chequear.csv"
            corrections_path = tmp_path / "correcciones.json"
            html_path = tmp_path / "normalizador_revision.html"

            with csv_path.open("w", encoding="utf-8", newline="") as file:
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
                        "lat",
                        "lng",
                        "fuente",
                        "consulta_sugerida",
                        "puntaje_chequeo",
                        "nivel_chequeo",
                        "motivo_chequeo",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "fecha": "2026-04-15 15:15",
                        "estado": "Pendiente",
                        "direccion": "Honduras 515",
                        "problema": "Reclamo hidrico",
                        "descripcion": "Zanja tapada",
                        "lat": "-27.47673",
                        "lng": "-59.00589",
                        "fuente": "Nominatim/OSM copia",
                        "consulta_sugerida": "Honduras 515",
                        "puntaje_chequeo": "70",
                        "nivel_chequeo": "ALTA",
                        "motivo_chequeo": "Texto parecido pero lejos.",
                    }
                )
            corrections_path.write_text("{}", encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "src" / "build_address_normalizer.py"
            result = subprocess.run(
                [
                    sys.executable,
                    str(script_path),
                    str(csv_path),
                    str(corrections_path),
                    str(html_path),
                    "--include-geolocated",
                    "--title",
                    "Revisar geolocalizaciones",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            html = html_path.read_text(encoding="utf-8")
            self.assertIn('"tickets": 1', result.stdout)
            self.assertIn("Revisar geolocalizaciones", html)
            self.assertIn("Motivo para chequear", html)
            self.assertIn("Mapa de comparacion", html)
            self.assertIn("ubicacion actual", html)
            self.assertIn("nueva ubicacion probada", html)
            self.assertIn("Mover nueva ubicacion", html)
            self.assertIn("Direccion corregida actualizada desde el punto movido", html)
            self.assertIn("No necesita chequear", html)
            self.assertIn("Ticket guardado y quitado de la lista de chequeo", html)
            self.assertIn("base geolocalizada", html)
            self.assertIn("/api/apply-corrections", html)
            self.assertIn("no necesita chequear la ubicacion", html)
            self.assertIn("REVIEW_MODE = true", html)
            self.assertIn("Verificar IA/ML", html)
            self.assertIn("showMlReviewOnly", html)
            self.assertIn("needsMlReview", html)
            self.assertIn("Texto parecido pero lejos.", html)
            self.assertIn("-27.47673", html)


if __name__ == "__main__":
    unittest.main()
