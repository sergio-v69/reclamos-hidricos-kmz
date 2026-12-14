import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class InteractiveMapTest(unittest.TestCase):
    def test_builds_interactive_map_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            csv_path = tmp_path / "reclamos.csv"
            call_csv_path = tmp_path / "llamar_vecino.csv"
            html_path = tmp_path / "mapa.html"
            with csv_path.open("w", newline="", encoding="utf-8") as file:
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
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "id": "1",
                        "ticket": "1001",
                        "fecha": "2026-04-15 15:15",
                        "estado": "Pendiente",
                        "direccion": "Roldan 1370",
                        "problema": "Caños de zanja obstruido",
                        "descripcion": "La zanja esta tapada",
                        "lat": "-27.4495123",
                        "lng": "-59.0091703",
                        "fuente": "Coordenadas en descripcion",
                    }
                )
            with call_csv_path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=["ticket", "direccion"])
                writer.writeheader()
                writer.writerow({"ticket": "2002", "direccion": "Mz 10 casa 1"})

            script_path = Path(__file__).resolve().parents[1] / "src" / "build_interactive_map.py"
            result = subprocess.run(
                [sys.executable, str(script_path), str(csv_path), str(html_path), "--call-csv", str(call_csv_path)],
                check=True,
                capture_output=True,
                text=True,
            )

            html = html_path.read_text(encoding="utf-8")
            self.assertIn('"tickets": 1', result.stdout)
            self.assertIn('"callNeighborCount": 1', result.stdout)
            self.assertIn("Mapa de Reclamos Hidricos", html)
            self.assertIn('"ticket": "1001"', html)
            self.assertIn('"callNeighborCount": 1', html)
            self.assertIn("callNeighborCount", html)
            self.assertIn('"fecha": "2026-04-15 15:15"', html)
            self.assertIn("dateFrom", html)
            self.assertIn("dateTo", html)
            self.assertIn("Todos los estados", html)
            self.assertIn("Todos los problemas", html)
            self.assertIn("Todas las fuentes", html)
            self.assertIn("llamar al vecino", html)
            self.assertIn("La zanja esta tapada", html)
            self.assertIn("leaflet@1.9.4", html)
            self.assertIn("Editar ubicaciones", html)
            self.assertIn("Normalizar direcciones", html)
            self.assertIn("Actualizar CSV/KMZ", html)
            self.assertIn("draggable: editMode", html)
            self.assertIn("/api/apply-corrections", html)
            self.assertIn("APPLY_ENDPOINT", html)
            self.assertIn("reclamos_hidricos_location_edits_v1", html)
            self.assertIn("normalizerButton", html)
            self.assertIn("http://127.0.0.1:18765", html)
            self.assertIn("XMLHttpRequest", html)
            self.assertIn("correcciones_ubicacion_reclamos.csv", html)
            self.assertNotIn('/[",\n', html)
            self.assertIn('lines.join("\\n")', html)


if __name__ == "__main__":
    unittest.main()
