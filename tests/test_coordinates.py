"""Validacion de coordenadas antes de escribir (C4)."""

import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from apply_location_corrections import apply_corrections  # noqa: E402
from server_fixtures import FIELDS, ROWS, write_csv  # noqa: E402


class CoordinateValidationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.csv = root / "reclamos.csv"
        self.kmz = root / "reclamos.kmz"
        write_csv(self.csv, FIELDS, ROWS)

    def tearDown(self):
        self.temp.cleanup()

    def assert_rejected(self, corrections):
        before = self.csv.read_bytes()
        with self.assertRaises(ValueError) as context:
            apply_corrections(self.csv, self.kmz, corrections)
        self.assertEqual(self.csv.read_bytes(), before)
        self.assertFalse(self.kmz.exists())
        return str(context.exception)

    def test_bad_values_are_rejected(self):
        cases = {
            "texto": {"ticket": "1002", "lat": "abc", "lng": -58.97},
            "vacio": {"ticket": "1002", "lat": "", "lng": ""},
            "nulo": {"ticket": "1002", "lat": None, "lng": -58.97},
            "infinito": {"ticket": "1002", "lat": "inf", "lng": -58.97},
            "nan": {"ticket": "1002", "lat": "nan", "lng": -58.97},
            "fuera de Resistencia": {"ticket": "1002", "lat": -34.6, "lng": -58.4},
            "invertidas": {"ticket": "1002", "lat": -58.97, "lng": -27.46},
            "booleano": {"ticket": "1002", "lat": True, "lng": -58.97},
            "sin ticket": {"lat": -27.46, "lng": -58.97},
        }
        for name, correction in cases.items():
            with self.subTest(caso=name):
                self.assert_rejected([correction])

    def test_one_bad_correction_blocks_the_whole_batch(self):
        message = self.assert_rejected(
            [
                {"ticket": "1002", "lat": -27.46, "lng": -58.97},
                {"ticket": "1003", "lat": 0, "lng": 0},
            ]
        )
        self.assertIn("1003", message)
        self.assertIn("No se guardo nada", message)

    def test_valid_values_including_decimal_comma(self):
        result = apply_corrections(self.csv, self.kmz, [{"ticket": "1002", "lat": "-27,46", "lng": "-58.97"}])
        self.assertEqual(result["updated"], 1)
        self.assertIn("-27.46,-58.97", self.csv.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
