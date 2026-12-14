"""Seguridad de las paginas generadas (S5 a S7): un texto de un reclamo no puede ejecutar codigo."""

import csv
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import build_address_normalizer  # noqa: E402
import build_geolocated_control_map  # noqa: E402
import build_interactive_map  # noqa: E402
import build_ml_review_map  # noqa: E402
import build_neighbor_call_review  # noqa: E402
from html_safe import fill_template, json_for_script  # noqa: E402

ATTACK = "</script><script>window.__xss = 1</script>   & <b>"
TICKET_ATTACK = "1001');window.__xss=1;('"
PLACEHOLDER_TEXT = "__STORAGE_KEY__ __APPLY_ENDPOINT__ __DATA__"

FIELDS = [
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
    "lat_sugerida",
    "lng_sugerida",
    "direccion_vecino_principal",
]


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def attack_rows():
    base = {
        "id": "1",
        "fecha": "2026-05-01",
        "estado": "Pendiente",
        "direccion": ATTACK,
        "problema": "Otros",
        "descripcion": ATTACK + " " + PLACEHOLDER_TEXT,
        "lat": "-27.45",
        "lng": "-58.98",
        "fuente": "prueba",
        "lat_sugerida": "-27.45",
        "lng_sugerida": "-58.98",
        "direccion_vecino_principal": ATTACK,
    }
    return [dict(base, ticket=TICKET_ATTACK), dict(base, id="2", ticket="1002", lat="", lng="")]


class GeneratedPagesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.csv = self.root / "datos.csv"
        write_rows(self.csv, attack_rows())

    def tearDown(self):
        self.temp.cleanup()

    def generated_pages(self):
        corrections = self.root / "correcciones.json"
        corrections.write_text(
            json.dumps({"1002": {"ticket": "1002", "correctedAddress": ATTACK, "note": ATTACK, "needsPrecision": True}}),
            encoding="utf-8",
        )
        pages = {}
        out = self.root / "mapa.html"
        build_interactive_map.build_map(self.csv, out)
        pages["mapa"] = (out, build_interactive_map.HTML_TEMPLATE)
        out = self.root / "normalizador.html"
        build_address_normalizer.build_normalizer(
            self.csv, corrections, out, include_geolocated=True, include_precision=True, title=ATTACK, subtitle=ATTACK
        )
        pages["normalizador"] = (out, build_address_normalizer.HTML_TEMPLATE)
        out = self.root / "ml.html"
        build_ml_review_map.build_map(self.csv, out)
        pages["ml"] = (out, build_ml_review_map.HTML_TEMPLATE)
        out = self.root / "control.html"
        build_geolocated_control_map.build_map(self.csv, out)
        pages["control"] = (out, build_geolocated_control_map.HTML_TEMPLATE)
        out = self.root / "vecino.html"
        build_neighbor_call_review.build_review(self.csv, self.csv, out)
        pages["vecino"] = (out, build_neighbor_call_review.HTML_TEMPLATE)
        return pages

    def test_text_from_a_ticket_cannot_close_the_script_tag(self):
        for name, (path, template) in self.generated_pages().items():
            with self.subTest(pagina=name):
                html = path.read_text(encoding="utf-8")
                self.assertNotIn("<script>window.__xss", html)
                self.assertEqual(html.lower().count("</script>"), template.lower().count("</script>"))
                self.assertNotIn(" ", html)
                self.assertNotIn(" ", html)
                self.assertEqual(html.count("<b>"), template.count("<b>"))

    def test_embedded_data_is_unchanged_after_escaping(self):
        pages = self.generated_pages()
        html = pages["mapa"][0].read_text(encoding="utf-8")
        data = json.loads(re.search(r"const TICKETS = (.*?);\n", html).group(1))
        self.assertEqual(data[0]["descripcion"], ATTACK + " " + PLACEHOLDER_TEXT)
        self.assertEqual(data[0]["ticket"], TICKET_ATTACK)

    def test_placeholder_names_inside_data_are_not_replaced(self):
        html = self.generated_pages()["mapa"][0].read_text(encoding="utf-8")
        data = json.loads(re.search(r"const TICKETS = (.*?);\n", html).group(1))
        self.assertIn("__STORAGE_KEY__", data[0]["descripcion"])
        self.assertIn('const STORAGE_KEY = "reclamos_hidricos_location_edits_v1";', html)

    def test_no_inline_event_handlers_with_ticket_text(self):
        for name, (path, _template) in self.generated_pages().items():
            with self.subTest(pagina=name):
                html = path.read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"\son(click|input|change|load|error)=", html, re.I))

    def test_title_is_escaped_in_normalizer(self):
        html = self.generated_pages()["normalizador"][0].read_text(encoding="utf-8")
        self.assertIn("&lt;/script&gt;&lt;script&gt;", html)


class HtmlSafeHelpersTest(unittest.TestCase):
    def test_json_for_script_round_trip(self):
        value = {"texto": ATTACK, "n": 1}
        encoded = json_for_script(value)
        self.assertNotIn("<", encoded)
        self.assertNotIn(">", encoded)
        self.assertEqual(json.loads(encoded), value)

    def test_fill_template_single_pass(self):
        result = fill_template("a=__A__ b=__B__", {"A": "__B__", "B": "x"})
        self.assertEqual(result, "a=__B__ b=x")

    def test_fill_template_rejects_unknown_marker(self):
        with self.assertRaises(KeyError):
            fill_template("a=__A__", {"A": "1", "C": "2"})


if __name__ == "__main__":
    unittest.main()
