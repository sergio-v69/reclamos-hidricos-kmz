"""Etapa 3: errores funcionales F1 a F6."""

import json
import re
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

from server_fixtures import ServerSandbox, read_csv, row_by_ticket

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import address_correction_geocoder  # noqa: E402
import edit_server  # noqa: E402
import geocode_missing_csv  # noqa: E402
import ml_geolocation  # noqa: E402

BOUNDS = {"lat_min": -27.55, "lat_max": -27.30, "lng_min": -59.10, "lng_max": -58.85}


class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = ServerSandbox().start()
        self.paths = self.sandbox.paths

    def tearDown(self):
        self.sandbox.stop()

    def post(self, path, payload):
        status, body, _ = self.sandbox.post_json(path, payload)
        self.assertEqual(status, 200, body)
        return body


class F1PortTest(SandboxTest):
    def test_one_default_port_everywhere(self):
        self.assertEqual(edit_server.DEFAULT_PORT, 18765)
        self.assertEqual(edit_server.build_parser().parse_args([]).port, 18765)
        launcher = (SRC / "windows_launcher.py").read_text(encoding="utf-8")
        self.assertIn("DEFAULT_PORT = 18765", launcher)

    def test_no_page_posts_to_a_fixed_port(self):
        edit_server.EditHandler.refresh_pages()
        pages = [
            self.paths["copy_html_path"],
            self.paths["normalizer_html_path"],
            self.paths["ml_map_html_path"],
            self.paths["control_map_html_path"],
            self.paths["neighbor_review_html_path"],
        ]
        for page in pages:
            with self.subTest(pagina=page.name):
                html = page.read_text(encoding="utf-8")
                self.assertIsNone(re.search(r'"http://127\.0\.0\.1:\d+/api/', html))
                self.assertNotIn("127.0.0.1:8765", html)


class F2SeparatePagesTest(SandboxTest):
    def test_approving_ml_does_not_overwrite_control_map(self):
        self.post("/api/approve-ml-location", {"ticket": "1002", "lat": -27.46, "lng": -58.97})
        control = self.paths["control_map_html_path"].read_text(encoding="utf-8")
        review = self.paths["ml_map_html_path"].read_text(encoding="utf-8")
        self.assertIn("<title>Control de tickets geolocalizados</title>", control)
        self.assertIn("<title>Control de geolocalizaciones ML</title>", review)
        self.assertNotEqual(self.paths["control_map_html_path"], self.paths["ml_map_html_path"])

    def test_default_paths_are_different_files(self):
        args = edit_server.build_parser().parse_args([])
        self.assertNotEqual(Path(args.ml_map_html).name, Path(args.control_map_html).name)
        self.assertEqual(Path(args.control_map_html).name, "mapa_control_predicciones_ml.html")


