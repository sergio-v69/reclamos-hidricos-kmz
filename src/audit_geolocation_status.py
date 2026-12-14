import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


DEFAULT_FILES = {
    "base_original": "../outputs/reclamos_hidricos_geolocalizados.csv",
    "base_copia": "../outputs/reclamos_hidricos_geolocalizados_copia.csv",
    "pendientes_sin_ubicacion": "../outputs/reclamos_faltantes_sin_ubicacion.csv",
    "llamar_vecino": "../outputs/reclamos_para_llamar_vecino.csv",
    "ml_pendiente_revision": "../outputs/ml_geolocalizacion_2026-06-06/predicciones_ml_revision.csv",
    "ml_llamar_vecino_revision": "../outputs/ml_reintento_llamar_vecino_2026-06-07/reintento_llamar_vecino_ml.csv",
    "ml_aprobadas": "../outputs/ml_geolocalizacion_2026-06-06/geolocalizaciones_ml_aprobadas.csv",
    "llamar_vecino_aprobadas": "../outputs/ml_reintento_llamar_vecino_2026-06-07/geolocalizaciones_llamar_vecino_aprobadas.csv",
}

OUTPUT_FIELDS = [
    "ticket",
    "id",
    "fecha",
    "estado_ticket",
    "direccion",
    "direccion_corregida",
    "problema",
    "descripcion",
    "estado_geolocalizacion",
    "lat_final",
    "lng_final",
    "fuente_final",
    "lat_sugerida",
    "lng_sugerida",
    "confianza_sugerencia",
    "direccion_aprobada",
    "aprobado_en",
    "requiere_llamada_vecino",
    "archivos_donde_aparece",
    "observaciones",
]


def clean(value):
    return str(value or "").strip()


def normalize_key(value):
    value = clean(value)
    return value[:-2] if value.endswith(".0") else value


def parse_float(value):
    text = clean(value).replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def has_coordinates(row, lat_field="lat", lng_field="lng"):
    return parse_float(row.get(lat_field)) is not None and parse_float(row.get(lng_field)) is not None


def read_csv(path):
    path = Path(path)
    if not path.exists():
        return [], []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader), list(reader.fieldnames or [])


def choose_first(rows_by_file, field, preferred_files):
    for file_key in preferred_files:
        for row in rows_by_file.get(file_key, []):
            value = clean(row.get(field))
            if value:
                return value
    return ""


def append_source(record, file_key, row):
    record["rows_by_file"][file_key].append(row)
    record["files"].add(file_key)


def build_records(files):
    records = {}
    file_counts = {}
    duplicate_counts = {}
    for file_key, path in files.items():
        rows, _fields = read_csv(path)
        file_counts[file_key] = len(rows)
        keys = []
        for row in rows:
            key = normalize_key(row.get("ticket") or row.get("id"))
            if not key:
                continue
            keys.append(key)
            record = records.setdefault(
                key,
                {
                    "ticket": key,
                    "rows_by_file": defaultdict(list),
                    "files": set(),
                },
            )
            append_source(record, file_key, row)
        duplicate_counts[file_key] = sum(count - 1 for count in Counter(keys).values() if count > 1)
    return records, file_counts, duplicate_counts


def best_final_location(rows_by_file):
    for file_key in ["base_copia", "base_original"]:
        for row in rows_by_file.get(file_key, []):
            if has_coordinates(row):
                return clean(row.get("lat")), clean(row.get("lng")), clean(row.get("fuente")), file_key
    return "", "", "", ""


def best_suggestion(rows_by_file):
    for file_key in ["ml_llamar_vecino_revision", "ml_pendiente_revision"]:
        for row in rows_by_file.get(file_key, []):
            if has_coordinates(row, "lat_sugerida", "lng_sugerida"):
                return (
                    clean(row.get("lat_sugerida")),
                    clean(row.get("lng_sugerida")),
                    clean(row.get("confianza")),
                    file_key,
                )
    return "", "", "", ""


