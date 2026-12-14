import csv
import tempfile
import unittest
from pathlib import Path

from src.ml_location_approval import append_approval, mark_for_neighbor_call, remove_prediction


class MlLocationApprovalTest(unittest.TestCase):
    def test_removes_prediction_and_records_approval(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            predictions = root / "predicciones.csv"
            approvals = root / "aprobadas.csv"
            with predictions.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=["ticket", "lat_sugerida", "lng_sugerida"])
                writer.writeheader()
                writer.writerows(
                    [
                        {"ticket": "1001.0", "lat_sugerida": "-27.4", "lng_sugerida": "-59.0"},
                        {"ticket": "1002", "lat_sugerida": "-27.5", "lng_sugerida": "-58.9"},
                    ]
                )

            result = remove_prediction(predictions, "1001")
            append_approval(
                approvals,
                {"ticket": "1001", "lat": -27.4, "lng": -59.0, "confianza": "ALTA"},
            )

            self.assertEqual(result, {"removed": 1, "remaining": 1})
            with approvals.open("r", encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(rows[0]["ticket"], "1001")
            self.assertEqual(rows[0]["confianza"], "ALTA")

    def test_marks_neighbor_call_without_losing_existing_corrections(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "correcciones.json"
            path.write_text(
                '{"1000": {"ticket": "1000", "correctedAddress": "Urquiza 655"}}',
                encoding="utf-8",
            )

            result = mark_for_neighbor_call(path, {"ticket": "1001.0"})

            self.assertTrue(result["needsPrecision"])
            content = path.read_text(encoding="utf-8")
            self.assertIn('"1000"', content)
            self.assertIn('"1001"', content)


if __name__ == "__main__":
    unittest.main()
