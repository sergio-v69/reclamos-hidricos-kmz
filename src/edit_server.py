import argparse
import csv
from argparse import Namespace
from functools import partial
import hmac
import json
import logging
import logging.handlers
import os
import secrets
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from address_correction_geocoder import (
    geocode_corrected_addresses,
    load_address_corrections,
    refresh_needs_call_csv,
    save_address_corrections,
    test_geocode_address,
    write_needs_call_csv,
    write_unresolved,
)
from apply_location_corrections import apply_corrections, generate_kmz, validate_corrections
from build_address_normalizer import build_normalizer
from build_geolocated_control_map import build_map as build_control_map
from build_interactive_map import build_map
from build_ml_review_map import build_map as build_ml_review_map
from build_neighbor_call_review import build_review as build_neighbor_review
from audit_geolocation_quality import audit_quality_all
from ml_location_approval import (
    append_approval,
    mark_for_neighbor_call,
    remove_prediction,
    reverse_geocode,
)
from ml_geolocation import run as run_ml_geolocation
from safe_io import atomic_write_text, configure_backups


MAX_BODY_BYTES = 5 * 1024 * 1024
SOCKET_TIMEOUT_SECONDS = 30
GENERIC_ERROR = "Error interno del servidor. El detalle quedo registrado en logs/servidor.log."
FILE_IN_USE_ERROR = (
    "No se pudo escribir un archivo porque esta abierto en otro programa (por ejemplo Excel). "
    "Cierrelo y vuelva a intentar."
)
TOKEN_HEADER = "X-Token"
# Mismo puerto que usan "Iniciar servidor.bat" y el lanzador de Windows.
DEFAULT_PORT = 18765
WRITE_LOCK_TIMEOUT_SECONDS = 120
BUSY_ERROR = "El servidor esta terminando otra operacion. Espere unos segundos y vuelva a intentar."
# Un solo pedido de escritura a la vez: evita que dos guardados simultaneos se pisen.
WRITE_LOCK = threading.Lock()
READ_ONLY_ENDPOINTS = {"/api/test-geocode", "/api/reverse-geocode"}
change_log = logging.getLogger("cambios")

# Se inserta en cada pagina HTML que sirve el servidor. Agrega el token de la sesion a los
# pedidos fetch y XMLHttpRequest que la pagina hace a /api/ en el mismo servidor.
TOKEN_SCRIPT = """<meta name="api-token" content="{token}">
<script>
(function () {{
  var token = "{token}";
  function needsToken(url) {{
    try {{
      var parsed = new URL(url, window.location.href);
      return parsed.origin === window.location.origin && parsed.pathname.indexOf("/api/") === 0;
    }} catch (error) {{
      return false;
    }}
  }}
  if (window.fetch) {{
    var originalFetch = window.fetch;
    window.fetch = function (input, init) {{
      var url = typeof input === "string" ? input : (input && input.url) || "";
      if (needsToken(url)) {{
        init = init || {{}};
        var headers = new Headers(init.headers || (typeof input === "string" ? undefined : input.headers));
        headers.set("{header}", token);
        init.headers = headers;
      }}
      return originalFetch.call(this, input, init);
    }};
  }}
  var originalOpen = XMLHttpRequest.prototype.open;
  var originalSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) {{
    this._apiNeedsToken = needsToken(url);
    return originalOpen.apply(this, arguments);
  }};
  XMLHttpRequest.prototype.send = function () {{
    if (this._apiNeedsToken) this.setRequestHeader("{header}", token);
    return originalSend.apply(this, arguments);
  }};
}})();
</script>
"""


