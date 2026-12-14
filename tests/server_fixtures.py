"""Datos de prueba sintéticos y un servidor de edición aislado para las pruebas.

Ningún dato de esta carpeta proviene de la base real: los tickets, direcciones y
coordenadas son inventados. Cada prueba trabaja en una carpeta temporal propia.
"""

import csv
import http.client
import json
import logging
import sys
import tempfile
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import edit_server  # noqa: E402
from edit_server import EditHandler  # noqa: E402

FIELDS = ["id", "ticket", "fecha", "estado", "direccion", "problema", "descripcion", "lat", "lng", "fuente"]

ROWS = [
    {
        "id": "1",
        "ticket": "1001",
        "fecha": "2026-05-02",
        "estado": "Pendiente",
        "direccion": "Calle Prueba 100",
        "problema": "Desborde",
        "descripcion": "Agua en la vereda",
        "lat": "-27.45",
        "lng": "-58.98",
        "fuente": "Nominatim",
    },
    {
        "id": "2",
        "ticket": "1002",
        "fecha": "2026-05-03",
        "estado": "Pendiente",
        "direccion": "Calle Inventada 200",
        "problema": "Desborde",
        "descripcion": "Agua acumulada en la esquina",
        "lat": "",
        "lng": "",
        "fuente": "",
    },
    {
        "id": "3",
        "ticket": "1003",
        "fecha": "2026-04-10",
        "estado": "Resuelto",
        "direccion": "Barrio Ficticio Mz 1",
        "problema": "Otros",
        "descripcion": "Canal tapado",
        "lat": "",
        "lng": "",
        "fuente": "",
    },
]

PERIOD_TICKETS = {"1001", "1002"}

ML_FIELDS = [
    "ticket",
    "fecha",
    "estado",
    "direccion",
    "problema",
    "descripcion",
    "lat_sugerida",
    "lng_sugerida",
    "confianza",
    "ticket_vecino_principal",
    "direccion_vecino_principal",
]

INITIAL_CORRECTIONS = {
    "1002": {
        "ticket": "1002",
        "id": "2",
        "correctedAddress": "Calle Inventada 210",
        "note": "corregida a mano",
        "needsPrecision": False,
        "updatedAt": "2026-06-01T00:00:00Z",
    },
    "1003": {
        "ticket": "1003",
        "id": "3",
        "correctedAddress": "",
        "note": "Requiere llamada al vecino para precisar ubicacion.",
        "needsPrecision": True,
        "updatedAt": "2026-06-01T00:00:00Z",
    },
}

GEOCODED = {"lat": -27.46, "lng": -58.97, "display_name": "Calle Inventada, Resistencia"}


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def row_by_ticket(path, ticket):
    for row in read_csv(path):
        if row.get("ticket") == ticket:
            return row
    return None


