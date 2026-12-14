import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class HomePageTest(unittest.TestCase):
    def test_builds_home_page_with_all_tools(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "index.html"
            script_path = Path(__file__).resolve().parents[1] / "src" / "build_home_page.py"

            subprocess.run(
                [sys.executable, str(script_path), str(output_path)],
                check=True,
                capture_output=True,
                text=True,
            )

            html = output_path.read_text(encoding="utf-8")
            self.assertIn("Panel principal", html)
            self.assertIn("./mapa_reclamos_interactivo_copia.html", html)
            self.assertIn("./normalizador_direcciones.html", html)
            self.assertIn("./mapa_reclamos_desde_2026-05-01.html", html)
            self.assertIn("./normalizador_desde_2026-05-01.html", html)
            self.assertIn("./ml_geolocalizacion_2026-06-06/mapa_control_predicciones_ml.html", html)
            self.assertIn("./ml_reintento_llamar_vecino_2026-06-07/revision_llamar_vecino.html", html)
            self.assertIn("./ml_reintento_llamar_vecino_2026-06-07/mapa_reintento_llamar_vecino_ml.html", html)
            self.assertNotIn('href="/', html)


if __name__ == "__main__":
    unittest.main()
