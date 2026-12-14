"""Proteccion de las correcciones de direccion (C1 a C3 y C6)."""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from server_fixtures import ServerSandbox

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import edit_server  # noqa: E402
from address_correction_geocoder import save_address_corrections  # noqa: E402
from build_address_normalizer import build_normalizer  # noqa: E402

EXISTING = {
    "1": {"ticket": "1", "id": "", "correctedAddress": "Calle A 100", "note": "", "needsPrecision": False, "updatedAt": ""},
    "2": {"ticket": "2", "id": "", "correctedAddress": "Calle B 200", "note": "", "needsPrecision": False, "updatedAt": ""},
}


class SaveAddressCorrectionsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "correcciones.json"
        self.path.write_text(json.dumps(EXISTING), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def saved(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_saving_one_ticket_keeps_the_others(self):
        result = save_address_corrections(self.path, [{"ticket": "3", "correctedAddress": "Calle C 300"}])
        self.assertEqual(set(self.saved()), {"1", "2", "3"})
        self.assertEqual(result["saved"], 1)
        self.assertEqual(result["total"], 3)

    def test_update_replaces_only_that_ticket(self):
        save_address_corrections(self.path, [{"ticket": "2", "correctedAddress": "Calle B 250"}])
        data = self.saved()
        self.assertEqual(data["2"]["correctedAddress"], "Calle B 250")
        self.assertEqual(data["1"]["correctedAddress"], "Calle A 100")

    def test_empty_send_is_rejected_and_file_untouched(self):
        before = self.path.read_bytes()
        for empty in ([], None, [{"ticket": "9"}]):
            with self.subTest(payload=empty), self.assertRaises(ValueError):
                save_address_corrections(self.path, empty)
        self.assertEqual(self.path.read_bytes(), before)

    def test_empty_send_allowed_when_only_geocoding(self):
        result = save_address_corrections(self.path, [], allow_empty=True)
        self.assertEqual(result["saved"], 0)
        self.assertEqual(set(self.saved()), {"1", "2"})

    def test_delete_needs_explicit_flag(self):
        result = save_address_corrections(self.path, [{"ticket": "1", "delete": True}])
        self.assertEqual(set(self.saved()), {"2"})
        self.assertEqual(result["deleted"], 1)

    def test_not_a_list_is_rejected(self):
        with self.assertRaises(ValueError):
            save_address_corrections(self.path, {"ticket": "1"})


class AddressCorrectionEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = ServerSandbox().start()
        self.general = self.sandbox.paths["address_corrections_path"]
        self.period = self.sandbox.paths["period_corrections_path"]

    def tearDown(self):
        self.sandbox.stop()

    def test_empty_post_cannot_wipe_corrections(self):
        before = self.general.read_bytes()
        for payload in ({}, {"corrections": []}):
            with self.subTest(payload=payload):
                status, body, _ = self.sandbox.post_json("/api/address-corrections", payload)
                self.assertEqual(status, 400)
                self.assertFalse(body["ok"])
        self.assertEqual(self.general.read_bytes(), before)

    def test_period_call_does_not_touch_general_file(self):
        # Antes, "Llamar al vecino" del normalizador de mayo escribia en el archivo general.
        before = self.general.read_bytes()
        status, body, _ = self.sandbox.post_json(
            "/api/period-address-corrections",
            {"corrections": [{"ticket": "1002", "needsPrecision": True, "note": "llamar"}]},
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(self.general.read_bytes(), before)
        self.assertTrue(json.loads(self.period.read_text(encoding="utf-8"))["1002"]["needsPrecision"])

    def test_one_ticket_post_keeps_the_rest(self):
        status, body, _ = self.sandbox.post_json(
            "/api/address-corrections", {"corrections": [{"ticket": "1001", "needsPrecision": True}]}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(set(json.loads(self.general.read_text(encoding="utf-8"))), {"1001", "1002", "1003"})

    def test_writes_are_serialized(self):
        active = []
        peak = []
        lock = threading.Lock()
        original = edit_server.apply_corrections

        def slow_apply(*args, **kwargs):
            with lock:
                active.append(1)
                peak.append(len(active))
            time.sleep(0.3)
            try:
                return original(*args, **kwargs)
            finally:
                with lock:
                    active.pop()

        payload = {"corrections": [{"ticket": "1002", "lat": -27.46, "lng": -58.97}]}
        results = []
        with mock.patch.object(edit_server, "apply_corrections", side_effect=slow_apply):
            threads = [
                threading.Thread(target=lambda: results.append(self.sandbox.post_json("/api/apply-corrections", payload)[0]))
                for _ in range(3)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(results, [200, 200, 200])
        self.assertEqual(max(peak), 1)

    def test_changes_are_logged(self):
        self.sandbox.post_json("/api/address-corrections", {"corrections": [{"ticket": "1001", "note": "x"}]})
        for handler in edit_server.change_log.handlers:
            handler.flush()
        log = (self.sandbox.root / "logs" / "cambios.log").read_text(encoding="utf-8")
        self.assertIn("/api/address-corrections estado=200 tickets=1001", log)


class NormalizerPageTest(unittest.TestCase):
    def build(self, **options):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "datos.csv").write_text("id,ticket,direccion,lat,lng\n1,1001,Calle,,\n", encoding="utf-8")
            (root / "c.json").write_text("{}", encoding="utf-8")
            build_normalizer(root / "datos.csv", root / "c.json", root / "n.html", **options)
            return (root / "n.html").read_text(encoding="utf-8")

    def test_call_button_uses_the_page_endpoint_and_sends_one_ticket(self):
        html = self.build(address_endpoint="/api/period-address-corrections")
        self.assertIn('const ADDRESS_ENDPOINT = "/api/period-address-corrections";', html)
        self.assertIn("apiUrl(ADDRESS_ENDPOINT)", html)
        self.assertNotIn('apiUrl("/api/address-corrections")', html)
        self.assertIn("JSON.stringify({ corrections: [corrections[currentKey]] })", html)

    def test_server_data_wins_over_local_draft(self):
        html = self.build()
        self.assertIn("return { ...stored, ...INITIAL_CORRECTIONS };", html)
        self.assertIn("discardedDrafts", html)

    def test_no_hidden_forms(self):
        html = self.build()
        self.assertNotIn("<form", html)


if __name__ == "__main__":
    unittest.main()
