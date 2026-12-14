import csv
import tempfile
import unittest
from pathlib import Path

from src.audit_geolocation_status import audit


def write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class AuditGeolocationStatusTest(unittest.TestCase):
    def test_audits_split_ticket_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base = root / "base.csv"
            call = root / "call.csv"
            predictions = root / "pred.csv"
            approvals = root / "approved.csv"
            unresolved = root / "unresolved.csv"
            empty = root / "empty.csv"

            base_fields = ["ticket", "id", "fecha", "estado", "direccion", "problema", "descripcion", "lat", "lng", "fuente"]
            write_csv(
                base,
                base_fields,
                [
                    {
                        "ticket": "1001.0",
                        "id": "1.0",
                        "fecha": "2026-06-01",
                        "estado": "Pendiente",
                        "direccion": "Alem 2900",
                        "problema": "Cuneta",
                        "descripcion": "Texto",
                        "lat": "-27.47",
                        "lng": "-58.97",
                        "fuente": "manual",
                    }
                ],
            )
            write_csv(
                call,
                base_fields + ["requiere_llamada_vecino"],
                [
                    {
                        "ticket": "1002.0",
                        "id": "2.0",
                        "fecha": "2026-06-02",
                        "estado": "Pendiente",
                        "direccion": "Mz 10",
                        "problema": "Agua",
                        "descripcion": "Falta dato",
                        "lat": "",
                        "lng": "",
                        "fuente": "No resuelto",
                        "requiere_llamada_vecino": "SI",
                    }
                ],
            )
            write_csv(
                predictions,
                ["ticket", "lat_sugerida", "lng_sugerida", "confianza", "ticket_vecino_principal"],
                [
                    {
                        "ticket": "1002",
                        "lat_sugerida": "-27.48",
                        "lng_sugerida": "-58.98",
                        "confianza": "MEDIA",
                        "ticket_vecino_principal": "1001",
                    }
                ],
            )
            write_csv(
                approvals,
                ["ticket", "lat", "lng", "direccion", "approved_at"],
                [{"ticket": "1003", "lat": "-27.49", "lng": "-58.99", "direccion": "Probada", "approved_at": "now"}],
            )
            write_csv(unresolved, base_fields, [])
            write_csv(empty, ["ticket"], [])

            rows, _file_counts, _duplicate_counts = audit(
                {
                    "base_original": empty,
                    "base_copia": base,
                    "pendientes_sin_ubicacion": unresolved,
                    "llamar_vecino": call,
                    "ml_pendiente_revision": empty,
                    "ml_llamar_vecino_revision": predictions,
                    "ml_aprobadas": empty,
                    "llamar_vecino_aprobadas": approvals,
                }
            )
            statuses = {row["ticket"]: row["estado_geolocalizacion"] for row in rows}

            self.assertEqual(statuses["1001"], "GEOLOCALIZADO_FINAL")
            self.assertEqual(statuses["1002"], "LLAMAR_VECINO_CON_SUGERENCIA_ML")
            self.assertEqual(statuses["1003"], "APROBADO_NO_INCORPORADO_EN_BASE")


if __name__ == "__main__":
    unittest.main()
