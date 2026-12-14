import sys
import tempfile
import unittest
from pathlib import Path


SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from windows_launcher import build_data_paths, resolve_data_dir


class WindowsLauncherTest(unittest.TestCase):
    def test_resolves_relative_data_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            self.assertEqual(resolve_data_dir(base, "datos"), (base / "datos").resolve())

    def test_builds_all_edit_server_paths(self):
        data_dir = Path("C:/portable/datos")
        paths = build_data_paths(data_dir)
        self.assertEqual(paths["serve_dir"], data_dir)
        self.assertEqual(paths["copy_csv"].name, "reclamos_hidricos_geolocalizados_copia.csv")
        self.assertEqual(paths["normalizer_html"].name, "normalizador_direcciones.html")
        self.assertEqual(paths["ml_predictions"].parent.name, "ml_geolocalizacion_2026-06-06")
        self.assertEqual(paths["period_csv"].name, "reclamos_desde_2026-05-01.csv")
        self.assertEqual(paths["period_normalizer_html"].name, "normalizador_desde_2026-05-01.html")


if __name__ == "__main__":
    unittest.main()