class F3AllBasesTest(SandboxTest):
    def coordinates(self, ticket):
        return {
            name: (row_by_ticket(self.paths[key], ticket) or {}).get("lat")
            for name, key in (("copia", "copy_csv_path"), ("original", "csv_path"), ("periodo", "period_csv_path"))
        }

    def test_general_map_updates_period_too(self):
        body = self.post("/api/apply-corrections", {"corrections": [{"ticket": "1002", "lat": -27.41, "lng": -58.91}]})
        self.assertEqual(self.coordinates("1002"), {"copia": "-27.41", "original": "-27.41", "periodo": "-27.41"})
        self.assertEqual(body["period_updated"], 1)

    def test_period_map_updates_original_too(self):
        self.post("/api/apply-period-corrections", {"corrections": [{"ticket": "1002", "lat": -27.42, "lng": -58.92}]})
        self.assertEqual(self.coordinates("1002"), {"copia": "-27.42", "original": "-27.42", "periodo": "-27.42"})

    def test_ml_approval_updates_all_bases(self):
        self.post("/api/approve-ml-location", {"ticket": "1002", "lat": -27.43, "lng": -58.93})
        self.assertEqual(self.coordinates("1002"), {"copia": "-27.43", "original": "-27.43", "periodo": "-27.43"})

    def test_geocoding_corrected_addresses_updates_all_bases(self):
        self.post(
            "/api/geocode-corrected-addresses",
            {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
        )
        self.assertEqual(self.coordinates("1002"), {"copia": "-27.46", "original": "-27.46", "periodo": "-27.46"})

    def test_period_geocoding_updates_all_bases(self):
        self.post(
            "/api/geocode-period-corrected-addresses",
            {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
        )
        self.assertEqual(self.coordinates("1002"), {"copia": "-27.46", "original": "-27.46", "periodo": "-27.46"})

    def test_kmz_of_every_base_is_regenerated(self):
        self.post("/api/apply-corrections", {"corrections": [{"ticket": "1002", "lat": -27.41, "lng": -58.91}]})
        for key in ("copy_kmz_path", "kmz_path", "period_kmz_path"):
            self.assertTrue(self.paths[key].exists(), key)


class F4CallListTest(SandboxTest):
    def test_approved_ticket_leaves_call_list_and_review_page(self):
        edit_server.EditHandler.refresh_pages()
        self.assertEqual([row["ticket"] for row in read_csv(self.paths["call_csv_path"])], ["1003"])
        self.assertIn('"ticket": "1003"', self.paths["neighbor_review_html_path"].read_text(encoding="utf-8"))
        self.post("/api/approve-ml-location", {"ticket": "1003", "lat": -27.44, "lng": -58.95})
        self.assertEqual(read_csv(self.paths["call_csv_path"]), [])
        self.assertNotIn('"ticket": "1003"', self.paths["neighbor_review_html_path"].read_text(encoding="utf-8"))

    def test_marking_a_call_adds_it_to_the_review_page(self):
        self.post("/api/mark-ml-neighbor-call", {"ticket": "1002"})
        self.assertIn("1002", [row["ticket"] for row in read_csv(self.paths["call_csv_path"])])
        self.assertIn('"ticket": "1002"', self.paths["neighbor_review_html_path"].read_text(encoding="utf-8"))


class F5StreetMatchTest(SandboxTest):
    def test_result_on_another_street_is_not_applied(self):
        self.paths["geocode_cache_path"].write_text("{}", encoding="utf-8")
        wrong = [{"lat": -27.46, "lng": -58.97, "display_name": "Avenida Sarmiento, Resistencia", "importance": 0.5}]
        with mock.patch.object(address_correction_geocoder, "geocode_candidates", return_value=wrong), mock.patch.object(
            address_correction_geocoder.time, "sleep"
        ):
            body = self.post(
                "/api/geocode-corrected-addresses",
                {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
            )
        self.assertEqual(body["updated"], 0)
        self.assertEqual(row_by_ticket(self.paths["copy_csv_path"], "1002")["lat"], "")
        reason = row_by_ticket(self.paths["unresolved_csv_path"], "1002")["motivo_pendiente"]
        self.assertIn("otra calle", reason)
        self.assertIn("otra calle", self.paths["normalizer_html_path"].read_text(encoding="utf-8"))

    def test_matching_street_is_applied(self):
        self.paths["geocode_cache_path"].write_text("{}", encoding="utf-8")
        right = [{"lat": -27.46, "lng": -58.97, "display_name": "Calle Inventada, Resistencia", "importance": 0.5}]
        with mock.patch.object(address_correction_geocoder, "geocode_candidates", return_value=right), mock.patch.object(
            address_correction_geocoder.time, "sleep"
        ):
            body = self.post(
                "/api/geocode-corrected-addresses",
                {"corrections": [{"ticket": "1002", "correctedAddress": "Calle Inventada 210"}]},
            )
        self.assertEqual(body["updated"], 1)


class F6TemporaryErrorsTest(unittest.TestCase):
    def test_corrected_address_error_is_not_cached_and_retried(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "cache.json"
            cache = {}
            right = [{"lat": -27.46, "lng": -58.97, "display_name": "Calle Inventada, Resistencia", "importance": 0.5}]
            with mock.patch.object(
                address_correction_geocoder,
                "geocode_candidates",
                side_effect=[RuntimeError("HTTP Error 503: Service Unavailable"), right],
            ), mock.patch.object(address_correction_geocoder.time, "sleep"):
                first, reason = address_correction_geocoder.matched_location("Calle Inventada 210", cache, cache_path, BOUNDS, 0)
                self.assertIsNone(first)
                self.assertIn("temporal", reason)
                self.assertEqual(cache, {})
                second, _ = address_correction_geocoder.matched_location("Calle Inventada 210", cache, cache_path, BOUNDS, 0)
            self.assertEqual(second, {"lat": -27.46, "lng": -58.97})

    def test_missing_csv_geocoder_retries_after_503(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = Namespace(
                no_network=False,
                max_network_queries=0,
                delay=0,
                cache=Path(temp_dir) / "cache.json",
                city="Resistencia",
                province="Chaco",
                country="Argentina",
                max_candidates=1,
            )
            row = {"direccion": "Calle Inventada 210", "descripcion": ""}
            cache = {}
            ok = {"lat": -27.46, "lng": -58.97, "display_name": "Calle Inventada"}
            with mock.patch.object(geocode_missing_csv, "geocode", side_effect=[RuntimeError("HTTP Error 503"), ok]):
                first = geocode_missing_csv.geocode_row(row, args, BOUNDS, cache, {"queries": 0})
                self.assertIsNone(first[0])
                self.assertFalse(any(isinstance(v, dict) and "error" in v for v in cache.values()))
                second = geocode_missing_csv.geocode_row(row, args, BOUNDS, cache, {"queries": 0})
            self.assertEqual(second[:2], (-27.46, -58.97))

    def test_old_error_entries_are_retried(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = Namespace(
                no_network=False,
                max_network_queries=0,
                delay=0,
                cache=Path(temp_dir) / "cache.json",
                city="Resistencia",
                province="Chaco",
                country="Argentina",
                max_candidates=1,
            )
            row = {"direccion": "Calle Inventada 210", "descripcion": ""}
            query = geocode_missing_csv.candidate_queries(row, args)[0]
            cache = {query: {"error": "HTTP Error 429"}}
            ok = {"lat": -27.46, "lng": -58.97, "display_name": "Calle Inventada"}
            with mock.patch.object(geocode_missing_csv, "geocode", return_value=ok):
                result = geocode_missing_csv.geocode_row(row, args, BOUNDS, cache, {"queries": 0})
            self.assertEqual(result[:2], (-27.46, -58.97))

    def test_ml_geocoder_does_not_cache_errors(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = Namespace(
                max_geocode_candidates=1,
                no_geocode_network=False,
                max_geocode_network_queries=None,
                geocode_cache=str(Path(temp_dir) / "cache.json"),
                geocode_delay=0,
            )
            row = {"direccion_corregida": "Calle Inventada 210", "direccion": "", "descripcion": ""}
            cache = {}
            with mock.patch.object(ml_geolocation, "geocode", side_effect=RuntimeError("HTTP Error 503")), mock.patch.object(
                ml_geolocation.time, "sleep"
            ):
                ml_geolocation.geocode_candidates(row, args, BOUNDS, cache, {"queries": 0, "limit_reached": False})
            self.assertFalse(any(isinstance(v, dict) and "error" in v for v in cache.values()))
            saved = json.loads(Path(args.geocode_cache).read_text(encoding="utf-8"))
            self.assertFalse(any(isinstance(v, dict) and "error" in v for v in saved.values()))


if __name__ == "__main__":
    unittest.main()