class ServerSandbox:
    """Crea los archivos de datos en una carpeta temporal y levanta el servidor en un puerto libre."""

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.outputs = self.root / "outputs"
        self.work = self.root / "work"
        self.ml_dir = self.outputs / "ml"
        self.outputs.mkdir()
        self.work.mkdir()
        self.ml_dir.mkdir()
        self.paths = {
            "csv_path": self.outputs / "reclamos.csv",
            "kmz_path": self.outputs / "reclamos.kmz",
            "html_path": self.outputs / "mapa.html",
            "copy_csv_path": self.outputs / "reclamos_copia.csv",
            "copy_kmz_path": self.outputs / "reclamos_copia.kmz",
            "copy_html_path": self.outputs / "mapa_copia.html",
            "unresolved_csv_path": self.outputs / "sin_ubicacion.csv",
            "call_csv_path": self.outputs / "llamar_vecino.csv",
            "address_corrections_path": self.outputs / "direcciones_corregidas.json",
            "normalizer_html_path": self.outputs / "normalizador.html",
            "geocode_cache_path": self.work / "geocode_cache.json",
            "ml_predictions_path": self.ml_dir / "predicciones.csv",
            "ml_map_html_path": self.ml_dir / "mapa_ml.html",
            "control_map_html_path": self.ml_dir / "mapa_control.html",
            "neighbor_review_html_path": self.outputs / "revision_llamar_vecino.html",
            "neighbor_predictions_path": self.ml_dir / "reintento_llamar_vecino.csv",
            "ml_approvals_path": self.ml_dir / "aprobadas.csv",
            "ml_output_dir": self.ml_dir,
            "period_csv_path": self.outputs / "periodo.csv",
            "period_kmz_path": self.outputs / "periodo.kmz",
            "period_html_path": self.outputs / "mapa_periodo.html",
            "period_unresolved_csv_path": self.outputs / "periodo_sin_ubicacion.csv",
            "period_corrections_path": self.outputs / "periodo_correcciones.json",
            "period_normalizer_html_path": self.outputs / "normalizador_periodo.html",
            "period_call_csv_path": self.outputs / "periodo_llamar.csv",
        }
        self._write_fixtures()
        self._saved = {}
        self.server = None
        self.thread = None

    def _write_fixtures(self):
        p = self.paths
        write_csv(p["csv_path"], FIELDS, ROWS)
        write_csv(p["copy_csv_path"], FIELDS, ROWS)
        write_csv(p["period_csv_path"], FIELDS, [row for row in ROWS if row["ticket"] in PERIOD_TICKETS])
        write_csv(p["unresolved_csv_path"], FIELDS, [row for row in ROWS if not row["lat"]])
        write_csv(
            p["ml_predictions_path"],
            ML_FIELDS,
            [
                {
                    "ticket": "1002",
                    "fecha": "2026-05-03",
                    "estado": "Pendiente",
                    "direccion": "Calle Inventada 200",
                    "problema": "Desborde",
                    "descripcion": "Agua acumulada en la esquina",
                    "lat_sugerida": "-27.46",
                    "lng_sugerida": "-58.97",
                    "confianza": "alta",
                    "ticket_vecino_principal": "1001",
                    "direccion_vecino_principal": "Calle Prueba 100",
                }
            ],
        )
        p["address_corrections_path"].write_text(
            json.dumps(INITIAL_CORRECTIONS, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        query = "Calle Inventada 210, Resistencia, Chaco, Argentina"
        cache = {
            query: dict(GEOCODED),
            "test-v2::Calle Inventada 210, Resistencia, Chaco, Argentina": {
                "best": dict(GEOCODED, match_score=1.0),
                "candidates": [dict(GEOCODED)],
            },
        }
        p["geocode_cache_path"].write_text(json.dumps(cache), encoding="utf-8")

    def start(self):
        for name, value in self.paths.items():
            self._saved[name] = getattr(EditHandler, name, None)
            setattr(EditHandler, name, value)
        handler = partial(EditHandler, directory=str(self.outputs))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        self._prepare_server()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def _prepare_server(self):
        prepare = getattr(edit_server, "prepare_server", None)
        if prepare:
            prepare(self.server, backup_root=self.outputs / "respaldos", log_dir=self.root / "logs")

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        for name, value in self._saved.items():
            setattr(EditHandler, name, value)
        configure_backups = getattr(sys.modules.get("safe_io"), "configure_backups", None)
        if configure_backups:
            configure_backups(None)
        for logger in (logging.getLogger(), logging.getLogger("cambios")):
            for handler in list(logger.handlers):
                filename = getattr(handler, "baseFilename", "")
                if filename and Path(filename).resolve().is_relative_to(self.root.resolve()):
                    logger.removeHandler(handler)
                    handler.close()
        self.temp.cleanup()

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"

    def token(self):
        return getattr(EditHandler, "api_token", None) or ""

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            data = response.read()
            return response.status, dict(response.getheaders()), data
        finally:
            connection.close()

    def post_json(self, path, payload, extra_headers=None, raw_body=None):
        """POST como lo hace el navegador desde una página servida por el propio servidor."""
        headers = {
            "Content-Type": "application/json",
            "Origin": self.origin,
            "Host": f"127.0.0.1:{self.port}",
        }
        token = self.token()
        if token:
            headers["X-Token"] = token
        headers.update(extra_headers or {})
        headers = {key: value for key, value in headers.items() if value is not None}
        body = raw_body if raw_body is not None else json.dumps(payload).encode("utf-8")
        status, response_headers, data = self.request("POST", path, body, headers)
        try:
            parsed = json.loads(data.decode("utf-8")) if data else {}
        except ValueError:
            parsed = {"raw": data.decode("utf-8", "replace")}
        return status, parsed, response_headers

    def snapshot(self):
        return {name: path.read_bytes() for name, path in self.paths.items() if path.is_file()}