def best_approval(rows_by_file):
    for file_key in ["llamar_vecino_aprobadas", "ml_aprobadas"]:
        for row in rows_by_file.get(file_key, []):
            if has_coordinates(row):
                return clean(row.get("direccion")), clean(row.get("approved_at")), file_key
    return "", "", ""


def classify(files, lat_final, lng_final, suggestion_file, approval_file):
    final_geolocated = bool(lat_final and lng_final)
    in_call = "llamar_vecino" in files
    in_unresolved = "pendientes_sin_ubicacion" in files
    has_suggestion = bool(suggestion_file)
    has_approval = bool(approval_file)

    if final_geolocated:
        return "GEOLOCALIZADO_FINAL"
    if has_approval:
        return "APROBADO_NO_INCORPORADO_EN_BASE"
    if in_call and has_suggestion:
        return "LLAMAR_VECINO_CON_SUGERENCIA_ML"
    if has_suggestion:
        return "SUGERENCIA_ML_PENDIENTE_REVISION"
    if in_call:
        return "LLAMAR_VECINO_SIN_UBICACION_FINAL"
    if in_unresolved:
        return "PENDIENTE_SIN_UBICACION"
    return "SIN_UBICACION_FINAL_SIN_CLASIFICACION"


def build_observations(files, status, final_source, approval_file, suggestion_file):
    observations = []
    if status == "GEOLOCALIZADO_FINAL" and "llamar_vecino" in files:
        observations.append("Aparece en llamar_vecino aunque ya tiene coordenadas finales.")
    if status == "APROBADO_NO_INCORPORADO_EN_BASE":
        observations.append("Tiene aprobacion registrada pero no se encontro lat/lng en la base final.")
    if "pendientes_sin_ubicacion" in files and status == "GEOLOCALIZADO_FINAL":
        observations.append("Aparece en pendientes aunque ya esta geolocalizado.")
    if final_source:
        observations.append(f"Coordenada final tomada de {final_source}.")
    if approval_file:
        observations.append(f"Aprobacion registrada en {approval_file}.")
    if suggestion_file and status != "GEOLOCALIZADO_FINAL":
        observations.append(f"Tiene sugerencia pendiente en {suggestion_file}.")
    return " | ".join(observations)


