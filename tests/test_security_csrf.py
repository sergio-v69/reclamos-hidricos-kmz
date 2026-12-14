"""Seguridad del servidor (S1 a S4 y S8): solo la propia pagina, servida por el servidor, puede escribir."""

import json
import unittest
from unittest import mock

from server_fixtures import ServerSandbox

import edit_server

CORRECTION = {"corrections": [{"ticket": "1002", "lat": -27.46, "lng": -58.97}]}


class CsrfProtectionTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = ServerSandbox().start()
        self.copy_csv = self.sandbox.paths["copy_csv_path"]
        self.before = self.sandbox.snapshot()

    def tearDown(self):
        self.sandbox.stop()

    def assert_nothing_written(self):
        self.assertEqual(self.sandbox.snapshot(), self.before)

    def test_page_from_other_site_is_rejected(self):
        status, payload, _ = self.sandbox.post_json(
            "/api/apply-corrections", CORRECTION, {"Origin": "https://sitio-malicioso.example"}
        )
        self.assertEqual(status, 403)
        self.assertFalse(payload["ok"])
        self.assert_nothing_written()

    def test_file_opened_outside_server_is_rejected(self):
        status, _payload, _ = self.sandbox.post_json("/api/apply-corrections", CORRECTION, {"Origin": "null"})
        self.assertEqual(status, 403)
        self.assert_nothing_written()

    def test_foreign_host_header_is_rejected(self):
        # Defensa contra "DNS rebinding": un dominio ajeno que apunta a 127.0.0.1.
        status, _payload, _ = self.sandbox.post_json(
            "/api/apply-corrections",
            CORRECTION,
            {"Host": f"atacante.example:{self.sandbox.port}", "Origin": f"http://atacante.example:{self.sandbox.port}"},
        )
        self.assertEqual(status, 403)
        status, _headers, _body = self.sandbox.request(
            "GET", "/reclamos_copia.csv", headers={"Host": f"atacante.example:{self.sandbox.port}"}
        )
        self.assertEqual(status, 403)
        self.assert_nothing_written()

    def test_simple_form_posts_are_rejected(self):
        # Un <form> de otra pagina solo puede mandar estos tipos sin permiso previo del navegador.
        form_body = "corrections=" + json.dumps(CORRECTION["corrections"])
        for content_type in ("application/x-www-form-urlencoded", "text/plain", "multipart/form-data; boundary=x"):
            with self.subTest(content_type=content_type):
                status, _payload, _ = self.sandbox.post_json(
                    "/api/apply-corrections",
                    None,
                    {"Content-Type": content_type, "Origin": None},
                    raw_body=form_body.encode("utf-8"),
                )
                self.assertEqual(status, 415)
        self.assert_nothing_written()

    def test_missing_or_wrong_token_is_rejected(self):
        for token in (None, "", "token-inventado"):
            with self.subTest(token=token):
                status, payload, _ = self.sandbox.post_json("/api/apply-corrections", CORRECTION, {"X-Token": token})
                self.assertEqual(status, 403)
                self.assertIn("Recargue la pagina", payload["error"])
        self.assert_nothing_written()

    def test_token_changes_on_every_start(self):
        first = self.sandbox.token()
        edit_server.prepare_server(self.sandbox.server)
        self.assertTrue(first)
        self.assertNotEqual(first, self.sandbox.token())

    def test_valid_request_from_own_page_still_works(self):
        status, payload, _ = self.sandbox.post_json("/api/apply-corrections", CORRECTION)
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"])

    def test_no_cors_headers_and_no_preflight(self):
        _status, _payload, headers = self.sandbox.post_json("/api/apply-corrections", CORRECTION)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        status, headers, _body = self.sandbox.request(
            "OPTIONS",
            "/api/apply-corrections",
            headers={"Origin": "https://sitio-malicioso.example", "Access-Control-Request-Method": "POST"},
        )
        self.assertNotEqual(status, 204)
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_served_pages_carry_the_session_token(self):
        (self.sandbox.outputs / "pagina.html").write_text("<html><head><title>x</title></head></html>", encoding="utf-8")
        status, headers, body = self.sandbox.request("GET", "/pagina.html", headers={"Host": f"127.0.0.1:{self.sandbox.port}"})
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn(f'<meta name="api-token" content="{self.sandbox.token()}">', html)
        self.assertIn("X-Token", html)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        page = (self.sandbox.outputs / "pagina.html").read_text(encoding="utf-8")
        self.assertNotIn("api-token", page, "el token no se guarda en el archivo")


class RequestLimitsTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = ServerSandbox().start()

    def tearDown(self):
        self.sandbox.stop()

    def test_body_over_5mb_is_rejected_without_reading_it(self):
        status, payload, _ = self.sandbox.post_json(
            "/api/apply-corrections", None, {"Content-Length": str(6 * 1024 * 1024)}, raw_body=b"{}"
        )
        self.assertEqual(status, 413)
        self.assertFalse(payload["ok"])

    def test_invalid_json_is_400(self):
        status, payload, _ = self.sandbox.post_json("/api/apply-corrections", None, raw_body=b"{no es json")
        self.assertEqual(status, 400)
        self.assertIn("JSON", payload["error"])

    def test_socket_timeout_is_set(self):
        self.assertEqual(edit_server.EditHandler.timeout, 30)

    def test_unexpected_errors_are_generic_and_logged(self):
        secret = "C:/ruta/interna/secreta.csv"
        with mock.patch.object(edit_server, "apply_corrections", side_effect=RuntimeError(secret)):
            status, payload, _ = self.sandbox.post_json("/api/apply-corrections", CORRECTION)
        self.assertEqual(status, 500)
        self.assertNotIn(secret, json.dumps(payload))
        self.assertIn("logs/servidor.log", payload["error"])
        for handler in __import__("logging").getLogger().handlers:
            if hasattr(handler, "flush"):
                handler.flush()
        log_text = (self.sandbox.root / "logs" / "servidor.log").read_text(encoding="utf-8")
        self.assertIn(secret, log_text)

    def test_file_open_in_excel_gives_clear_message(self):
        with mock.patch.object(edit_server, "apply_corrections", side_effect=PermissionError("bloqueado")):
            status, payload, _ = self.sandbox.post_json("/api/apply-corrections", CORRECTION)
        self.assertEqual(status, 409)
        self.assertIn("Excel", payload["error"])


if __name__ == "__main__":
    unittest.main()