class RequestRejected(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class EditHandler(SimpleHTTPRequestHandler):
    timeout = SOCKET_TIMEOUT_SECONDS
    api_token = None
    csv_path = None
    kmz_path = None
    html_path = None
    copy_csv_path = None
    copy_kmz_path = None
    copy_html_path = None
    unresolved_csv_path = None
    call_csv_path = None
    address_corrections_path = None
    normalizer_html_path = None
    geocode_cache_path = None
    ml_predictions_path = None
    ml_map_html_path = None
    control_map_html_path = None
    neighbor_review_html_path = None
    neighbor_predictions_path = None
    ml_approvals_path = None
    ml_output_dir = None
    period_csv_path = None
    period_kmz_path = None
    period_html_path = None
    period_unresolved_csv_path = None
    period_corrections_path = None
    period_normalizer_html_path = None
    period_call_csv_path = None

    def log_message(self, message_format, *args):
        logging.info(
            "%s - %s",
            self.client_address[0],
            message_format % args,
        )

    API_ROUTES = {
        "/api/apply-corrections": "handle_apply_corrections",
        "/api/apply-period-corrections": "handle_apply_period_corrections",
        "/api/period-address-corrections": "handle_period_address_corrections",
        "/api/geocode-period-corrected-addresses": "handle_geocode_period_corrected_addresses",
        "/api/address-corrections": "handle_address_corrections",
        "/api/geocode-corrected-addresses": "handle_geocode_corrected_addresses",
        "/api/test-geocode": "handle_test_geocode",
        "/api/approve-ml-location": "handle_approve_ml_location",
        "/api/mark-ml-neighbor-call": "handle_mark_ml_neighbor_call",
        "/api/reverse-geocode": "handle_reverse_geocode",
        "/api/retrain-ml": "handle_retrain_ml",
        "/api/check-geolocation-quality": "handle_check_geolocation_quality",
    }

    def allowed_hosts(self):
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def check_host(self):
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in self.allowed_hosts():
            raise RequestRejected(403, "Acceso no permitido: abra la pagina desde http://127.0.0.1 en esta PC.")

    def check_api_request(self):
        self.check_host()
        origin = self.headers.get("Origin")
        if origin is not None and origin.strip().lower() not in {f"http://{host}" for host in self.allowed_hosts()}:
            raise RequestRejected(403, "Pedido rechazado: viene de otra pagina o de un archivo abierto fuera del servidor.")
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise RequestRejected(415, "El servidor solo acepta pedidos en formato JSON.")
        expected = self.api_token or ""
        received = self.headers.get(TOKEN_HEADER) or ""
        if not expected or not hmac.compare_digest(received.encode("utf-8"), expected.encode("utf-8")):
            raise RequestRejected(
                403,
                "La sesion de la pagina vencio o no es valida. Recargue la pagina (F5) y vuelva a intentar.",
            )

    def do_GET(self):
        try:
            self.check_host()
        except RequestRejected as exc:
            self.send_error(exc.status, exc.message)
            return
        if self.serve_html_with_token():
            return
        super().do_GET()

    def do_HEAD(self):
        try:
            self.check_host()
        except RequestRejected as exc:
            self.send_error(exc.status, exc.message)
            return
        super().do_HEAD()

    def serve_html_with_token(self):
        path = unquote(urlsplit(self.path).path)
        local = Path(self.translate_path(path))
        if local.is_dir():
            local = local / "index.html"
        if local.suffix.lower() not in {".html", ".htm"} or not local.is_file():
            return False
        text = local.read_text(encoding="utf-8", errors="replace")
        body = inject_token(text, self.api_token or "").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_POST(self):
        handler_name = self.API_ROUTES.get(urlsplit(self.path).path)
        try:
            if handler_name is None:
                self.check_host()
                raise RequestRejected(404, "No encontrado")
            self.check_api_request()
            self._payload = self.read_body()
        except RequestRejected as exc:
            self.discard_body()
            self.send_json({"ok": False, "error": exc.message}, status=exc.status)
            return
        if not WRITE_LOCK.acquire(timeout=WRITE_LOCK_TIMEOUT_SECONDS):
            self.send_json({"ok": False, "error": BUSY_ERROR}, status=503)
            return
        try:
            getattr(self, handler_name)()
        finally:
            WRITE_LOCK.release()
        self.log_change()

    def log_change(self):
        endpoint = urlsplit(self.path).path
        if endpoint in READ_ONLY_ENDPOINTS:
            return
        payload = self._payload if isinstance(self._payload, dict) else {}
        tickets = []
        if payload.get("ticket"):
            tickets.append(str(payload.get("ticket")))
        corrections = payload.get("corrections")
        if isinstance(corrections, list):
            for item in corrections:
                if isinstance(item, dict):
                    key = str(item.get("ticket") or item.get("id") or "").strip()
                    if item.get("delete") is True:
                        key = f"{key}(borrar)"
                    tickets.append(key)
        shown = ",".join(tickets[:50]) + (f",... ({len(tickets)} en total)" if len(tickets) > 50 else "")
        change_log.info(
            "%s estado=%s tickets=%s",
            endpoint,
            getattr(self, "_last_status", "?"),
            shown or "-",
        )

    def discard_body(self):
        self.close_connection = True

    def read_body(self):
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise RequestRejected(411, "Falta el largo del pedido (Content-Length).")
        try:
            length = int(raw_length)
        except ValueError:
            raise RequestRejected(400, "Largo del pedido invalido.") from None
        if length < 0:
            raise RequestRejected(400, "Largo del pedido invalido.")
        if length > MAX_BODY_BYTES:
            raise RequestRejected(413, "El pedido es demasiado grande (maximo 5 MB).")
        body = self.rfile.read(length) if length else b""
        if not body.strip():
            return {}
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RequestRejected(400, "El pedido no es JSON valido.") from None
        if not isinstance(payload, dict):
            raise RequestRejected(400, "El pedido debe ser un objeto JSON.")
        return payload

    def read_payload(self):
        return self._payload

    def send_error_json(self, exc):
        if isinstance(exc, PermissionError):
            logging.warning("Archivo en uso en %s: %s", self.path, exc)
            self.send_json({"ok": False, "error": FILE_IN_USE_ERROR}, status=409)
            return
        if isinstance(exc, (ValueError, KeyError)) and not isinstance(exc, OSError):
            logging.info("Pedido rechazado en %s: %s", self.path, exc)
            message = str(exc) if isinstance(exc, ValueError) else f"Falta el dato {exc}."
            self.send_json({"ok": False, "error": message}, status=400)
            return
        logging.error("Error en %s", self.path, exc_info=(type(exc), exc, exc.__traceback__))
        self.send_json({"ok": False, "error": GENERIC_ERROR}, status=500)

    # ---- Correcciones de ubicacion: una sola via para las tres bases (F3) y paginas derivadas (F2, F4)

    @classmethod
    def location_targets(cls):
        """Bases donde vive cada ticket: la copia (base de trabajo), la original y la del periodo."""
        targets = [("copia", cls.copy_csv_path, cls.copy_kmz_path)]
        if cls.csv_path and cls.csv_path.exists():
            targets.append(("original", cls.csv_path, cls.kmz_path))
        if cls.period_csv_path and cls.period_csv_path.exists():
            targets.append(("periodo", cls.period_csv_path, cls.period_kmz_path))
        return targets

    @classmethod
    def apply_location_everywhere(cls, corrections, skip=()):
        """Aplica las mismas coordenadas en todas las bases. Valida todo antes de escribir."""
        validate_corrections(corrections)
        updated = {}
        for name, csv_path, kmz_path in cls.location_targets():
            if name in skip:
                continue
            updated[name] = apply_corrections(csv_path, kmz_path, corrections)["updated"]
        return updated

    @classmethod
    def newly_located_corrections(cls, before_rows, csv_path, note):
        missing_before = {ticket_key(row) for row in before_rows if not row.get("lat") or not row.get("lng")}
        corrections = []
        for row in read_rows(csv_path):
            key = ticket_key(row)
            if key in missing_before and row.get("lat") and row.get("lng"):
                corrections.append(
                    {
                        "ticket": key,
                        "id": row.get("id"),
                        "lat": row.get("lat"),
                        "lng": row.get("lng"),
                        "direccion_corregida": row.get("direccion_corregida", ""),
                        "nota_correccion": row.get("nota_correccion", "") or note,
                    }
                )
        return corrections

    @classmethod
    def refresh_pages(cls):
        """Regenera mapas, listas y paginas que dependen de las bases despues de un cambio."""
        if cls.csv_path and cls.csv_path.exists():
            build_map(cls.csv_path, cls.html_path, cls.call_csv_path)
        rows = read_rows(cls.copy_csv_path)
        corrections = load_address_corrections(cls.address_corrections_path)
        write_needs_call_csv(rows, cls.call_csv_path, corrections)
        unresolved = write_unresolved(rows, cls.unresolved_csv_path, corrections)
        build_map(cls.copy_csv_path, cls.copy_html_path, cls.call_csv_path)
        build_normalizer(cls.unresolved_csv_path, cls.address_corrections_path, cls.normalizer_html_path)
        if cls.period_csv_path and cls.period_csv_path.exists():
            period_rows = read_rows(cls.period_csv_path)
            period_corrections = load_address_corrections(cls.period_corrections_path)
            write_unresolved(period_rows, cls.period_unresolved_csv_path, period_corrections)
            write_needs_call_csv(period_rows, cls.period_call_csv_path, period_corrections)
            cls.build_period_map()
            cls.build_period_normalizer()
        if cls.control_map_html_path:
            build_control_map(cls.copy_csv_path, cls.control_map_html_path)
        if cls.ml_predictions_path and cls.ml_predictions_path.exists() and cls.ml_map_html_path:
            build_ml_review_map(cls.ml_predictions_path, cls.ml_map_html_path)
        if cls.neighbor_review_html_path:
            predictions = cls.neighbor_predictions_path
            if not predictions or not predictions.exists():
                predictions = cls.ml_predictions_path
            build_neighbor_review(cls.call_csv_path, predictions, cls.neighbor_review_html_path)
        return {"unresolved": unresolved}

    @classmethod
    def build_period_map(cls):
        build_map(
            cls.period_csv_path,
            cls.period_html_path,
            None,
            "/api/apply-period-corrections",
            "reclamos_hidricos_location_edits_desde_2026_05_01_v1",
            "/normalizador_desde_2026-05-01.html",
        )

    def handle_apply_corrections(self):
        try:
            payload = self.read_payload()
            corrections = payload.get("corrections", [])
            if not isinstance(corrections, list) or not corrections:
                raise ValueError("No llego ninguna correccion para guardar.")
            updated = self.apply_location_everywhere(corrections)
            if max(updated.values()) == 0:
                raise ValueError(
                    "No se encontro ningun ticket para actualizar. Recargue el mapa y vuelva a intentar."
                )
            refresh = self.refresh_pages()
            self.send_json(
                {
                    "ok": True,
                    "updated": max(updated.get("copia", 0), updated.get("original", 0)),
                    "copy_updated": updated.get("copia", 0),
                    "original_updated": updated.get("original", 0),
                    "period_updated": updated.get("periodo", 0),
                    **refresh,
                }
            )
        except Exception as exc:
            self.send_error_json(exc)

    def handle_apply_period_corrections(self):
        try:
            payload = self.read_payload()
            corrections = payload.get("corrections", [])
            if not isinstance(corrections, list) or not corrections:
                raise ValueError("No llego ninguna correccion para guardar.")
            updated = self.apply_location_everywhere(corrections)
            if updated.get("periodo", 0) == 0:
                raise ValueError(
                    "No se encontro ningun ticket del periodo para actualizar. Recargue el mapa."
                )
            refresh = self.refresh_pages()
            self.send_json(
                {
                    "ok": True,
                    "updated": updated.get("periodo", 0),
                    "master_updated": updated.get("copia", 0),
                    "original_updated": updated.get("original", 0),
                    **refresh,
                }
            )
        except Exception as exc:
            self.send_error_json(exc)

    @classmethod
    def build_period_normalizer(cls):
        build_normalizer(
            cls.period_csv_path,
            cls.period_corrections_path,
            cls.period_normalizer_html_path,
            include_geolocated=True,
            include_precision=True,
            title="Revisar direcciones desde el 1 de mayo",
            subtitle=(
                "Todos los tickets del periodo. Revisa la ubicacion actual, corrige la direccion, "
                "prueba o mueve el punto y guarda la ubicacion validada."
            ),
            apply_endpoint="/api/apply-period-corrections",
            address_endpoint="/api/period-address-corrections",
            geocode_endpoint="/api/geocode-period-corrected-addresses",
            storage_key="reclamos_hidricos_address_corrections_desde_2026_05_01_v1",
            reviewed_storage_key="reclamos_hidricos_reviewed_desde_2026_05_01_v1",
        )

    @classmethod
    def refresh_period_outputs(cls):
        period_rows = read_rows(cls.period_csv_path)
        generate_kmz(period_rows, cls.period_kmz_path)
        period_corrections = load_address_corrections(cls.period_corrections_path)
        write_unresolved(period_rows, cls.period_unresolved_csv_path, period_corrections)
        write_needs_call_csv(period_rows, cls.period_call_csv_path, period_corrections)
        cls.build_period_map()
        cls.build_period_normalizer()

    def handle_period_address_corrections(self):
        try:
            payload = self.read_payload()
            result = save_address_corrections(
                self.period_corrections_path,
                payload.get("corrections", []),
            )
            call_result = write_needs_call_csv(
                read_rows(self.period_csv_path),
                self.period_call_csv_path,
                load_address_corrections(self.period_corrections_path),
            )
            self.build_period_normalizer()
            self.send_json({"ok": True, **result, **call_result})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_geocode_period_corrected_addresses(self):
        try:
            payload = self.read_payload()
            save_address_corrections(
                self.period_corrections_path,
                payload.get("corrections", []),
                allow_empty=True,
            )
            before_rows = read_rows(self.period_csv_path)
            result = geocode_corrected_addresses(
                self.period_csv_path,
                self.period_kmz_path,
                self.period_html_path,
                self.period_unresolved_csv_path,
                self.period_call_csv_path,
                self.period_corrections_path,
                self.geocode_cache_path,
            )
            located = self.newly_located_corrections(
                before_rows, self.period_csv_path, "Geolocalizado desde direccion corregida del periodo."
            )
            synced = self.apply_location_everywhere(located, skip=("periodo",)) if located else {}
            self.refresh_pages()
            self.send_json({"ok": True, **result, "master_updated": synced.get("copia", 0)})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_address_corrections(self):
        try:
            payload = self.read_payload()
            result = save_address_corrections(self.address_corrections_path, payload.get("corrections", []))
            call_result = refresh_needs_call_csv(self.copy_csv_path, self.call_csv_path, self.address_corrections_path)
            build_normalizer(self.unresolved_csv_path, self.address_corrections_path, self.normalizer_html_path)
            if self.neighbor_review_html_path:
                self.refresh_pages()
            self.send_json({"ok": True, **result, **call_result})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_geocode_corrected_addresses(self):
        try:
            payload = self.read_payload()
            save_address_corrections(self.address_corrections_path, payload.get("corrections", []), allow_empty=True)
            before_rows = read_rows(self.copy_csv_path)
            result = geocode_corrected_addresses(
                self.copy_csv_path,
                self.copy_kmz_path,
                self.copy_html_path,
                self.unresolved_csv_path,
                self.call_csv_path,
                self.address_corrections_path,
                self.geocode_cache_path,
            )
            located = self.newly_located_corrections(
                before_rows, self.copy_csv_path, "Geolocalizado desde direccion corregida."
            )
            synced = self.apply_location_everywhere(located, skip=("copia",)) if located else {}
            refresh = self.refresh_pages()
            self.send_json(
                {
                    "ok": True,
                    **result,
                    **refresh,
                    "original_updated": synced.get("original", 0),
                    "period_updated": synced.get("periodo", 0),
                }
            )
        except Exception as exc:
            self.send_error_json(exc)

    def handle_test_geocode(self):
        try:
            payload = self.read_payload()
            result = test_geocode_address(payload.get("address", ""), self.geocode_cache_path)
            self.send_json({"ok": True, **result})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_approve_ml_location(self):
        try:
            payload = self.read_payload()
            ticket = str(payload.get("ticket") or "").strip()
            if not ticket:
                raise ValueError("Falta el numero de ticket.")
            reference_address = str(payload.get("reference_address") or payload.get("direccion") or "").strip()
            correction = [
                {
                    "ticket": ticket,
                    "lat": payload.get("lat"),
                    "lng": payload.get("lng"),
                    "direccion_corregida": reference_address,
                    "nota_correccion": "Ubicacion aprobada manualmente desde mapa ML.",
                }
            ]
            updated = self.apply_location_everywhere(correction)
            if max(updated.values()) == 0:
                raise ValueError("No se encontro el ticket en la base.")
            prediction_result = remove_prediction(self.ml_predictions_path, ticket)
            if self.neighbor_predictions_path and self.neighbor_predictions_path.exists():
                remove_prediction(self.neighbor_predictions_path, ticket)
            append_approval(self.ml_approvals_path, payload)
            refresh = self.refresh_pages()
            self.send_json(
                {
                    "ok": True,
                    "ticket": ticket,
                    "updated": updated.get("copia", 0),
                    "original_updated": updated.get("original", 0),
                    "period_updated": updated.get("periodo", 0),
                    "remaining_predictions": prediction_result["remaining"],
                    **refresh,
                }
            )
        except Exception as exc:
            self.send_error_json(exc)

    def handle_reverse_geocode(self):
        try:
            payload = self.read_payload()
            lat = float(payload.get("lat"))
            lng = float(payload.get("lng"))
            if not (-27.55 <= lat <= -27.30 and -59.10 <= lng <= -58.85):
                raise ValueError("La coordenada queda fuera del area esperada.")
            self.send_json({"ok": True, **reverse_geocode(lat, lng)})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_retrain_ml(self):
        try:
            payload = self.read_payload()
            report = run_ml_geolocation(
                Namespace(
                    source_csv=str(self.copy_csv_path),
                    unresolved_csv=str(self.unresolved_csv_path),
                    call_csv=str(self.call_csv_path),
                    output_dir=str(self.ml_output_dir),
                    call_threshold=0.50,
                    call_review_threshold=0.25,
                    geocode_cache=str(self.geocode_cache_path),
                    max_geocode_candidates=8,
                    max_geocode_network_queries=40,
                    geocode_delay=1.1,
                    no_geocode_network=False,
                    lat_min=-27.55,
                    lat_max=-27.30,
                    lng_min=-59.10,
                    lng_max=-58.85,
                )
            )
            map_result = build_ml_review_map(self.ml_predictions_path, self.ml_map_html_path)
            self.send_json({"ok": True, **report, **map_result})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_check_geolocation_quality(self):
        try:
            payload = self.read_payload()
            suspicious_csv = self.copy_csv_path.parent / "reclamos_para_chequear_geolocalizacion.csv"
            all_review_csv = self.copy_csv_path.parent / "reclamos_todos_para_revision_geolocalizacion.csv"
            summary_json = self.copy_csv_path.parent / "resumen_chequeo_geolocalizacion.json"
            result = audit_quality_all(
                self.copy_csv_path,
                all_review_csv,
                suspicious_csv,
                min_score=35,
            )
            atomic_write_text(summary_json, json.dumps(result, ensure_ascii=False, indent=2))
            build_normalizer(
                all_review_csv,
                self.address_corrections_path,
                self.normalizer_html_path,
                include_geolocated=True,
                include_precision=True,
                title="Revisar geolocalizaciones",
                subtitle=(
                    "Todos los tickets. El chequeo IA/ML marca posibles ubicaciones dudosas usando "
                    "correcciones manuales y similitud entre reclamos."
                ),
            )
            self.send_json({"ok": True, **result})
        except Exception as exc:
            self.send_error_json(exc)

    def handle_mark_ml_neighbor_call(self):
        try:
            payload = self.read_payload()
            ticket = str(payload.get("ticket") or "").strip()
            mark_for_neighbor_call(self.address_corrections_path, payload)
            prediction_result = remove_prediction(self.ml_predictions_path, ticket)
            refresh = self.refresh_pages()
            call_rows = read_rows(self.call_csv_path)
            self.send_json(
                {
                    "ok": True,
                    "ticket": ticket,
                    "remaining_predictions": prediction_result["remaining"],
                    "call_count": len(call_rows),
                    "call_csv": str(self.call_csv_path),
                    **refresh,
                }
            )
        except Exception as exc:
            self.send_error_json(exc)

    def send_json(self, payload, status=200):
        self._last_status = status
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def read_rows(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def ticket_key(row):
    value = str(row.get("ticket") or row.get("id") or "").strip()
    return value[:-2] if value.endswith(".0") else value


def inject_token(html_text, token):
    snippet = TOKEN_SCRIPT.format(token=token, header=TOKEN_HEADER)
    lower = html_text.lower()
    index = lower.find("<head>")
    if index == -1:
        return snippet + html_text
    index += len("<head>")
    return html_text[:index] + "\n" + snippet + html_text[index:]


def add_file_handler(logger, log_path):
    for handler in logger.handlers:
        if getattr(handler, "baseFilename", None) == str(log_path):
            return log_path
    handler = logging.handlers.RotatingFileHandler(log_path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    if logger.level > logging.INFO or logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
    return log_path


def configure_file_logging(log_dir):
    """Errores y avisos en logs/servidor.log; cada cambio de datos en logs/cambios.log."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    server_log = add_file_handler(logging.getLogger(), (log_dir / "servidor.log").resolve())
    add_file_handler(change_log, (log_dir / "cambios.log").resolve())
    return server_log


def prepare_server(server, backup_root=None, log_dir=None):
    """Prepara la sesion: token nuevo en cada arranque y registro de errores en archivo."""
    EditHandler.api_token = secrets.token_urlsafe(32)
    if log_dir is not None:
        configure_file_logging(log_dir)
    configure_backups(backup_root)
    return server


def build_parser():
    parser = argparse.ArgumentParser(description="Sirve el mapa editable y guarda correcciones en CSV/KMZ.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--log-dir", default="../logs")
    parser.add_argument("--backup-dir", default="../outputs/respaldos")
    parser.add_argument("--serve-dir", default="../outputs")
    parser.add_argument("--csv", default="../outputs/reclamos_hidricos_geolocalizados.csv")
    parser.add_argument("--kmz", default="../outputs/reclamos_hidricos_geolocalizados.kmz")
    parser.add_argument("--html", default="../outputs/mapa_reclamos_interactivo.html")
    parser.add_argument("--copy-csv", default="../outputs/reclamos_hidricos_geolocalizados_copia.csv")
    parser.add_argument("--copy-kmz", default="../outputs/reclamos_hidricos_geolocalizados_copia.kmz")
    parser.add_argument("--copy-html", default="../outputs/mapa_reclamos_interactivo_copia.html")
    parser.add_argument("--unresolved-csv", default="../outputs/reclamos_faltantes_sin_ubicacion.csv")
    parser.add_argument("--call-csv", default="../outputs/reclamos_para_llamar_vecino.csv")
    parser.add_argument("--address-corrections", default="../outputs/direcciones_corregidas_no_geolocalizados.json")
    parser.add_argument("--normalizer-html", default="../outputs/normalizador_direcciones.html")
    parser.add_argument("--period-csv", default="../outputs/reclamos_desde_2026-05-01.csv")
    parser.add_argument("--period-kmz", default="../outputs/reclamos_desde_2026-05-01.kmz")
    parser.add_argument("--period-html", default="../outputs/mapa_reclamos_desde_2026-05-01.html")
    parser.add_argument(
        "--period-unresolved-csv",
        default="../outputs/reclamos_desde_2026-05-01_sin_ubicacion.csv",
    )
    parser.add_argument(
        "--period-corrections",
        default="../outputs/direcciones_corregidas_desde_2026-05-01.json",
    )
    parser.add_argument(
        "--period-normalizer-html",
        default="../outputs/normalizador_desde_2026-05-01.html",
    )
    parser.add_argument(
        "--period-call-csv",
        default="../outputs/reclamos_desde_2026-05-01_llamar_vecino.csv",
    )
    parser.add_argument("--geocode-cache", default="../work/geocode_missing_copia_cache.json")
    parser.add_argument(
        "--ml-predictions",
        default="../outputs/ml_geolocalizacion_2026-06-06/predicciones_ml_revision.csv",
    )
    parser.add_argument(
        "--ml-map-html",
        default="../outputs/ml_geolocalizacion_2026-06-06/mapa_revision_predicciones_ml.html",
    )
    parser.add_argument(
        "--control-map-html",
        default="../outputs/ml_geolocalizacion_2026-06-06/mapa_control_predicciones_ml.html",
    )
    parser.add_argument(
        "--neighbor-review-html",
        default="../outputs/ml_reintento_llamar_vecino_2026-06-07/revision_llamar_vecino.html",
    )
    parser.add_argument(
        "--neighbor-predictions",
        default="../outputs/ml_reintento_llamar_vecino_2026-06-07/reintento_llamar_vecino_ml.csv",
    )
    parser.add_argument(
        "--ml-approvals",
        default="../outputs/ml_geolocalizacion_2026-06-06/geolocalizaciones_ml_aprobadas.csv",
    )
    return parser


def main():
    args = build_parser().parse_args()
    serve_dir = Path(args.serve_dir).resolve()
    EditHandler.csv_path = Path(args.csv).resolve()
    EditHandler.kmz_path = Path(args.kmz).resolve()
    EditHandler.html_path = Path(args.html).resolve()
    EditHandler.copy_csv_path = Path(args.copy_csv).resolve()
    EditHandler.copy_kmz_path = Path(args.copy_kmz).resolve()
    EditHandler.copy_html_path = Path(args.copy_html).resolve()
    EditHandler.unresolved_csv_path = Path(args.unresolved_csv).resolve()
    EditHandler.call_csv_path = Path(args.call_csv).resolve()
    EditHandler.address_corrections_path = Path(args.address_corrections).resolve()
    EditHandler.normalizer_html_path = Path(args.normalizer_html).resolve()
    EditHandler.geocode_cache_path = Path(args.geocode_cache).resolve()
    EditHandler.ml_predictions_path = Path(args.ml_predictions).resolve()
    EditHandler.ml_map_html_path = Path(args.ml_map_html).resolve()
    EditHandler.ml_approvals_path = Path(args.ml_approvals).resolve()
    EditHandler.control_map_html_path = Path(args.control_map_html).resolve()
    EditHandler.neighbor_review_html_path = Path(args.neighbor_review_html).resolve()
    EditHandler.neighbor_predictions_path = Path(args.neighbor_predictions).resolve()
    EditHandler.ml_output_dir = EditHandler.ml_predictions_path.parent
    EditHandler.period_csv_path = Path(args.period_csv).resolve()
    EditHandler.period_kmz_path = Path(args.period_kmz).resolve()
    EditHandler.period_html_path = Path(args.period_html).resolve()
    EditHandler.period_unresolved_csv_path = Path(args.period_unresolved_csv).resolve()
    EditHandler.period_corrections_path = Path(args.period_corrections).resolve()
    EditHandler.period_normalizer_html_path = Path(args.period_normalizer_html).resolve()
    EditHandler.period_call_csv_path = Path(args.period_call_csv).resolve()
    if EditHandler.period_csv_path.exists():
        EditHandler.refresh_period_outputs()
    if EditHandler.copy_csv_path.exists():
        EditHandler.refresh_pages()

    handler = partial(EditHandler, directory=str(serve_dir))
    if args.host not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Por seguridad el servidor solo escucha en 127.0.0.1 (esta PC).")
    server = ThreadingHTTPServer((args.host, args.port), handler)
    prepare_server(server, backup_root=Path(args.backup_dir).resolve(), log_dir=Path(args.log_dir).resolve())
    print(f"Mapa editable en http://{args.host}:{args.port}/mapa_reclamos_interactivo.html")
    print(f"CSV: {EditHandler.csv_path}")
    print(f"KMZ: {EditHandler.kmz_path}")
    print(f"Normalizador: http://{args.host}:{args.port}/normalizador_direcciones.html")
    server.serve_forever()


if __name__ == "__main__":
    main()