def audit(files):
    records, file_counts, duplicate_counts = build_records(files)
    preferred = [
        "base_copia",
        "base_original",
        "llamar_vecino",
        "pendientes_sin_ubicacion",
        "ml_llamar_vecino_revision",
        "ml_pendiente_revision",
    ]
    output_rows = []
    for key in sorted(records, key=lambda value: int(value) if value.isdigit() else value):
        record = records[key]
        rows_by_file = record["rows_by_file"]
        files_present = sorted(record["files"])
        lat_final, lng_final, fuente_final, final_source = best_final_location(rows_by_file)
        lat_sug, lng_sug, confidence, suggestion_file = best_suggestion(rows_by_file)
        approved_address, approved_at, approval_file = best_approval(rows_by_file)
        status = classify(files_present, lat_final, lng_final, suggestion_file, approval_file)
        output_rows.append(
            {
                "ticket": key,
                "id": choose_first(rows_by_file, "id", preferred),
                "fecha": choose_first(rows_by_file, "fecha", preferred),
                "estado_ticket": choose_first(rows_by_file, "estado", preferred),
                "direccion": choose_first(rows_by_file, "direccion", preferred),
                "direccion_corregida": choose_first(rows_by_file, "direccion_corregida", preferred),
                "problema": choose_first(rows_by_file, "problema", preferred),
                "descripcion": choose_first(rows_by_file, "descripcion", preferred),
                "estado_geolocalizacion": status,
                "lat_final": lat_final,
                "lng_final": lng_final,
                "fuente_final": fuente_final,
                "lat_sugerida": lat_sug,
                "lng_sugerida": lng_sug,
                "confianza_sugerencia": confidence,
                "direccion_aprobada": approved_address,
                "aprobado_en": approved_at,
                "requiere_llamada_vecino": choose_first(rows_by_file, "requiere_llamada_vecino", preferred),
                "archivos_donde_aparece": ";".join(files_present),
                "observaciones": build_observations(files_present, status, final_source, approval_file, suggestion_file),
            }
        )
    return output_rows, file_counts, duplicate_counts


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows, file_counts, duplicate_counts):
    status_counts = Counter(row["estado_geolocalizacion"] for row in rows)
    pending_statuses = {
        "APROBADO_NO_INCORPORADO_EN_BASE",
        "LLAMAR_VECINO_CON_SUGERENCIA_ML",
        "SUGERENCIA_ML_PENDIENTE_REVISION",
        "LLAMAR_VECINO_SIN_UBICACION_FINAL",
        "PENDIENTE_SIN_UBICACION",
        "SIN_UBICACION_FINAL_SIN_CLASIFICACION",
    }
    return {
        "total_tickets_unicos": len(rows),
        "geolocalizados_finales": status_counts.get("GEOLOCALIZADO_FINAL", 0),
        "faltan_geolocalizar_o_incorporar": sum(status_counts.get(status, 0) for status in pending_statuses),
        "por_estado_geolocalizacion": dict(sorted(status_counts.items())),
        "filas_por_archivo": file_counts,
        "duplicados_por_archivo": duplicate_counts,
        "tickets_en_llamar_vecino_ya_geolocalizados": sum(
            1
            for row in rows
            if row["estado_geolocalizacion"] == "GEOLOCALIZADO_FINAL"
            and "llamar_vecino" in row["archivos_donde_aparece"].split(";")
        ),
        "aprobados_no_incorporados": status_counts.get("APROBADO_NO_INCORPORADO_EN_BASE", 0),
    }


def run(args):
    files = {
        key: Path(value)
        for key, value in DEFAULT_FILES.items()
    }
    if args.outputs_dir:
        outputs_dir = Path(args.outputs_dir)
        files = {key: outputs_dir / Path(value).name for key, value in files.items()}
        files["ml_pendiente_revision"] = outputs_dir / "ml_geolocalizacion_2026-06-06" / "predicciones_ml_revision.csv"
        files["ml_llamar_vecino_revision"] = (
            outputs_dir / "ml_reintento_llamar_vecino_2026-06-07" / "reintento_llamar_vecino_ml.csv"
        )
        files["ml_aprobadas"] = outputs_dir / "ml_geolocalizacion_2026-06-06" / "geolocalizaciones_ml_aprobadas.csv"
        files["llamar_vecino_aprobadas"] = (
            outputs_dir
            / "ml_reintento_llamar_vecino_2026-06-07"
            / "geolocalizaciones_llamar_vecino_aprobadas.csv"
        )

    rows, file_counts, duplicate_counts = audit(files)
    pending_rows = [row for row in rows if row["estado_geolocalizacion"] != "GEOLOCALIZADO_FINAL"]
    summary = summarize(rows, file_counts, duplicate_counts)

    write_csv(args.output_csv, rows)
    write_csv(args.pending_csv, pending_rows)
    summary_path = Path(args.summary_json)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        **summary,
        "csv_completo": str(Path(args.output_csv)),
        "csv_pendientes": str(Path(args.pending_csv)),
        "json_resumen": str(summary_path),
    }


def build_parser():
    parser = argparse.ArgumentParser(
        description="Cruza los archivos divididos y audita que tickets estan geolocalizados o pendientes."
    )
    parser.add_argument("--outputs-dir", default="../outputs")
    parser.add_argument("--output-csv", default="../outputs/auditoria_geolocalizacion_tickets.csv")
    parser.add_argument("--pending-csv", default="../outputs/auditoria_tickets_faltan_geolocalizar.csv")
    parser.add_argument("--summary-json", default="../outputs/resumen_auditoria_geolocalizacion.json")
    return parser


def main():
    result = run(build_parser().parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
