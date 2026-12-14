"""Pruebas de los 12 endpoints del servidor de edición con datos sintéticos.

Las llamadas a servicios externos (Nominatim y el reentrenamiento ML) se reemplazan
por versiones locales para que las pruebas no dependan de la red.
"""

import json
import unittest
import zipfile
from unittest import mock

from server_fixtures import ServerSandbox, read_csv, row_by_ticket

import edit_server


class EditServerEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = ServerSandbox().start()
        self.paths = self.sandbox.paths

    def tearDown(self):
        self.sandbox.stop()

    def post(self, path, payload):
        return self.sandbox.post_json(path, payload)

    def assert_kmz_has(self, kmz_path, count):
        with zipfile.ZipFile(kmz_path) as archive:
            kml = archive.read("doc.kml").decode("utf-8")
        self.assertEqual(kml.count("<Placemark>"), count)

    def test_unknown_endpoint_returns_404(self):
        status, _payload, _headers = self.post("/api/no-existe", {})
        self.assertEqual(status, 404)

    def test_apply_corrections_updates_both_bases_and_kmz(self):
        status, payload = self.post(
            "/api/apply-corrections",
            {"corrections": [{"ticket": "1002", "lat": -27.46, "lng": -58.97}]},
        )[:2]
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 1)
        for key in ("csv_path", "copy_csv_path"):
            row = row_by_ticket(self.paths[key], "1002")
            self.assertEqual((row["lat"], row["lng"]), ("-27.46", "-58.97"))
            self.assertEqual(row["fuente"], "Correccion manual")
        self.assert_kmz_has(self.paths["copy_kmz_path"], 2)
        self.assertTrue(self.paths["copy_html_path"].exists())

    def test_apply_corrections_unknown_ticket_is_error(self):
        status, payload = self.post(
            "/api/apply-corrections",
            {"corrections": [{"ticket": "9999", "lat": -27.46, "lng": -58.97}]},
        )[:2]
        self.assertGreaterEqual(status, 400)
        self.assertFalse(payload["ok"])

    def test_apply_period_corrections_updates_period_and_master(self):
        status, payload = self.post(
            "/api/apply-period-corrections",
            {"corrections": [{"ticket": "1002", "lat": -27.47, "lng": -58.96}]},
        )[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(payload["master_updated"], 1)
        self.assertEqual(row_by_ticket(self.paths["period_csv_path"], "1002")["lat"], "-27.47")
        self.assertEqual(row_by_ticket(self.paths["copy_csv_path"], "1002")["lat"], "-27.47")
        self.assertTrue(self.paths["period_normalizer_html_path"].exists())

    def test_period_address_corrections_saves_period_json(self):
        status, payload = self.post(
            "/api/period-address-corrections",
            {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
        )[:2]
        self.assertEqual(status, 200, payload)
        saved = json.loads(self.paths["period_corrections_path"].read_text(encoding="utf-8"))
        self.assertEqual(saved["1002"]["correctedAddress"], "Calle Inventada 210")
        general = json.loads(self.paths["address_corrections_path"].read_text(encoding="utf-8"))
        self.assertEqual(set(general), {"1002", "1003"}, "no debe tocar las correcciones generales")

    def test_geocode_period_corrected_addresses_uses_cache(self):
        status, payload = self.post(
            "/api/geocode-period-corrected-addresses",
            {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
        )[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(payload["master_updated"], 1)
        self.assertEqual(row_by_ticket(self.paths["period_csv_path"], "1002")["lat"], "-27.46")
        self.assertEqual(row_by_ticket(self.paths["copy_csv_path"], "1002")["lat"], "-27.46")

    def test_address_corrections_saves_and_refreshes_call_list(self):
        status, payload = self.post(
            "/api/address-corrections",
            {
                "corrections": [
                    {"ticket": "1002", "correctedAddress": "Calle Inventada 220"},
                    {"ticket": "1003", "needsPrecision": True, "note": "llamar"},
                ]
            },
        )[:2]
        self.assertEqual(status, 200, payload)
        saved = json.loads(self.paths["address_corrections_path"].read_text(encoding="utf-8"))
        self.assertEqual(saved["1002"]["correctedAddress"], "Calle Inventada 220")
        self.assertEqual(payload["call_count"], 1)
        self.assertEqual([row["ticket"] for row in read_csv(self.paths["call_csv_path"])], ["1003"])
        self.assertTrue(self.paths["normalizer_html_path"].exists())

    def test_geocode_corrected_addresses_updates_copy(self):
        status, payload = self.post(
            "/api/geocode-corrected-addresses",
            {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
        )[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["updated"], 1)
        row = row_by_ticket(self.paths["copy_csv_path"], "1002")
        self.assertEqual((row["lat"], row["fuente"]), ("-27.46", "Direccion corregida manual"))

    def test_test_geocode_reads_from_cache(self):
        status, payload = self.post("/api/test-geocode", {"address": "Calle Inventada 210"})[:2]
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["found"])
        self.assertTrue(payload["from_cache"])
        self.assertEqual(payload["lat"], -27.46)

    def test_approve_ml_location_applies_and_removes_prediction(self):
        status, payload = self.post(
            "/api/approve-ml-location",
            {"ticket": "1002", "lat": -27.46, "lng": -58.97, "reference_address": "Calle Prueba 100"},
        )[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["remaining_predictions"], 0)
        self.assertEqual(row_by_ticket(self.paths["copy_csv_path"], "1002")["lat"], "-27.46")
        self.assertEqual(len(read_csv(self.paths["ml_approvals_path"])), 1)
        self.assertTrue(self.paths["ml_map_html_path"].exists())

    def test_approve_ml_location_rejects_out_of_area(self):
        before = self.paths["copy_csv_path"].read_bytes()
        status, payload = self.post("/api/approve-ml-location", {"ticket": "1002", "lat": 10, "lng": 10})[:2]
        self.assertGreaterEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertEqual(self.paths["copy_csv_path"].read_bytes(), before)

    def test_mark_ml_neighbor_call_merges_single_ticket(self):
        status, payload = self.post("/api/mark-ml-neighbor-call", {"ticket": "1002"})[:2]
        self.assertEqual(status, 200, payload)
        saved = json.loads(self.paths["address_corrections_path"].read_text(encoding="utf-8"))
        self.assertEqual(set(saved), {"1002", "1003"})
        self.assertTrue(saved["1002"]["needsPrecision"])
        self.assertEqual(saved["1002"]["correctedAddress"], "Calle Inventada 210")
        self.assertEqual(payload["remaining_predictions"], 0)

    def test_reverse_geocode_without_network(self):
        fake = {"reference_address": "Calle Falsa 123", "display_name": "Calle Falsa 123, Resistencia"}
        with mock.patch.object(edit_server, "reverse_geocode", return_value=fake) as patched:
            status, payload = self.post("/api/reverse-geocode", {"lat": -27.45, "lng": -58.98})[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["reference_address"], "Calle Falsa 123")
        patched.assert_called_once_with(-27.45, -58.98)

    def test_reverse_geocode_rejects_out_of_area(self):
        with mock.patch.object(edit_server, "reverse_geocode") as patched:
            status, payload = self.post("/api/reverse-geocode", {"lat": 0, "lng": 0})[:2]
        self.assertGreaterEqual(status, 400)
        patched.assert_not_called()

    def test_retrain_ml_runs_pipeline_and_rebuilds_map(self):
        with mock.patch.object(edit_server, "run_ml_geolocation", return_value={"predicciones": 1}) as patched:
            status, payload = self.post("/api/retrain-ml", {})[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["predicciones"], 1)
        args = patched.call_args[0][0]
        self.assertEqual(args.source_csv, str(self.paths["copy_csv_path"]))
        self.assertTrue(self.paths["ml_map_html_path"].exists())

    def test_check_geolocation_quality_writes_review_files(self):
        fake = {"total": 3, "para_chequear": 0}

        def fake_audit(input_csv, all_csv, suspicious_csv, min_score=35):
            all_csv.write_text(self.paths["copy_csv_path"].read_text(encoding="utf-8"), encoding="utf-8")
            suspicious_csv.write_text("ticket\n", encoding="utf-8")
            return fake

        with mock.patch.object(edit_server, "audit_quality_all", side_effect=fake_audit):
            status, payload = self.post("/api/check-geolocation-quality", {})[:2]
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["para_chequear"], 0)
        summary = self.paths["copy_csv_path"].parent / "resumen_chequeo_geolocalizacion.json"
        self.assertEqual(json.loads(summary.read_text(encoding="utf-8")), fake)


if __name__ == "__main__":
    unittest.main()
